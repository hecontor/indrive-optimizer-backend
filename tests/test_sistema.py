import json
import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.database import Base
from app import models
from app.geofencing import punto_en_poligono, distancia_haversine_km
from app.geocoding import normalizar_texto, hash_direccion
from app.motor_decision import evaluar_viaje
from app.creditos import cargar_creditos, activar_plan_horas, cobrar_comision_por_viaje, usuario_puede_operar

POLIGONO_CUADRADO = [(18.4750, -69.9450), (18.4750, -69.9250), (18.4600, -69.9250), (18.4600, -69.9450)]


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    # Tabla FTS5 para geocoding
    session.execute(text("""
        CREATE VIRTUAL TABLE diccionario_espacial_fts
        USING fts5(texto_normalizado, content='diccionario_espacial', content_rowid='rowid')
    """))
    yield session
    session.close()


def _usuario_con_perfil_y_zona(db_session, tarifa_minima=200.0, saldo=500.0):
    usuario = models.Usuario(
        nombre="Test", telefono="8090001111", token_dispositivo="TK1",
        estado=models.EstadoUsuario.ACTIVO, saldo_creditos=saldo,
    )
    db_session.add(usuario)
    db_session.flush()

    perfil = models.PerfilEstrategia(usuario_id=usuario.id, tarifa_minima_aceptable=tarifa_minima)
    db_session.add(perfil)
    db_session.flush()

    db_session.add(models.ZonaGeofencing(
        perfil_id=perfil.id, nombre="Zona test",
        poligono_geojson=json.dumps(POLIGONO_CUADRADO), tipo="inclusion",
    ))

    for texto, lat, lng in [
        ("winston churchill", 18.4715, -69.9385),
        ("ensanche naco", 18.4680, -69.9300),
        ("garrido km 14", 18.5100, -70.0700),
    ]:
        db_session.add(models.DiccionarioEspacial(texto_normalizado=texto, latitud=lat, longitud=lng))

    db_session.commit()

    db_session.execute(text("""
        INSERT INTO diccionario_espacial_fts(rowid, texto_normalizado)
        SELECT rowid, texto_normalizado FROM diccionario_espacial
    """))
    db_session.commit()

    return usuario


# ── Geofencing ──────────────────────────────────────────────────────

def test_punto_dentro_del_poligono():
    assert punto_en_poligono(18.47, -69.935, POLIGONO_CUADRADO) is True


def test_punto_fuera_del_poligono():
    assert punto_en_poligono(18.51, -70.07, POLIGONO_CUADRADO) is False


def test_haversine_distancia_cero_mismo_punto():
    assert distancia_haversine_km(18.47, -69.93, 18.47, -69.93) == pytest.approx(0.0, abs=1e-6)


def test_haversine_distancia_conocida():
    # Santo Domingo -> Santiago, RD, aprox 125-130km en línea recta
    d = distancia_haversine_km(18.4861, -69.9312, 19.4517, -70.6970)
    assert 110 < d < 140


# ── Geocoding: normalización y hash deterministas ──────────────────

def test_normalizacion_texto():
    assert normalizar_texto("  Av. Winston CHURCHILL  ") == "av. winston churchill"
    assert normalizar_texto("Ensanche Ñaco") == "ensanche naco"


def test_hash_deterministico():
    h1 = hash_direccion(normalizar_texto("Piantini"))
    h2 = hash_direccion(normalizar_texto("piantini"))
    assert h1 == h2
    assert len(h1) == 64  # sha256 hex


# ── Motor de decisión: acepta, rechaza por zona, rechaza por tarifa ─

def test_motor_sugiere_aceptar(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session)
    resultado = evaluar_viaje(db_session, usuario, "Winston Churchill", "Ensanche Naco", 300)
    assert resultado.decision == models.DecisionMotor.SUGERIR_ACEPTAR


def test_motor_rechaza_por_zona(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session)
    resultado = evaluar_viaje(db_session, usuario, "Winston Churchill", "Garrido Km 14", 300)
    assert resultado.decision == models.DecisionMotor.SUGERIR_RECHAZAR_ZONA


def test_motor_rechaza_por_tarifa(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session, tarifa_minima=500.0)
    resultado = evaluar_viaje(db_session, usuario, "Winston Churchill", "Ensanche Naco", 300)
    assert resultado.decision == models.DecisionMotor.SUGERIR_RECHAZAR_TARIFA


# ── Créditos: carga, planes por horas, cobro de comisión ───────────

def test_cargar_creditos(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session, saldo=0.0)
    tx = cargar_creditos(db_session, usuario, 250.0, "pago inicial")
    assert usuario.saldo_creditos == 250.0
    assert tx.saldo_resultante == 250.0


def test_cobro_comision_sin_plan_horas(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session, saldo=500.0)
    usuario.porcentaje_comision = 0.15
    sugerencia = models.SugerenciaViaje(
        usuario_id=usuario.id, texto_origen_crudo="a", texto_destino_crudo="b",
        tarifa_ofrecida=450, decision_motor=models.DecisionMotor.SUGERIR_ACEPTAR,
    )
    db_session.add(sugerencia)
    db_session.commit()

    comision, tx = cobrar_comision_por_viaje(db_session, usuario, sugerencia, ganancia_adicional_reportada=100.0)
    assert comision == pytest.approx(15.0)
    assert usuario.saldo_creditos == pytest.approx(485.0)
    assert tx is not None


def test_plan_horas_evita_cobro_por_viaje(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session, saldo=500.0)
    activar_plan_horas(db_session, usuario, horas=8, precio_pagado=190.0)

    sugerencia = models.SugerenciaViaje(
        usuario_id=usuario.id, texto_origen_crudo="a", texto_destino_crudo="b",
        tarifa_ofrecida=450, decision_motor=models.DecisionMotor.SUGERIR_ACEPTAR,
    )
    db_session.add(sugerencia)
    db_session.commit()

    comision, tx = cobrar_comision_por_viaje(db_session, usuario, sugerencia, ganancia_adicional_reportada=100.0)
    assert comision == 0.0
    assert tx is None
    assert usuario.saldo_creditos == 500.0  # no se tocó


def test_usuario_no_puede_operar_sin_saldo_ni_plan(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session, saldo=0.0)
    puede, motivo = usuario_puede_operar(usuario)
    assert puede is False
    assert "saldo" in motivo.lower() or "recarga" in motivo.lower()


def test_usuario_inactivo_no_puede_operar(db_session):
    usuario = _usuario_con_perfil_y_zona(db_session, saldo=100.0)
    usuario.estado = models.EstadoUsuario.INACTIVO
    puede, _ = usuario_puede_operar(usuario)
    assert puede is False


# ── Endpoints de la API vía TestClient ──────────────────────────────

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("INDRIVE_OPT_DB_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("INDRIVE_OPT_ADMIN_TOKEN", "test-admin-token")

    # Reimport limpio para que main.py tome la nueva DATABASE_URL
    for mod in list(sys.modules):
        if mod.startswith("app."):
            del sys.modules[mod]
    from app.main import app as fastapi_app  # noqa
    return TestClient(fastapi_app)


def test_endpoint_admin_crear_y_listar_usuario(client):
    r = client.post(
        "/api/admin/usuarios",
        json={"nombre": "Juan Perez", "telefono": "8291234567", "porcentaje_comision": 0.2},
        headers={"X-Admin-Token": "test-admin-token"},
    )
    assert r.status_code == 200
    usuario_id = r.json()["id"]

    r2 = client.get("/api/admin/usuarios", headers={"X-Admin-Token": "test-admin-token"})
    assert r2.status_code == 200
    assert any(u["id"] == usuario_id for u in r2.json())


def test_endpoint_admin_requiere_token(client):
    r = client.get("/api/admin/usuarios", headers={"X-Admin-Token": "token-incorrecto"})
    assert r.status_code == 401


def test_endpoint_activar_plan_y_estado_bot(client):
    r = client.post(
        "/api/admin/usuarios",
        json={"nombre": "Ana", "telefono": "8299998888"},
        headers={"X-Admin-Token": "test-admin-token"},
    )
    usuario_id = r.json()["id"]

    client.post(
        "/api/auth/registrar-dispositivo",
        json={"telefono": "8299998888", "token_dispositivo": "TK-ANA"},
    )

    client.post(
        f"/api/admin/usuarios/{usuario_id}/activar-plan-horas",
        json={"horas": 6},
        headers={"X-Admin-Token": "test-admin-token"},
    )

    r_estado = client.get("/api/bot/estado", headers={"X-Device-Token": "TK-ANA"})
    assert r_estado.status_code == 200
    body = r_estado.json()
    assert body["estado"] == "activo"
    assert body["plan_horas_activo"] is True
