"""Contratos Pydantic de entrada/salida de la API."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# ── Evaluación de viaje (modo asistido) ────────────────────────────────

class EvaluarViajeRequest(BaseModel):
    texto_origen_crudo: str = Field(..., examples=["Av. Winston Churchill"])
    texto_destino_crudo: str = Field(..., examples=["Ensanche Naco"])
    tarifa_ofrecida: float = Field(..., gt=0)


class EvaluarViajeResponse(BaseModel):
    sugerencia_id: str
    decision: str  # SUGERIR_ACEPTAR | SUGERIR_RECHAZAR_ZONA | SUGERIR_RECHAZAR_TARIFA
    motivo: str
    tarifa_minima_configurada: float
    saldo_actual: float
    plan_horas_activo: bool


class ConfirmarViajeRequest(BaseModel):
    sugerencia_id: str
    decision_conductor: str  # "acepto" | "rechazo"
    ganancia_adicional_reportada: Optional[float] = Field(
        default=None,
        description="Cuánto de más ganó el conductor sobre la tarifa base, si aceptó el viaje.",
    )


class ConfirmarViajeResponse(BaseModel):
    ok: bool
    comision_cobrada: Optional[float] = None
    saldo_resultante: Optional[float] = None
    mensaje: str


# ── Estado del bot (para la burbuja) ───────────────────────────────────

class EstadoBotResponse(BaseModel):
    usuario_id: str
    nombre: str
    estado: str
    saldo_creditos: float
    plan_horas_activo: bool
    plan_horas_expira_en: Optional[datetime] = None
    viajes_sugeridos_hoy: int
    viajes_aceptados_hoy: int


class HistorialViajeItem(BaseModel):
    id: str
    texto_origen_crudo: str
    texto_destino_crudo: str
    tarifa_ofrecida: float
    decision_motor: str
    decision_conductor: str
    ganancia_adicional_reportada: Optional[float]
    comision_cobrada: Optional[float]
    creado_en: datetime


# ── Registro de dispositivo (vincula el token de la burbuja) ──────────

class RegistrarDispositivoRequest(BaseModel):
    telefono: str
    token_dispositivo: str


class RegistrarDispositivoResponse(BaseModel):
    ok: bool
    mensaje: str


# ── Admin ───────────────────────────────────────────────────────────────

class CrearUsuarioRequest(BaseModel):
    nombre: str
    telefono: str
    porcentaje_comision: float = 0.15
    notas_admin: Optional[str] = None


class CargarCreditosRequest(BaseModel):
    monto: float = Field(..., gt=0)
    descripcion: Optional[str] = None


class ActivarPlanHorasRequest(BaseModel):
    horas: int = Field(..., description="6, 8 o 12")
    precio_pagado: Optional[float] = None


class UsuarioAdminResponse(BaseModel):
    id: str
    nombre: str
    telefono: str
    estado: str
    saldo_creditos: float
    porcentaje_comision: float
    plan_horas_activo: bool
    creado_en: datetime

    class Config:
        from_attributes = True
