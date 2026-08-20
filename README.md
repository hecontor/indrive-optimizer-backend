# InDrive Optimizer — Proyecto de Grado ITLA (modo asistido)

Sistema de apoyo a la decisión para conductores de plataformas de
transporte por app: evalúa ofertas de viaje contra reglas configuradas
(tarifa mínima, zonas de interés) y **sugiere** aceptar o rechazar. El
conductor siempre toma la decisión final y toca la pantalla de la app
de transporte él mismo — el sistema nunca automatiza esa interacción.

## ⚠️ Alcance y límite de diseño (léelo primero)

Este proyecto **no** interactúa con la interfaz de InDrive ni de ninguna
otra plataforma de transporte: no lee su pantalla, no simula toques, no
usa `AccessibilityService`. La razón completa está en
[`docs/DECISIONES_TECNICAS.md`](docs/DECISIONES_TECNICAS.md) — en
resumen: automatizar eventos táctiles para evadir la detección de bots
de una plataforma comercial viola sus Términos de Servicio, sin importar
el fin educativo, y ese riesgo se agrava al convertirlo en un servicio
que se cobra a terceros.

En su lugar, el proyecto implementa un **modo asistido**: motor de
sugerencia + reporte manual del conductor. Ver el diagrama completo en
[`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md).

## Estructura

```
indrive-optimizer/
├── backend/          → API FastAPI + motor de decisión + créditos (Python)
├── android-bubble/   → Burbuja flotante (Kotlin / Android)
└── docs/
    ├── ARQUITECTURA.md        → mapa completo de módulos y contrato de API
    ├── MODELO_NEGOCIO.md      → línea de monetización (requisito ITLA)
    └── DECISIONES_TECNICAS.md → por qué no hay automatización de UI
```

## Inicio rápido

```bash
# 1. Backend
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python -m app.seed_datos_prueba
export INDRIVE_OPT_ADMIN_TOKEN="tu-token-de-admin"
uvicorn app.main:app --reload
# → http://127.0.0.1:8000  (panel conductor)
# → http://127.0.0.1:8000/admin  (panel admin)
# → http://127.0.0.1:8000/docs  (Swagger)

# 2. Pruebas
pytest tests/ -v   # 17 pruebas — todas verificadas antes de la entrega

# 3. App Android
# Abrir android-bubble/ en Android Studio, sincronizar Gradle, correr
# sobre un dispositivo/emulador API 26+.
```

Usuario de prueba ya cargado por el seed: teléfono `8095550001`, token
de dispositivo `TOKEN-DEMO-0001`, saldo RD$500.

## Próximos pasos sugeridos para completar el proyecto de grado

1. Implementar el CRUD de perfil de estrategia y zonas de geofencing
   desde el panel del conductor (ver pendientes en `ARQUITECTURA.md`).
2. Ejecutar el ETL de OpenStreetMap (`etl_osm.py`, heredado del
   proyecto original) contra el área real de trabajo del conductor
   piloto.
3. Ampliar `motor_decision.py` con más reglas (hora pico, clima).
4. Documentar en el informe formal la justificación de cada decisión
   técnica (ya está en los docstrings de cada módulo y en
   `docs/DECISIONES_TECNICAS.md`).
5. Atribución obligatoria de datos: si se publica el dataset de
   `diccionario_espacial` cargado desde OSM, debe incluir
   "© OpenStreetMap contributors" (licencia ODbL).
6. Piloto con un grupo reducido de conductores reales para medir tasa
   de aceptación de sugerencias y validar el modelo de comisión (ver
   métricas sugeridas en `docs/MODELO_NEGOCIO.md`).
