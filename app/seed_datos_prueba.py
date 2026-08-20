"""
Pobla la base con datos de prueba, sin depender de internet:
  - Un usuario demo ya ACTIVO con saldo.
  - Un perfil de estrategia con tarifa mínima.
  - Una zona de geofencing de inclusión (Piantini-Naco, Santo Domingo).
  - 5 direcciones de ejemplo + la tabla virtual FTS5 para poder resolverlas.

Ejecutar con:  python -m app.seed_datos_prueba
"""
import json

from sqlalchemy import text

from app.database import Base, engine, SessionLocal
from app.models import Usuario, PerfilEstrategia, ZonaGeofencing, DiccionarioEspacial, EstadoUsuario


# Polígono aproximado (lat, lng) que cubre Piantini y Naco, Santo Domingo.
POLIGONO_PIANTINI_NACO = [
    [18.4750, -69.9450],
    [18.4750, -69.9250],
    [18.4600, -69.9250],
    [18.4600, -69.9450],
]

DIRECCIONES_DEMO = [
    ("Av. Winston Churchill", 18.4715, -69.9385),
    ("Ensanche Naco", 18.4680, -69.9300),
    ("Av. Abraham Lincoln", 18.4690, -69.9400),
    ("Piantini", 18.4730, -69.9350),
    ("Garrido Km 14", 18.5100, -70.0700),  # fuera de la zona a propósito
]


def poblar():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Usuario).filter_by(telefono="8095550001").first():
            print("Los datos de prueba ya existen. No se hace nada.")
            return

        usuario = Usuario(
            nombre="Conductor Demo",
            telefono="8095550001",
            token_dispositivo="TOKEN-DEMO-0001",
            estado=EstadoUsuario.ACTIVO,
            saldo_creditos=500.0,
            porcentaje_comision=0.15,
        )
        db.add(usuario)
        db.flush()

        perfil = PerfilEstrategia(
            usuario_id=usuario.id,
            nombre="Perfil demo",
            tarifa_minima_aceptable=200.0,
            radio_busqueda_km=5.0,
        )
        db.add(perfil)
        db.flush()

        db.add(
            ZonaGeofencing(
                perfil_id=perfil.id,
                nombre="Piantini-Naco",
                poligono_geojson=json.dumps(POLIGONO_PIANTINI_NACO),
                tipo="inclusion",
            )
        )

        for texto, lat, lng in DIRECCIONES_DEMO:
            db.add(DiccionarioEspacial(texto_normalizado=texto.lower(), latitud=lat, longitud=lng))

        db.commit()

        # Tabla virtual FTS5 sobre diccionario_espacial, apuntando por rowid
        db.execute(text("""
            CREATE VIRTUAL TABLE IF NOT EXISTS diccionario_espacial_fts
            USING fts5(texto_normalizado, content='diccionario_espacial', content_rowid='rowid')
        """))
        db.execute(text("""
            INSERT INTO diccionario_espacial_fts(rowid, texto_normalizado)
            SELECT rowid, texto_normalizado FROM diccionario_espacial
        """))
        db.commit()

        print(f"Datos de prueba creados. Usuario demo: {usuario.telefono} / token: {usuario.token_dispositivo}")
    finally:
        db.close()


if __name__ == "__main__":
    poblar()
