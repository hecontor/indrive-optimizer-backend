"""
Geofencing: determina si un punto (lat, lng) cae dentro de un polígono
mediante Ray Casting, y calcula distancias con la fórmula de Haversine.
"""
import json
import math
from typing import List, Tuple


def punto_en_poligono(lat: float, lng: float, poligono: List[Tuple[float, float]]) -> bool:
    """
    Ray Casting: lanza un rayo horizontal desde el punto hacia +infinito en
    longitud y cuenta cuántas veces cruza los bordes del polígono. Impar =
    dentro, par = fuera.
    poligono: lista de (lat, lng) en orden, cerrado o no.
    """
    n = len(poligono)
    if n < 3:
        return False

    dentro = False
    j = n - 1
    for i in range(n):
        lat_i, lng_i = poligono[i]
        lat_j, lng_j = poligono[j]

        interseca = ((lat_i > lat) != (lat_j > lat)) and (
            lng < (lng_j - lng_i) * (lat - lat_i) / (lat_j - lat_i + 1e-15) + lng_i
        )
        if interseca:
            dentro = not dentro
        j = i
    return dentro


def punto_en_geojson(lat: float, lng: float, poligono_geojson: str) -> bool:
    """Deserializa el polígono guardado en la BD y evalúa el punto."""
    coords = json.loads(poligono_geojson)
    poligono = [(p[0], p[1]) for p in coords]
    return punto_en_poligono(lat, lng, poligono)


def distancia_haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distancia en línea recta entre dos coordenadas, en kilómetros."""
    r = 6371.0  # radio de la Tierra en km
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return r * c
