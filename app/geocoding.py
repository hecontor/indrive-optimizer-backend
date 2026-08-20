"""
Geocodificación local: convierte texto de dirección (tal como el conductor
lo escribe o tal como aparece en la notificación de la oferta) en
coordenadas, usando:
  1. Caché por hash SHA-256 del texto normalizado (evita recomputar).
  2. Búsqueda FTS5 sobre diccionario_espacial (cargado vía ETL de OSM o
     datos de prueba) si no hay caché.
"""
import hashlib
import re
import unicodedata

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import CacheDireccionesApp, DiccionarioEspacial


def normalizar_texto(texto_crudo: str) -> str:
    """minúsculas, sin acentos, sin espacios repetidos/extremos."""
    t = texto_crudo.strip().lower()
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r"\s+", " ", t)
    return t


def hash_direccion(texto_normalizado: str) -> str:
    return hashlib.sha256(texto_normalizado.encode("utf-8")).hexdigest()


class DireccionNoEncontrada(Exception):
    pass


def resolver_direccion(db: Session, texto_crudo: str) -> tuple[float, float]:
    """
    Devuelve (lat, lng) para un texto de dirección.
    Lanza DireccionNoEncontrada si no hay match ni en caché ni en FTS5.
    """
    normalizado = normalizar_texto(texto_crudo)
    h = hash_direccion(normalizado)

    cacheada = db.query(CacheDireccionesApp).filter_by(hash_sha256=h).first()
    if cacheada:
        return cacheada.latitud, cacheada.longitud

    # Búsqueda FTS5 sobre diccionario_espacial. Se asume que existe una
    # tabla virtual `diccionario_espacial_fts` creada en el ETL/seed.
    # FTS5 trata '.', '-', etc. como sintaxis de consulta especial, y
    # direcciones reales vienen llenas de eso ("Av.", "Km 14-A"...).
    # Se envuelve como frase literal (comillas dobles) para que FTS5 la
    # trate como texto plano y no como un operador.
    consulta_fts = '"' + normalizado.replace('"', '""') + '"'

    fila = db.execute(
        text(
            """
            SELECT de.latitud, de.longitud
            FROM diccionario_espacial_fts fts
            JOIN diccionario_espacial de ON de.rowid = fts.rowid
            WHERE diccionario_espacial_fts MATCH :consulta
            ORDER BY rank
            LIMIT 1
            """
        ),
        {"consulta": consulta_fts},
    ).first()

    if fila is None:
        raise DireccionNoEncontrada(f"No se pudo resolver: '{texto_crudo}'")

    lat, lng = fila[0], fila[1]

    db.add(
        CacheDireccionesApp(
            hash_sha256=h,
            texto_original=texto_crudo,
            latitud=lat,
            longitud=lng,
        )
    )
    db.commit()

    return lat, lng
