"""
Sistema de créditos.

Dos modelos de cobro conviven en el sistema (se decide por usuario, vía
`porcentaje_comision` en Usuario vs. una SuscripcionHoras activa):

  A) Por comisión: cuando el conductor confirma que ACEPTÓ un viaje
     sugerido y reporta cuánto ganó de más, se descuenta
     `porcentaje_comision * ganancia_adicional_reportada` de su saldo.

  B) Por tiempo: si el usuario tiene una SuscripcionHoras activa y no
     vencida, NO se le cobra por viaje individual — ya pagó por el bloque
     de horas. (Regla de negocio: si tiene plan de horas vigente, ese
     modo tiene prioridad sobre el cobro por comisión.)

Todo lo demás (cargar saldo, activar plan de horas, desactivar usuario)
lo hace el admin manualmente desde el panel — no hay pasarela de pago
integrada todavía.
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import (
    Usuario, TransaccionCredito, TipoTransaccion, SuscripcionHoras, SugerenciaViaje
)


class SaldoInsuficiente(Exception):
    pass


def cargar_creditos(db: Session, usuario: Usuario, monto: float, descripcion: str | None = None) -> TransaccionCredito:
    """El admin agrega saldo tras confirmar que recibió el pago por transferencia."""
    usuario.saldo_creditos += monto
    tx = TransaccionCredito(
        usuario_id=usuario.id,
        tipo=TipoTransaccion.CARGA,
        monto=monto,
        saldo_resultante=usuario.saldo_creditos,
        descripcion=descripcion or "Carga manual de saldo por el admin",
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


def activar_plan_horas(db: Session, usuario: Usuario, horas: int, precio_pagado: float | None = None) -> SuscripcionHoras:
    """Activa (o extiende) un plan de horas para el usuario."""
    if horas not in (6, 8, 12):
        raise ValueError("Los planes disponibles son de 6, 8 o 12 horas.")

    ahora = datetime.utcnow()
    plan_vigente = usuario.plan_horas_vigente()

    # Si ya tiene un plan activo, se extiende desde el vencimiento actual;
    # si no, arranca desde ahora.
    inicio_extension = plan_vigente.fecha_fin if plan_vigente else ahora

    plan = SuscripcionHoras(
        usuario_id=usuario.id,
        horas_contratadas=horas,
        precio_pagado=precio_pagado,
        fecha_inicio=ahora,
        fecha_fin=inicio_extension + timedelta(hours=horas),
        activa=True,
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return plan


def cobrar_comision_por_viaje(
    db: Session,
    usuario: Usuario,
    sugerencia: SugerenciaViaje,
    ganancia_adicional_reportada: float,
) -> tuple[float, TransaccionCredito | None]:
    """
    Descuenta la comisión correspondiente si el usuario NO tiene un plan
    de horas vigente. Si lo tiene, el viaje no genera cargo (ya pagó por
    el bloque de tiempo). Devuelve (comision_cobrada, transaccion_o_None).
    """
    if usuario.plan_horas_vigente():
        return 0.0, None

    comision = round(usuario.porcentaje_comision * max(ganancia_adicional_reportada, 0), 2)

    if comision > usuario.saldo_creditos:
        # No bloqueamos el reporte del viaje, pero avisamos: el saldo puede
        # quedar negativo, lo cual el admin debe resolver manualmente
        # (desactivar al usuario o pedirle que recargue).
        pass

    usuario.saldo_creditos -= comision
    tx = TransaccionCredito(
        usuario_id=usuario.id,
        tipo=TipoTransaccion.CONSUMO_COMISION,
        monto=-comision,
        saldo_resultante=usuario.saldo_creditos,
        descripcion=f"Comisión {usuario.porcentaje_comision*100:.0f}% sobre ganancia adicional reportada",
        sugerencia_viaje_id=sugerencia.id,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return comision, tx


def usuario_puede_operar(usuario: Usuario) -> tuple[bool, str]:
    """
    Determina si el bot puede seguir mostrando sugerencias a este usuario:
    - Debe estar en estado ACTIVO.
    - Debe tener saldo positivo O un plan de horas vigente.
    """
    from app.models import EstadoUsuario

    if usuario.estado != EstadoUsuario.ACTIVO:
        return False, f"Cuenta en estado '{usuario.estado.value}'. Contacta al admin por WhatsApp."

    if usuario.plan_horas_vigente():
        return True, "Plan por horas vigente."

    if usuario.saldo_creditos <= 0:
        return False, "Saldo agotado. Recarga tu saldo o activa un plan por horas."

    return True, "Saldo disponible."
