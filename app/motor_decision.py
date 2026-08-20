"""
Motor de decisión — MODO ASISTIDO.

Este módulo es el corazón del proyecto y también su límite más importante:
evalúa una oferta de viaje (origen, destino, tarifa) y devuelve una
SUGERENCIA. No interactúa con InDrive, no simula toques, no lee la
pantalla de otra app. Su único contrato es:

    entrada:  texto_origen, texto_destino, tarifa_ofrecida
    salida:   DecisionMotor (SUGERIR_ACEPTAR / SUGERIR_RECHAZAR_*) + motivo

La ejecución de la decisión —tocar "Aceptar" o "Rechazar" en la app— es
siempre un acto humano del conductor. Este motor nunca cierra ese último
paso.
"""
from sqlalchemy.orm import Session

from app.geocoding import resolver_direccion, DireccionNoEncontrada
from app.geofencing import punto_en_geojson
from app.models import PerfilEstrategia, ZonaGeofencing, DecisionMotor, Usuario


class EvaluacionViaje:
    def __init__(self, decision: DecisionMotor, motivo: str):
        self.decision = decision
        self.motivo = motivo


def evaluar_viaje(
    db: Session,
    usuario: Usuario,
    texto_origen_crudo: str,
    texto_destino_crudo: str,
    tarifa_ofrecida: float,
) -> EvaluacionViaje:
    perfil: PerfilEstrategia | None = usuario.perfil_estrategia
    if perfil is None:
        return EvaluacionViaje(
            DecisionMotor.SUGERIR_RECHAZAR_TARIFA,
            "El usuario no tiene un perfil de estrategia configurado todavía.",
        )

    # 1. Regla de tarifa mínima — se evalúa primero porque es la más barata
    #    computacionalmente (no requiere geocoding).
    if tarifa_ofrecida < perfil.tarifa_minima_aceptable:
        return EvaluacionViaje(
            DecisionMotor.SUGERIR_RECHAZAR_TARIFA,
            f"Tarifa RD${tarifa_ofrecida:.0f} por debajo del mínimo configurado "
            f"(RD${perfil.tarifa_minima_aceptable:.0f}).",
        )

    # 2. Resolver coordenadas de origen y destino
    try:
        lat_o, lng_o = resolver_direccion(db, texto_origen_crudo)
        lat_d, lng_d = resolver_direccion(db, texto_destino_crudo)
    except DireccionNoEncontrada as e:
        return EvaluacionViaje(
            DecisionMotor.SUGERIR_RECHAZAR_ZONA,
            f"No se pudo ubicar la dirección: {e}",
        )

    # 3. Evaluar zonas — exclusión gana sobre inclusión
    zonas = perfil.zonas
    zonas_exclusion = [z for z in zonas if z.tipo == "exclusion"]
    zonas_inclusion = [z for z in zonas if z.tipo == "inclusion"]

    def en_alguna(zonas_lista, lat, lng):
        return any(punto_en_geojson(lat, lng, z.poligono_geojson) for z in zonas_lista)

    if zonas_exclusion and (
        en_alguna(zonas_exclusion, lat_o, lng_o) or en_alguna(zonas_exclusion, lat_d, lng_d)
    ):
        return EvaluacionViaje(
            DecisionMotor.SUGERIR_RECHAZAR_ZONA,
            "Origen o destino cae dentro de una zona de exclusión configurada.",
        )

    if zonas_inclusion and not (
        en_alguna(zonas_inclusion, lat_o, lng_o) and en_alguna(zonas_inclusion, lat_d, lng_d)
    ):
        return EvaluacionViaje(
            DecisionMotor.SUGERIR_RECHAZAR_ZONA,
            "Origen y/o destino fuera de las zonas de interés configuradas.",
        )

    # 4. Todo en orden -> se sugiere aceptar
    return EvaluacionViaje(
        DecisionMotor.SUGERIR_ACEPTAR,
        "Tarifa aceptable y dentro de zona configurada.",
    )
