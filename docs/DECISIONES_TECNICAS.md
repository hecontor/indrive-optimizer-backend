# Decisiones técnicas — InDrive Optimizer

## 1. Por qué el sistema NO automatiza la interfaz de InDrive

Esta es la decisión de diseño más importante del proyecto y condiciona
toda la arquitectura.

**La decisión:** ninguna parte del sistema (backend ni app Android) lee
la pantalla de InDrive, simula toques, ni ejecuta acciones dentro de esa
app. El motor de decisión (`motor_decision.py`) **sugiere**; el
conductor **decide y ejecuta manualmente**, tocando la pantalla de
InDrive él mismo.

**Por qué:**

- Automatizar eventos táctiles para que una app de terceros los procese
  como si vinieran de un humano es, por definición, un intento de evadir
  la detección de bots de esa plataforma. Esto ocurre sin importar si el
  motivo declarado es académico, de investigación, o de eficiencia para
  el conductor.
- Viola los Términos de Servicio de InDrive de forma directa. El riesgo
  no es hipotético: significa bloqueo de cuenta para el conductor que
  use la app, con su ingreso real en juego.
- Al convertir esto en un producto que se vende a terceros (ver
  `MODELO_NEGOCIO.md`), el riesgo deja de ser "mi proyecto de tesis" y
  pasa a ser "estoy operando un servicio comercial que automatiza las
  cuentas de otras personas dentro de una plataforma que no lo permite".
  Eso no cambia por estar bien intencionado.

**Qué se hizo en su lugar — el modo asistido:**

1. El conductor ve la oferta en InDrive (origen, destino, tarifa) igual
   que siempre.
2. Abre el panel flotante (burbuja) y escribe esos tres datos en un
   formulario simple.
3. El motor de decisión (`motor_decision.py`) evalúa la oferta contra
   las reglas configuradas (tarifa mínima, zonas de interés/exclusión) y
   devuelve una sugerencia: ACEPTAR o RECHAZAR, con motivo.
4. El conductor lee la sugerencia y decide. Si está de acuerdo, toca él
   mismo "Aceptar" o "Rechazar" en InDrive — un acto 100% humano.
5. Vuelve al panel y reporta qué hizo (y, si aceptó, cuánto ganó de
   más). Este reporte es lo único que el sistema registra como "acción
   tomada" — nunca una acción que el sistema ejecutó.

Este modelo es defendible académicamente y operacionalmente: el valor
del proyecto está en la arquitectura de datos geoespaciales, el motor de
reglas, y el sistema de créditos — no en si el toque final lo da un
humano o un script.

## 2. Por qué no se usa AccessibilityService

Un `AccessibilityService` de Android puede leer el contenido de la
pantalla de otras apps y despachar gestos. Es la vía técnica típica para
"leer ofertas automáticamente" o "tocar botones automáticamente" sin
usar la cámara de un emulador.

Se descartó por la misma razón del punto 1: leer y actuar sobre la UI de
InDrive sin su consentimiento cae dentro de la misma categoría de
automatización que evade los mecanismos de la plataforma, incluso si
técnicamente Android lo permite para casos de accesibilidad legítima
(lectores de pantalla, etc.). El permiso `BIND_ACCESSIBILITY_SERVICE` ni
siquiera se declara en el `AndroidManifest.xml` de este proyecto.

## 3. Por qué la entrada de datos es manual (formulario) y no notificaciones

Una alternativa considerada fue usar `NotificationListenerService` (API
estándar de Android, la misma que usan apps como gestores de
notificaciones) para leer el texto de una posible notificación de oferta
de viaje, sin tocar la pantalla ni inyectar gestos.

Se decidió NO incluirla en el alcance actual porque:

- No hay garantía de que InDrive emita notificaciones con el detalle de
  origen/destino/tarifa en un formato parseable y estable — depende de
  una app de terceros que puede cambiar sin aviso.
- Aunque técnicamente no es "automatización de toques", sigue siendo
  extracción de datos de una app de terceros sin una API pública para
  ello, lo cual amerita su propia evaluación de riesgo antes de
  construirse.
- El formulario manual, aunque más lento, es inequívocamente seguro:
  el conductor transcribe lo que ve, con control total.

Si el equipo decide explorarlo como trabajo futuro, debe documentarse
como una función opcional y auditable, nunca como el mecanismo principal.

## 4. Por qué el backend corre localmente en el teléfono, no en un servidor remoto

El alcance actual asume que cada conductor corre su propia instancia de
FastAPI localmente (`127.0.0.1:8000`), con su propia base SQLite. Esto:

- Simplifica la privacidad: los datos del conductor no salen de su
  teléfono salvo el ETL opcional de OpenStreetMap.
- Evita construir infraestructura multi-tenant para el alcance de un
  proyecto de grado.
- Es coherente con el README original del proyecto ("todo corre 100% en
  tu computadora/teléfono como cualquier API REST").

Migrar a un servidor central compartido (necesario si se quisiera
automatizar más el flujo de habilitación de usuarios, por ejemplo) está
fuera del alcance actual y debería re-evaluarse contra los Términos de
Servicio de InDrive antes de escalarse — ver `MODELO_NEGOCIO.md`.

## 5. Autenticación simple (sin JWT)

Se usa un token opaco (`X-Device-Token`) por conductor y un token fijo
de administrador (`X-Admin-Token`), en vez de JWT con expiración y
refresh. Es suficiente para el alcance actual (un admin, pocos
conductores, backend local). Mejora futura documentada, no implementada:
rotación de tokens y expiración.

## 6. Por qué el cobro de comisión depende de un reporte manual del conductor

El sistema no puede verificar de forma independiente cuánto ganó
realmente el conductor en un viaje — no lee InDrive. El monto de
"ganancia adicional" que dispara la comisión es autoreportado. Esto es
una limitación reconocida, no un descuido:

- Para el alcance de un proyecto de grado, es aceptable y debe
  declararse como tal en el informe.
- Mitigación operativa: al ser un modelo con pocos usuarios manejados
  directamente por el admin vía WhatsApp, existe control social/manual
  (el admin puede preguntar, auditar por conversación, o suspender
  cuentas con reportes inconsistentes).
- Trabajo futuro: firma del conductor con captura de pantalla del
  resumen de InDrive al final del viaje, adjunta manualmente, como
  evidencia — sigue sin requerir automatización de UI.
