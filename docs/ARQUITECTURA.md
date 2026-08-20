# Arquitectura — InDrive Optimizer (modo asistido)

## Visión general

```
┌─────────────────────────────┐      HTTP local       ┌──────────────────────────────┐
│   App Android (Kotlin)       │  127.0.0.1:8000        │   Backend FastAPI (Python)    │
│   burbuja flotante            │ ─────────────────────▶ │                                │
│                               │                        │  motor_decision.py             │
│  - BubbleOverlayService       │ ◀───────────────────── │  geofencing.py / geocoding.py  │
│  - Panel de viajes (overlay)  │   sugerencia / estado  │  creditos.py                   │
│  - MainActivity (onboarding)  │                        │  main.py (API + panel admin)   │
└─────────────────────────────┘                        └──────────────┬────────────────┘
                                                                          │ SQLite local
                                                                          ▼
                                                                 indrive_optimizer.db
```

El backend corre **en el mismo teléfono** que la burbuja (ver
`DECISIONES_TECNICAS.md`, sección 4). No hay servidor remoto en el
alcance actual.

## Estructura de carpetas

```
indrive-optimizer/
├── backend/
│   ├── app/
│   │   ├── config.py             # tokens de admin, % comisión, planes de horas
│   │   ├── database.py           # engine SQLAlchemy (SQLite WAL)
│   │   ├── models.py             # 9 tablas (5 heredadas + 4 de negocio)
│   │   ├── schemas.py            # contratos Pydantic
│   │   ├── geofencing.py         # Ray Casting + Haversine
│   │   ├── geocoding.py          # texto → coordenadas (caché SHA-256 + FTS5)
│   │   ├── motor_decision.py     # evalúa oferta → SUGERENCIA (nunca ejecuta)
│   │   ├── creditos.py           # comisión por viaje / plan por horas
│   │   ├── auth.py               # X-Admin-Token / X-Device-Token
│   │   ├── seed_datos_prueba.py  # datos de prueba sin internet
│   │   └── main.py               # API + panel conductor + panel admin
│   ├── templates/
│   │   ├── index.html            # panel técnico local del conductor
│   │   └── admin.html            # panel admin (crear/activar/cargar usuarios)
│   ├── tests/test_sistema.py     # 17 pruebas — geofencing, geocoding, motor,
│   │                              #   créditos y endpoints vía TestClient
│   └── requirements.txt
│
├── android-bubble/
│   └── app/src/main/java/com/indriveoptimizer/bubble/
│       ├── MainActivity.kt              # onboarding: permiso overlay + vincular teléfono
│       ├── BubbleApplication.kt
│       ├── service/BubbleOverlayService.kt   # burbuja + panel flotante (pieza central)
│       ├── network/ApiService.kt        # contrato Retrofit 1:1 con main.py
│       ├── network/ApiClient.kt         # cliente HTTP + interceptor de auth
│       ├── model/ApiModels.kt           # data classes espejo de schemas.py
│       ├── storage/TokenStore.kt        # token cifrado en disco
│       └── receiver/BootReceiver.kt     # re-arranca burbuja tras reinicio
│
└── docs/
    ├── ARQUITECTURA.md           (este archivo)
    ├── MODELO_NEGOCIO.md
    └── DECISIONES_TECNICAS.md
```

## Contrato de la API (backend ↔ burbuja)

| Endpoint | Quién lo llama | Qué hace |
|---|---|---|
| `POST /api/auth/registrar-dispositivo` | MainActivity (una vez) | Vincula el token del teléfono con el usuario ya creado por el admin |
| `GET /api/bot/estado` | Burbuja (polling cada 30s + al abrir panel) | Estado de cuenta, saldo, plan, resumen del día |
| `POST /api/bot/evaluar-viaje` | Panel de viajes, al tocar "Evaluar" | Corre `motor_decision.py`, devuelve sugerencia |
| `POST /api/bot/confirmar-viaje` | Panel de viajes, al tocar "Acepté"/"Rechacé" | Registra el reporte manual del conductor; si aceptó, cobra comisión si aplica |
| `GET /api/bot/historial` | Panel de viajes, al abrirse | Últimos viajes reportados |
| `POST /api/admin/usuarios` | Panel admin | Crea un conductor tras confirmar pago por WhatsApp |
| `POST /api/admin/usuarios/{id}/activar` \| `/desactivar` \| `/suspender` | Panel admin | Cambia estado de cuenta |
| `POST /api/admin/usuarios/{id}/cargar-creditos` | Panel admin | Suma saldo tras un pago |
| `POST /api/admin/usuarios/{id}/activar-plan-horas` | Panel admin | Activa/extiende plan de 6/8/12h |

## Los tres comportamientos de la burbuja (mapeo de gestos)

Del requerimiento original:

1. **Indicar si el bot está funcionando** → `punto_estado` en
   `vista_burbuja.xml`, actualizado por
   `BubbleOverlayService.refrescarEstadoPeriodicamente()` cada 30s
   (verde = activo, rojo = inactivo/sin conexión).
2. **Abrir el panel técnico/configuración/suscripción** → botón
   "⚙️ Abrir configuración técnica y suscripción" dentro del panel de
   viajes, que abre `http://127.0.0.1:8000/` en el navegador del
   sistema (`abrirPanelTecnicoEnNavegador()`).
3. **Mostrar viajes tomados y parámetros al tocar la burbuja** → tap
   simple (sin arrastre) sobre la burbuja llama a `alternarPanel()`,
   que muestra `vista_panel_viajes.xml` con estado, saldo, formulario
   de evaluación e historial.

Se resolvió la ambigüedad de "clic" en los puntos 2 y 3 del
requerimiento así: **tap en la burbuja = panel de viajes** (uso
frecuente); **botón dentro del panel = configuración técnica** (uso
ocasional). Esto evita que dos comportamientos distintos compitan por
el mismo gesto.

## CRUD de perfil de estrategia — pendiente de implementar

`templates/index.html` ya tiene el formulario para editar
`tarifa_minima_aceptable` y `radio_busqueda_km`, pero el endpoint
`PUT /api/bot/perfil` no está incluido en este scaffold para mantenerlo
enfocado. Es una extensión directa de `main.py` siguiendo el mismo
patrón que los demás endpoints de `/api/bot/*`: recibir
`Depends(requerir_usuario)`, cargar `usuario.perfil_estrategia`,
actualizar campos, `db.commit()`.

De igual forma, la gestión de `ZonaGeofencing` (dibujar/editar
polígonos desde el panel) no está incluida — el `seed_datos_prueba.py`
crea una zona de ejemplo, pero un CRUD completo de zonas (con un mapa
interactivo) es trabajo futuro razonable a documentar en el informe.

## Cómo correr el proyecto

### Backend
```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python -m app.seed_datos_prueba  # datos de prueba, opcional
export INDRIVE_OPT_ADMIN_TOKEN="elige-un-token-seguro"
uvicorn app.main:app --reload
```
Panel conductor: http://127.0.0.1:8000/
Panel admin: http://127.0.0.1:8000/admin
Docs interactivas: http://127.0.0.1:8000/docs

### Pruebas del backend
```bash
cd backend && source venv/bin/activate
pytest tests/ -v
```
(17 pruebas: geofencing, geocoding, motor de decisión, créditos, y
endpoints de la API vía `TestClient`.)

### App Android
Abrir la carpeta `android-bubble/` en Android Studio (Koala o superior),
dejar que sincronice Gradle, y correr sobre un dispositivo o emulador
con API 26+. Antes de compilar en un dispositivo físico, correr el
backend en ese mismo teléfono (Termux, por ejemplo) o exponerlo en la
red local y cambiar `BASE_URL_LOCAL` en `ApiClient.kt`.
