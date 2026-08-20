"""
Modelos de datos.

Se agrupan en dos bloques:
  1. Núcleo de análisis geoespacial (heredado del proyecto original).
  2. Capa de negocio: usuarios, créditos, suscripciones y sugerencias.

Nota de diseño importante: NINGUNA tabla aquí registra "acciones ejecutadas
automáticamente sobre InDrive". LogEvaluacionViajes / SugerenciaViaje
registran lo que el MOTOR sugirió y lo que el CONDUCTOR reportó haber hecho
manualmente. El sistema nunca actúa por sí mismo sobre la app de terceros.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Column, String, Float, Integer, Boolean, DateTime, ForeignKey, Enum, ForeignKeyConstraint
)
from sqlalchemy.orm import relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


# ─────────────────────────────────────────────────────────────────────────
# Bloque 1 — Núcleo geoespacial (heredado)
# ─────────────────────────────────────────────────────────────────────────

class PerfilEstrategia(Base):
    __tablename__ = "perfiles_estrategia"

    id = Column(String, primary_key=True, default=_uuid)
    usuario_id = Column(String, ForeignKey("usuarios.id"), nullable=False, unique=True)
    nombre = Column(String, default="Perfil por defecto")
    tarifa_minima_aceptable = Column(Float, default=0.0)
    radio_busqueda_km = Column(Float, default=5.0)
    activo = Column(Boolean, default=True)
    creado_en = Column(DateTime, default=datetime.utcnow)

    usuario = relationship("Usuario", back_populates="perfil_estrategia")
    zonas = relationship("ZonaGeofencing", back_populates="perfil", cascade="all, delete-orphan")


class ZonaGeofencing(Base):
    __tablename__ = "zonas_geofencing"

    id = Column(String, primary_key=True, default=_uuid)
    perfil_id = Column(String, ForeignKey("perfiles_estrategia.id"), nullable=False)
    nombre = Column(String, nullable=False)
    # Polígono como lista de [lat, lng] serializada en JSON (texto)
    poligono_geojson = Column(String, nullable=False)
    tipo = Column(String, default="inclusion")  # "inclusion" | "exclusion"

    perfil = relationship("PerfilEstrategia", back_populates="zonas")


class DiccionarioEspacial(Base):
    __tablename__ = "diccionario_espacial"

    id = Column(String, primary_key=True, default=_uuid)
    texto_normalizado = Column(String, nullable=False, index=True)
    latitud = Column(Float, nullable=False)
    longitud = Column(Float, nullable=False)
    fuente = Column(String, default="osm")  # "osm" | "manual"


class CacheDireccionesApp(Base):
    __tablename__ = "cache_direcciones_app"

    id = Column(String, primary_key=True, default=_uuid)
    hash_sha256 = Column(String, nullable=False, unique=True, index=True)
    texto_original = Column(String, nullable=False)
    latitud = Column(Float, nullable=False)
    longitud = Column(Float, nullable=False)
    creado_en = Column(DateTime, default=datetime.utcnow)


# ─────────────────────────────────────────────────────────────────────────
# Bloque 2 — Capa de negocio
# ─────────────────────────────────────────────────────────────────────────

class EstadoUsuario(str, enum.Enum):
    PENDIENTE = "pendiente"     # registrado pero aún no ha pagado / activado
    ACTIVO = "activo"
    INACTIVO = "inactivo"       # desactivado por el admin o por saldo/plan agotado
    SUSPENDIDO = "suspendido"   # bloqueado manualmente por el admin


class Usuario(Base):
    """
    Un conductor. Se crea manualmente por el admin (tú) cuando alguien
    escribe al canal de WhatsApp pidiendo habilitar el bot.
    """
    __tablename__ = "usuarios"

    id = Column(String, primary_key=True, default=_uuid)
    nombre = Column(String, nullable=False)
    telefono = Column(String, nullable=False, unique=True, index=True)
    token_dispositivo = Column(String, unique=True, index=True, nullable=True)
    estado = Column(Enum(EstadoUsuario), default=EstadoUsuario.PENDIENTE)

    saldo_creditos = Column(Float, default=0.0)  # en RD$
    porcentaje_comision = Column(Float, default=0.15)

    creado_en = Column(DateTime, default=datetime.utcnow)
    notas_admin = Column(String, nullable=True)  # ej. "pagó via transferencia BHD 15/08"

    perfil_estrategia = relationship(
        "PerfilEstrategia", back_populates="usuario", uselist=False, cascade="all, delete-orphan"
    )
    transacciones = relationship("TransaccionCredito", back_populates="usuario", cascade="all, delete-orphan")
    suscripciones_horas = relationship("SuscripcionHoras", back_populates="usuario", cascade="all, delete-orphan")
    sugerencias = relationship("SugerenciaViaje", back_populates="usuario", cascade="all, delete-orphan")

    def plan_horas_vigente(self):
        """Devuelve la SuscripcionHoras activa y no vencida, si existe."""
        ahora = datetime.utcnow()
        for s in self.suscripciones_horas:
            if s.activa and s.fecha_fin > ahora:
                return s
        return None


class TipoTransaccion(str, enum.Enum):
    CARGA = "carga"                 # el admin le agrega saldo tras un pago
    CONSUMO_COMISION = "consumo_comision"  # se descuenta % por viaje confirmado
    AJUSTE_MANUAL = "ajuste_manual"        # corrección manual del admin


class TransaccionCredito(Base):
    __tablename__ = "transacciones_credito"

    id = Column(String, primary_key=True, default=_uuid)
    usuario_id = Column(String, ForeignKey("usuarios.id"), nullable=False)
    tipo = Column(Enum(TipoTransaccion), nullable=False)
    monto = Column(Float, nullable=False)  # positivo = entra, negativo = sale
    saldo_resultante = Column(Float, nullable=False)
    descripcion = Column(String, nullable=True)
    sugerencia_viaje_id = Column(String, ForeignKey("sugerencias_viaje.id"), nullable=True)
    creado_en = Column(DateTime, default=datetime.utcnow)

    usuario = relationship("Usuario", back_populates="transacciones")


class SuscripcionHoras(Base):
    """
    Plan por tiempo (6h / 8h / 12h). El admin la activa manualmente tras
    confirmar el pago. Mientras esté activa y no vencida, el motor puede
    generar sugerencias para ese usuario sin necesidad de saldo por viaje
    (según el modelo de negocio que elijas: por horas O por comisión, no
    ambos a la vez para el mismo viaje — ver suscripciones.py).
    """
    __tablename__ = "suscripciones_horas"

    id = Column(String, primary_key=True, default=_uuid)
    usuario_id = Column(String, ForeignKey("usuarios.id"), nullable=False)
    horas_contratadas = Column(Integer, nullable=False)  # 6, 8 o 12
    precio_pagado = Column(Float, nullable=True)
    fecha_inicio = Column(DateTime, default=datetime.utcnow)
    fecha_fin = Column(DateTime, nullable=False)
    activa = Column(Boolean, default=True)

    usuario = relationship("Usuario", back_populates="suscripciones_horas")


class DecisionMotor(str, enum.Enum):
    SUGERIR_ACEPTAR = "SUGERIR_ACEPTAR"
    SUGERIR_RECHAZAR_ZONA = "SUGERIR_RECHAZAR_ZONA"
    SUGERIR_RECHAZAR_TARIFA = "SUGERIR_RECHAZAR_TARIFA"


class DecisionConductor(str, enum.Enum):
    ACEPTO = "acepto"
    RECHAZO = "rechazo"
    SIN_REPORTAR = "sin_reportar"


class SugerenciaViaje(Base):
    """
    Registro de UNA evaluación del motor + lo que el conductor reportó
    haber hecho manualmente en la app de InDrive. Nunca representa una
    acción ejecutada por el sistema.
    """
    __tablename__ = "sugerencias_viaje"

    id = Column(String, primary_key=True, default=_uuid)
    usuario_id = Column(String, ForeignKey("usuarios.id"), nullable=False)

    texto_origen_crudo = Column(String, nullable=False)
    texto_destino_crudo = Column(String, nullable=False)
    tarifa_ofrecida = Column(Float, nullable=False)

    decision_motor = Column(Enum(DecisionMotor), nullable=False)
    motivo = Column(String, nullable=True)

    decision_conductor = Column(Enum(DecisionConductor), default=DecisionConductor.SIN_REPORTAR)
    ganancia_adicional_reportada = Column(Float, nullable=True)  # RD$ que el conductor dice haber ganado de más
    comision_cobrada = Column(Float, nullable=True)

    creado_en = Column(DateTime, default=datetime.utcnow)
    reportado_en = Column(DateTime, nullable=True)

    usuario = relationship("Usuario", back_populates="sugerencias")
