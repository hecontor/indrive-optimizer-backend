# Modelo de negocio — InDrive Optimizer

Este documento cubre la línea de monetización requerida por la
institución para el proyecto de grado, y el flujo operativo manual que
la sostiene mientras el proyecto no tiene una pasarela de pago
integrada.

## 1. Canal de adquisición: WhatsApp

1. El conductor se entera del bot (boca a boca, redes, etc.) y escribe
   al número de WhatsApp designado como canal de soporte/admin.
2. El admin (tú) explica el funcionamiento y los dos modelos de cobro
   disponibles (sección 2).
3. El conductor transfiere el pago a la cuenta bancaria del admin.
4. El admin confirma la recepción del pago y:
   - Crea al usuario en el panel admin (`/admin`, `POST
     /api/admin/usuarios`) con su nombre y teléfono.
   - Activa su cuenta (`POST /api/admin/usuarios/{id}/activar`).
   - Carga su saldo o activa su plan de horas, según lo acordado.
5. El conductor abre la app Android, vincula su teléfono
   (`POST /api/auth/registrar-dispositivo`), y ya puede usar la burbuja.

Todo este flujo es manual por diseño — no hay checkout automático ni
webhook de banco. Es apropiado para el volumen esperado de un proyecto
de grado y evita la complejidad (y el riesgo regulatorio) de procesar
pagos en producción sin las validaciones necesarias.

## 2. Dos modelos de cobro (el conductor elige, o tú decides cuál ofrecer)

### A) Comisión por viaje (porcentaje de la ganancia adicional)

- El conductor recarga saldo (ej. RD$250).
- Por cada viaje que el conductor **reporta como aceptado**, si indica
  cuánto ganó "de más" sobre lo que hubiera aceptado sin el bot, se
  descuenta un porcentaje configurable (por defecto 15%) de esa
  ganancia adicional — no de la tarifa total del viaje.
- Ejemplo del planteamiento original: tarifa negociada RD$450, ganancia
  adicional reportada RD$100 → comisión RD$15 (15% de RD$100).
- Cuando el saldo llega a 0, el bot deja de generar sugerencias
  (`usuario_puede_operar()` en `creditos.py`) hasta que el conductor
  recargue.

### B) Plan por bloque de horas

- El conductor paga por activar el bot durante 6, 8 o 12 horas
  (precios de referencia en `app/config.py → PLANES_HORAS`, editables).
- Mientras el plan esté vigente, **no se cobra comisión por viaje** —
  ya pagó por el bloque de tiempo (ver `creditos.cobrar_comision_por_viaje`,
  que revisa primero si hay un plan de horas activo).
- Al vencer, el bot deja de operar hasta que se active un nuevo plan o
  se recargue saldo.

Un mismo usuario puede tener ambos habilitados en el sistema (el modelo
de datos lo permite), pero la lógica de cobro siempre prioriza el plan
de horas sobre la comisión mientras esté vigente — así nunca se le
cobra doble por el mismo viaje.

## 3. Panel de administración

`http://127.0.0.1:8000/admin` (protegido por `X-Admin-Token`, definido
en la variable de entorno `INDRIVE_OPT_ADMIN_TOKEN`) te permite:

- Crear usuarios nuevos.
- Ver el estado, saldo y plan de cada uno.
- Activar / desactivar / suspender cuentas.
- Cargar saldo manualmente tras confirmar un pago.
- Activar planes de horas.

Este panel es intencionalmente simple (una tabla HTML con botones) —
suficiente para operar manualmente el volumen de usuarios esperado en
esta etapa.

## 4. Limitaciones reconocidas del modelo (para el informe)

- **La ganancia adicional es autoreportada.** El sistema no verifica de
  forma independiente cuánto ganó el conductor — ver
  `DECISIONES_TECNICAS.md`, sección 6, para la justificación y
  mitigaciones.
- **No hay pasarela de pago.** Toda carga de saldo es manual, hecha por
  el admin. Es una limitación aceptable para el alcance de un proyecto
  de grado, y se documenta como trabajo futuro (ej. integración con un
  proveedor de pagos local).
- **Un admin, no un equipo.** El flujo asume que una sola persona
  gestiona la activación de cuentas. Escalar esto requeriría roles de
  administrador y, probablemente, automatizar la confirmación de pagos.

## 5. Métricas sugeridas para el informe de tesis

Con los datos que ya registra `SugerenciaViaje` y `TransaccionCredito`,
se pueden construir para el informe:

- Tasa de aceptación de sugerencias (`decision_conductor == acepto` /
  total de sugerencias).
- Ganancia adicional promedio reportada por viaje aceptado.
- Ingreso generado por el sistema de comisiones vs. por planes de horas.
- Retención: cuántos conductores recargan saldo más de una vez.
