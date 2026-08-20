"""
API principal.

Grupos de endpoints:
  /api/auth/*      -> vincular el token de la burbuja Android con un usuario
  /api/bot/*        -> lo que consume la burbuja: estado, evaluar, confirmar, historial
  /api/admin/*      -> lo que usas tú desde el panel: crear usuarios, cargar
                       saldo, activar planes, activar/desactivar cuentas

Todo lo que la burbuja pide es de solo evaluación/consulta o de reporte
manual del conductor. Nada aquí ejecuta acciones sobre InDrive.
"""
from datetime import datetime, timedelta

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.requests import Request
from sqlalchemy.orm import Session

from app.auth import requerir_admin, requerir_usuario
from app.config import get_settings
from app.database import Base, engine, get_db
from app.creditos import (
    cargar_creditos, activar_plan_horas, cobrar_comision_por_viaje, usuario_puede_operar
)
from app.models import (
    Usuario, EstadoUsuario, PerfilEstrategia, SugerenciaViaje, DecisionMotor, DecisionConductor
)
from app.motor_decision import evaluar_viaje
from app.schemas import (
    EvaluarViajeRequest, EvaluarViajeResponse,
    ConfirmarViajeRequest, ConfirmarViajeResponse,
    EstadoBotResponse, HistorialViajeItem,
    RegistrarDispositivoRequest, RegistrarDispositivoResponse,
    CrearUsuarioRequest, CargarCreditosRequest, ActivarPlanHorasRequest, UsuarioAdminResponse,
)

Base.metadata.create_all(bind=engine)

settings = get_settings()
app = FastAPI(title="InDrive Optimizer — Backend (modo asistido)")
templates = Jinja2Templates(directory="templates")


# ─────────────────────────────────────────────────────────────────────
# Dashboard local del conductor (panel técnico al que la burbuja enlaza)
# ─────────────────────────────────────────────────────────────────────

@app.get("/")
def panel_conductor(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/admin")
def panel_admin(request: Request):
    return templates.TemplateResponse("admin.html", {"request": request})


# ─────────────────────────────────────────────────────────────────────
# Vinculación de dispositivo
# ─────────────────────────────────────────────────────────────────────

@app.post("/api/auth/registrar-dispositivo", response_model=RegistrarDispositivoResponse)
def registrar_dispositivo(payload: RegistrarDispositivoRequest, db: Session = Depends(get_db)):
    """
    El admin ya creó al usuario por su teléfono (tras el pago vía WhatsApp).
    La app Android, en su primer arranque, llama esto para vincular el
    token único del dispositivo con ese usuario.
    """
    usuario = db.query(Usuario).filter_by(telefono=payload.telefono).first()
    if usuario is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Ese número no está registrado. Escribe al admin por WhatsApp para habilitarlo.",
        )
    usuario.token_dispositivo = payload.token_dispositivo
    db.commit()
    return RegistrarDispositivoResponse(ok=True, mensaje=f"Dispositivo vinculado a {usuario.nombre}.")


# ─────────────────────────────────────────────────────────────────────
# Endpoints que consume la burbuja (conductor autenticado por token)
# ─────────────────────────────────────────────────────────────────────

@app.get("/api/bot/estado", response_model=EstadoBotResponse)
def estado_bot(usuario: Usuario = Depends(requerir_usuario), db: Session = Depends(get_db)):
    hoy_inicio = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    sugerencias_hoy = [s for s in usuario.sugerencias if s.creado_en >= hoy_inicio]
    plan = usuario.plan_horas_vigente()

    return EstadoBotResponse(
        usuario_id=usuario.id,
        nombre=usuario.nombre,
        estado=usuario.estado.value,
        saldo_creditos=usuario.saldo_creditos,
        plan_horas_activo=plan is not None,
        plan_horas_expira_en=plan.fecha_fin if plan else None,
        viajes_sugeridos_hoy=len(sugerencias_hoy),
        viajes_aceptados_hoy=len(
            [s for s in sugerencias_hoy if s.decision_conductor == DecisionConductor.ACEPTO]
        ),
    )


@app.post("/api/bot/evaluar-viaje", response_model=EvaluarViajeResponse)
def evaluar_viaje_endpoint(
    payload: EvaluarViajeRequest,
    usuario: Usuario = Depends(requerir_usuario),
    db: Session = Depends(get_db),
):
    puede, motivo_bloqueo = usuario_puede_operar(usuario)
    if not puede:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, motivo_bloqueo)

    resultado = evaluar_viaje(
        db, usuario, payload.texto_origen_crudo, payload.texto_destino_crudo, payload.tarifa_ofrecida
    )

    sugerencia = SugerenciaViaje(
        usuario_id=usuario.id,
        texto_origen_crudo=payload.texto_origen_crudo,
        texto_destino_crudo=payload.texto_destino_crudo,
        tarifa_ofrecida=payload.tarifa_ofrecida,
        decision_motor=resultado.decision,
        motivo=resultado.motivo,
    )
    db.add(sugerencia)
    db.commit()
    db.refresh(sugerencia)

    plan = usuario.plan_horas_vigente()
    return EvaluarViajeResponse(
        sugerencia_id=sugerencia.id,
        decision=resultado.decision.value,
        motivo=resultado.motivo,
        tarifa_minima_configurada=usuario.perfil_estrategia.tarifa_minima_aceptable if usuario.perfil_estrategia else 0.0,
        saldo_actual=usuario.saldo_creditos,
        plan_horas_activo=plan is not None,
    )


@app.post("/api/bot/confirmar-viaje", response_model=ConfirmarViajeResponse)
def confirmar_viaje_endpoint(
    payload: ConfirmarViajeRequest,
    usuario: Usuario = Depends(requerir_usuario),
    db: Session = Depends(get_db),
):
    """
    El conductor, DESPUÉS de haber tocado él mismo "Aceptar" o "Rechazar"
    en la app de InDrive, reporta acá qué hizo. Si aceptó, opcionalmente
    reporta cuánto ganó de más — de eso depende el cobro de comisión.
    """
    sugerencia = db.query(SugerenciaViaje).filter_by(id=payload.sugerencia_id, usuario_id=usuario.id).first()
    if sugerencia is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sugerencia no encontrada.")

    if payload.decision_conductor not in ("acepto", "rechazo"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "decision_conductor debe ser 'acepto' o 'rechazo'.")

    sugerencia.decision_conductor = (
        DecisionConductor.ACEPTO if payload.decision_conductor == "acepto" else DecisionConductor.RECHAZO
    )
    sugerencia.reportado_en = datetime.utcnow()

    comision_cobrada = None
    saldo_resultante = None

    if sugerencia.decision_conductor == DecisionConductor.ACEPTO and payload.ganancia_adicional_reportada:
        sugerencia.ganancia_adicional_reportada = payload.ganancia_adicional_reportada
        comision_cobrada, _tx = cobrar_comision_por_viaje(
            db, usuario, sugerencia, payload.ganancia_adicional_reportada
        )
        sugerencia.comision_cobrada = comision_cobrada
        saldo_resultante = usuario.saldo_creditos

    db.commit()

    return ConfirmarViajeResponse(
        ok=True,
        comision_cobrada=comision_cobrada,
        saldo_resultante=saldo_resultante,
        mensaje="Viaje reportado correctamente.",
    )


@app.get("/api/bot/historial", response_model=list[HistorialViajeItem])
def historial_viajes(
    limite: int = 20,
    usuario: Usuario = Depends(requerir_usuario),
    db: Session = Depends(get_db),
):
    sugerencias = (
        db.query(SugerenciaViaje)
        .filter_by(usuario_id=usuario.id)
        .order_by(SugerenciaViaje.creado_en.desc())
        .limit(limite)
        .all()
    )
    return [
        HistorialViajeItem(
            id=s.id,
            texto_origen_crudo=s.texto_origen_crudo,
            texto_destino_crudo=s.texto_destino_crudo,
            tarifa_ofrecida=s.tarifa_ofrecida,
            decision_motor=s.decision_motor.value,
            decision_conductor=s.decision_conductor.value,
            ganancia_adicional_reportada=s.ganancia_adicional_reportada,
            comision_cobrada=s.comision_cobrada,
            creado_en=s.creado_en,
        )
        for s in sugerencias
    ]


# ─────────────────────────────────────────────────────────────────────
# Endpoints de administración (tú, protegido por X-Admin-Token)
# ─────────────────────────────────────────────────────────────────────

@app.post("/api/admin/usuarios", response_model=UsuarioAdminResponse, dependencies=[Depends(requerir_admin)])
def crear_usuario(payload: CrearUsuarioRequest, db: Session = Depends(get_db)):
    if db.query(Usuario).filter_by(telefono=payload.telefono).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un usuario con ese teléfono.")

    usuario = Usuario(
        nombre=payload.nombre,
        telefono=payload.telefono,
        porcentaje_comision=payload.porcentaje_comision,
        notas_admin=payload.notas_admin,
        estado=EstadoUsuario.PENDIENTE,
    )
    db.add(usuario)
    db.flush()

    # Perfil de estrategia por defecto — el conductor lo ajusta luego desde
    # el panel técnico local (endpoint /api/bot/perfil, no incluido aquí
    # por brevedad; ver docs/ARQUITECTURA.md para el resto del CRUD).
    db.add(PerfilEstrategia(usuario_id=usuario.id))
    db.commit()
    db.refresh(usuario)

    return _a_usuario_admin_response(usuario)


@app.get("/api/admin/usuarios", response_model=list[UsuarioAdminResponse], dependencies=[Depends(requerir_admin)])
def listar_usuarios(db: Session = Depends(get_db)):
    return [_a_usuario_admin_response(u) for u in db.query(Usuario).all()]


@app.post("/api/admin/usuarios/{usuario_id}/activar", dependencies=[Depends(requerir_admin)])
def activar_usuario(usuario_id: str, db: Session = Depends(get_db)):
    usuario = _obtener_usuario_o_404(db, usuario_id)
    usuario.estado = EstadoUsuario.ACTIVO
    db.commit()
    return {"ok": True, "mensaje": f"{usuario.nombre} activado."}


@app.post("/api/admin/usuarios/{usuario_id}/desactivar", dependencies=[Depends(requerir_admin)])
def desactivar_usuario(usuario_id: str, db: Session = Depends(get_db)):
    usuario = _obtener_usuario_o_404(db, usuario_id)
    usuario.estado = EstadoUsuario.INACTIVO
    db.commit()
    return {"ok": True, "mensaje": f"{usuario.nombre} desactivado."}


@app.post("/api/admin/usuarios/{usuario_id}/suspender", dependencies=[Depends(requerir_admin)])
def suspender_usuario(usuario_id: str, db: Session = Depends(get_db)):
    usuario = _obtener_usuario_o_404(db, usuario_id)
    usuario.estado = EstadoUsuario.SUSPENDIDO
    db.commit()
    return {"ok": True, "mensaje": f"{usuario.nombre} suspendido."}


@app.post("/api/admin/usuarios/{usuario_id}/cargar-creditos", dependencies=[Depends(requerir_admin)])
def endpoint_cargar_creditos(usuario_id: str, payload: CargarCreditosRequest, db: Session = Depends(get_db)):
    usuario = _obtener_usuario_o_404(db, usuario_id)
    tx = cargar_creditos(db, usuario, payload.monto, payload.descripcion)
    return {"ok": True, "saldo_resultante": tx.saldo_resultante}


@app.post("/api/admin/usuarios/{usuario_id}/activar-plan-horas", dependencies=[Depends(requerir_admin)])
def endpoint_activar_plan_horas(usuario_id: str, payload: ActivarPlanHorasRequest, db: Session = Depends(get_db)):
    usuario = _obtener_usuario_o_404(db, usuario_id)
    try:
        plan = activar_plan_horas(db, usuario, payload.horas, payload.precio_pagado)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    # Activar un plan de horas implica que la cuenta debe estar ACTIVA
    if usuario.estado != EstadoUsuario.ACTIVO:
        usuario.estado = EstadoUsuario.ACTIVO
        db.commit()
    return {"ok": True, "plan_expira_en": plan.fecha_fin.isoformat()}


# ─────────────────────────────────────────────────────────────────────
# Helpers internos
# ─────────────────────────────────────────────────────────────────────

def _obtener_usuario_o_404(db: Session, usuario_id: str) -> Usuario:
    usuario = db.query(Usuario).filter_by(id=usuario_id).first()
    if usuario is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado.")
    return usuario


def _a_usuario_admin_response(usuario: Usuario) -> UsuarioAdminResponse:
    return UsuarioAdminResponse(
        id=usuario.id,
        nombre=usuario.nombre,
        telefono=usuario.telefono,
        estado=usuario.estado.value,
        saldo_creditos=usuario.saldo_creditos,
        porcentaje_comision=usuario.porcentaje_comision,
        plan_horas_activo=usuario.plan_horas_vigente() is not None,
        creado_en=usuario.creado_en,
    )
