# Ciclo de vida de reservas y prevención del acaparamiento de sillas

Worktree `Software1_Buses-reservation-lifecycle`, rama `fix/reservation-lifecycle`, base `origin/develop` en `46249bc`.
Fuente: la solicitud del usuario, citada literalmente en S1–S14.

## Specs

- S1 — «Trabajar en una rama independiente denominada `fix/reservation-lifecycle`, partiendo de la versión actualizada de `develop`.» «Preferiblemente utilizar un Git worktree independiente.» «No modificar directamente `main`, `develop` ni `infra/aws-deployment`.»
- S2 — «No realizar despliegues en AWS.» «No ejecutar pruebas destructivas contra la base de datos desplegada.» «No eliminar volúmenes ni datos existentes.» «No modificar migraciones históricas.» «No realizar refactorizaciones ajenas al problema.» «No modificar las reglas de reembolso existentes.» «No eliminar el simulador de pagos.» «No romper la integración con Wompi.» «No introducir credenciales en el repositorio.» «No realizar push ni merge sin autorización.» «Mantener compatibilidad con los contratos existentes cuando sea posible.»
- S3 — «Establecer como política que un usuario registrado solamente pueda tener una compra con reservas activas simultáneamente, independientemente del viaje seleccionado.» «Cada compra podrá continuar teniendo hasta cinco pasajeros y cinco sillas, según las reglas actuales.» «La restricción debe aplicarse en el backend y no depender exclusivamente de la interfaz.»
- S4 — «Si el usuario no tiene una compra activa, puede crear una nueva.» «Si ya tiene una compra activa, debe poder recuperarla.» «Si desea realizar otra compra, deberá completar o abandonar la anterior, siempre que su estado financiero permita hacerlo.» «Si las reservas anteriores expiraron, podrá iniciar una nueva compra.» «Una compra histórica, pagada, abandonada o expirada no debe impedir nuevas compras.» «Una compra con reservas expiradas y una incidencia financiera pendiente debe conservar su trazabilidad, pero no bloquear indefinidamente nuevas compras legítimas.» «La comprobación debe considerar tanto el estado de la compra como la vigencia real de sus reservas.» «No reiniciar automáticamente los 10 minutos al recuperar una compra existente.»
- S5 — «Implementar un mecanismo autenticado que permita consultar la compra activa del usuario.» «`GET /api/compras/pendiente`» «La respuesta debería permitir identificar: Identificador de la compra. Identificador del viaje. Origen y destino. Fecha y hora de salida. Pasajeros registrados. Sillas reservadas. Importe total. Estado de la compra. Fecha de expiración. Estado financiero, cuando corresponda. Posibilidad de continuar o abandonar la compra.» «La consulta debe obtener el estado real desde el backend.» «El identificador almacenado en el navegador puede utilizarse como ayuda de navegación, pero nunca como fuente de verdad.» «Un usuario no debe poder recuperar ni consultar compras pendientes pertenecientes a otro usuario.»
- S6 — «Implementar una operación autenticada para abandonar una compra que todavía no ha sido completada.» «`POST /api/compras/{id_compra}/abandonar`» «Verificar la propiedad de la compra.» «Obtener los bloqueos transaccionales necesarios.» «Comprobar el estado actualizado de la compra.» «Comprobar el estado de sus reservas.» «Comprobar si existe actividad financiera asociada.» «Liberar las reservas cuando resulte seguro.» «Actualizar el estado de la compra.» «Conservar el historial necesario para auditoría.» «Confirmar todos los cambios dentro de una transacción coherente.» «No eliminar físicamente la compra ni sus reservas.» «La operación debe ser idempotente: repetir una solicitud de abandono no debe generar inconsistencias ni efectos secundarios duplicados.» «Si las enumeraciones existentes no permiten representar adecuadamente una compra abandonada, evaluar la incorporación de un nuevo estado mediante una migración nueva y compatible.» «No confundir el abandono de una compra pendiente con la cancelación de un tiquete previamente emitido.» «El abandono de una compra sin pago no debe generar un reembolso.»
- S7 — «Caso A: compra sin intento de pago externo» «Permitir el abandono inmediato y liberar las sillas.» «Caso B: pago simulado rechazado» «Permitir el abandono cuando se compruebe que no existe otro pago aprobado o pendiente asociado.» «Caso C: intento de pago Wompi creado» «No asumir que cerrar el widget significa que el pago fue cancelado.» «Si no puede garantizarse que la referencia dejó de ser cobrable, conservar la reserva hasta su expiración y mostrar al usuario una explicación adecuada.» «Caso D: pago externo pendiente o incierto» «No liberar anticipadamente la reserva basándose exclusivamente en el estado del frontend.» «Utilizar los mecanismos de consulta y conciliación existentes.» «No mantener bloqueos de PostgreSQL mientras se realiza una petición HTTP externa.» «Después de consultar la pasarela, volver a validar el estado dentro de una transacción.» «Caso E: pago aprobado» «No permitir el abandono de la compra.» «Caso F: aprobación posterior a la expiración» «Conservar el mecanismo existente de incidencias financieras y obligaciones de reembolso.» «No emitir tiquetes si las reservas ya no son válidas.» «No generar una segunda venta de una silla.» «No marcar como ejecutado un reembolso que realmente no se haya realizado.» «Caso G: concurrencia entre abandono y confirmación de pago» «Garantizar que ambas operaciones utilicen un protocolo de bloqueo compatible.» «Revisar también los intentos de pago con múltiples transacciones externas asociadas a una misma referencia.»
- S8 — «La regla de una compra activa por usuario debe resistir solicitudes simultáneas.» «No es suficiente realizar una consulta previa y posteriormente insertar la compra sin protección transaccional.» «Evaluar la estrategia más adecuada según la arquitectura existente» «La estrategia seleccionada debe documentarse y justificarse.» «Tener en cuenta que una restricción basada únicamente en `PENDIENTE_PAGO` podría impedir nuevas compras cuando existan registros históricos pendientes cuyas reservas ya expiraron.» «Revisar el orden de adquisición de bloqueos para evitar interbloqueos» «Conservar los índices existentes que impiden la reserva o venta incompatible de una misma silla.»
- S9 — «Cuando el usuario regrese accidentalmente a la selección de sillas, recargue la página o vuelva a ingresar al proceso de compra, consultar si existe una compra activa.» «Tienes una compra pendiente» «Se han reservado temporalmente algunas sillas para tu viaje. Puedes continuar con el pago o abandonar la compra para seleccionar otras sillas.» «Mostrar: Ruta. Fecha y hora. Sillas reservadas. Número de pasajeros. Total. Tiempo restante.» «Acciones: Continuar con el pago. Abandonar compra.» «La acción de abandono solamente debe habilitarse cuando el backend indique que es segura.»
- S10 — «Diferenciar visualmente: Silla disponible. Silla seleccionada localmente. Silla reservada por el propio usuario. Silla reservada por otro usuario. Silla vendida. Silla inhabilitada.» «Mantener la coherencia con la paleta visual existente.» «No exponer información personal de otros compradores.»
- S11 — «Mostrar una confirmación antes de abandonar la compra.» «¿Deseas abandonar esta compra?» «Si continúas, perderás las sillas reservadas y estas volverán a estar disponibles para otros pasajeros.» «Después de una respuesta exitosa del backend: Limpiar el estado local de la compra. Actualizar el mapa de sillas. Actualizar la disponibilidad del viaje. Permitir iniciar una nueva compra.»
- S12 — «El botón de retroceso del navegador no debe crear automáticamente una nueva compra.» «Tampoco debe cancelar automáticamente una reserva existente.» «El usuario debe poder continuar desde el estado previamente registrado.» «No utilizar `beforeunload`, `unload` o `sendBeacon` como mecanismo principal de liberación de reservas.» «Mantener la expiración automática como mecanismo de recuperación ante cierres inesperados o pérdidas de conexión.» «Mostrar el tiempo restante utilizando la fecha de expiración proporcionada por el backend.» «Al llegar a cero: Consultar nuevamente el estado real. Impedir iniciar pagos sobre reservas vencidas. Informar al usuario de la expiración. Actualizar la disponibilidad. Permitir comenzar una nueva compra cuando corresponda.» «No reiniciar el temporizador al recargar o recuperar la página.»
- S13 — «Evaluar mecanismos proporcionados de limitación de frecuencia para la creación de compras.» «En caso de implementarlos:» «Aplicarlos principalmente por usuario autenticado.» «Evitar penalizar injustificadamente a usuarios legítimos.» «No introducir bloqueos permanentes.» «Documentar los límites seleccionados.» «Evitar depender exclusivamente de la dirección IP.» «Considerar su comportamiento ante reinicios del backend.» «No ampliar innecesariamente el alcance hacia sistemas antifraude complejos.»
- S14 — «Conservar el mecanismo actual basado en APScheduler.» «Mantener la distinción entre: Duración de una reserva: 10 minutos. Intervalo de revisión automática: 60 segundos, si continúa siendo el valor configurado.» «Una reserva vencida no debe considerarse válida únicamente porque el planificador todavía no haya actualizado su estado persistente.» «Las operaciones críticas deben validar la fecha de expiración real.» «Verificar que la expiración automática permita iniciar una nueva compra y que no elimine la trazabilidad financiera asociada.»
- S15 — «Ejecutar las pruebas utilizando una base PostgreSQL aislada y descartable.» «Verificar directamente los registros persistidos y no solamente los códigos HTTP.» «Utilizar sesiones independientes y sincronización explícita de las solicitudes.» «Utilizar pruebas automatizadas con respuestas controladas del proveedor.» «No declarar una prueba como satisfactoria si no fue ejecutada.» «No ocultar errores preexistentes ni pruebas fallidas.»
- S16 — «Crear un documento técnico, por ejemplo: `docs/reservation-lifecycle.md`» con «Descripción del problema original. Causas identificadas en el código. Nueva regla de negocio. Diagrama del ciclo de vida de una compra. Diagrama de estados de las reservas. Contratos HTTP incorporados o modificados. Estrategia de concurrencia. Tratamiento de pagos Wompi. Decisiones de seguridad. Resultados de las pruebas. Limitaciones pendientes.» y la tabla de objetos de control (GestiónVentas, ControlEstadoSillas, PlanificadorExpiracionReservas, GestiónPagos, IntegraciónWompi, GestorTiquetes).

## Contratos congelados (decisión del coordinador, no literal de la solicitud)

### C1. `GET /api/compras/pendiente` — autenticado (`CurrentUser`)

`200` con cuerpo `CompraPendienteOut` o `null` (JSON `null`) cuando no hay compra activa. Nunca `404`.

`CompraPendienteOut` = campos actuales de `CompraOut` (`id_compra`, `id_usuario`, `fecha_hora`, `total`, `estado`, `id_viaje`, `pasajeros`, `reservas`) más:

| Campo | Tipo | Regla |
|---|---|---|
| `origen` | `str` | municipio de origen del viaje |
| `destino` | `str` | municipio de destino del viaje |
| `fecha_hora_salida` | `datetime` | salida del viaje |
| `fecha_hora_expiracion` | `datetime` | mínimo `fecha_hora_expiracion` de las reservas ACTIVA de la compra; si no hay ACTIVA, el mínimo de todas |
| `estado_financiero` | `"PENDIENTE" \| "APROBADO" \| "RECHAZADO" \| "CONCILIACION_MANUAL" \| null` | `null` sin actividad; `APROBADO` si hay pago APROBADO o intento APROBADO; `CONCILIACION_MANUAL` si hay intento en ese estado; `PENDIENTE` si hay pago PENDIENTE o intento PENDIENTE; `RECHAZADO` si el único pago existente está RECHAZADO |
| `puede_continuar` | `bool` | `True` sólo con `estado == "PENDIENTE_PAGO"`, viaje `PROGRAMADO`, salida futura y al menos una reserva ACTIVA no vencida |
| `puede_abandonar` | `bool` | resultado de la evaluación F1 |
| `motivo_no_abandonable` | `str \| null` | explicación en español cuando `puede_abandonar` es `False`; `null` cuando es `True` |

La lectura **no** muta la compra ni sus reservas: no extiende `fecha_hora_expiracion` (S4, S12).

Compra activa = la compra del usuario con `estado == "PENDIENTE_PAGO"` y al menos una reserva `ACTIVA` con `fecha_hora_expiracion > now()`. Si existe más de una (datos históricos), devolver la de mayor `id_compra`.

### C2. `POST /api/compras/{id_compra}/abandonar` — autenticado (`CurrentUser`)

`200` con `AbandonoOut`:

| Campo | Tipo |
|---|---|
| `id_compra` | `int` |
| `estado` | `EstadoCompra` (tras la operación) |
| `abandonada` | `bool` — `True` si la compra está (o quedó) `ABANDONADA` |
| `sillas_liberadas` | `list[int]` — ids de silla liberados **por esta llamada**; vacío en una repetición idempotente |
| `fecha_hora_abandono` | `datetime \| null` |
| `mensaje` | `str` |

Errores: `404` si la compra no existe o es de otro usuario (mismo criterio que `obtener_compra`, sin filtrar existencia); `409` con `code = "abandono_no_seguro"` cuando existe actividad financiera que impide liberar.

Idempotencia: la segunda llamada devuelve `200`, `abandonada = true`, `sillas_liberadas = []`, sin escrituras.

### C3. `POST /api/compras` — conflicto de compra activa

`409` con `code = "compra_activa_existente"` y `detail` en español que nombra el identificador de la compra pendiente. El resto de los conflictos de silla conservan `code = "conflicto"` y sus mensajes actuales.

### C4. Estados

`EstadoCompra` gana `ABANDONADA` (enum PostgreSQL `estado_compra`, migración nueva `0006`). `EstadoReserva` no cambia: el abandono deja las reservas en `LIBERADA`. Borrador de migración: `ALTER TYPE estado_compra ADD VALUE IF NOT EXISTS 'ABANDONADA'` y columna `compra.fecha_hora_abandono TIMESTAMPTZ NULL`; `downgrade()` elimina la columna y exige que no existan compras `ABANDONADA` antes de reconstruir el tipo.

## Reglas de negocio congeladas

### F1. Evaluación de abandono (una sola función, usada por C1 y C2)

En este orden; la primera regla que aplica decide:

1. `estado == ABANDONADA` → no permitido, «La compra ya había sido abandonada».
2. `estado in (EXPIRADA, RECHAZADA)` → no se marca `ABANDONADA`, pero la operación responde `200` con `abandonada = false` y sin liberar nada (Caso B): la compra ya es terminal y sus sillas ya están disponibles. C1 nunca devuelve compras terminales (exige estado `PENDIENTE_PAGO` con reserva vigente), así que la interfaz jamás ofrece abandonarlas; este `200` cubre llamadas directas o carreras en las que la compra vence mientras el usuario decide.
3. `estado == PAGADA` o alguna reserva `CONFIRMADA` o algún tiquete `VENDIDO` → no permitido, «La compra ya fue pagada. Usa la cancelación de tiquetes.» (Caso E).
4. Existe `Pago` con `estado == APROBADO` → no permitido (Caso E).
5. Existe `WompiIntento` de la compra con `abierto == True` o `estado_financiero in (PENDIENTE, APROBADO, CONCILIACION_MANUAL)` → no permitido, explicación de que la referencia externa todavía puede cobrarse y que las sillas se conservan hasta la expiración (Casos C, D, G). Se evalúan **todos** los intentos de la compra, nunca sólo el más reciente: un intento antiguo todavía cobrable no puede quedar oculto por otro posterior.
6. Existe `Pago` con `estado == PENDIENTE` → no permitido, «Hay un pago en curso».
7. Todas las reservas `ACTIVA` ya vencieron → no permitido; la operación se resuelve por vencimiento (F2).
8. Cualquier otro caso → permitido (Caso A).

No se consulta la pasarela dentro de la operación: el estado almacenado lo mantienen el webhook y la conciliación existentes, y la negativa es siempre segura (S7: «si no puede garantizarse… conservar la reserva hasta su expiración»). Queda prohibido abrir una petición HTTP externa con bloqueos de PostgreSQL tomados.

### F2. Vencimiento perezoso

`repository.expirar_reservas_vencidas(session, viaje_id, now, *, usuario_id=None)` gana dos
filtros opcionales; con `None` conserva exactamente el comportamiento global del planificador.

- **`crear_compra`** ejecuta **una sola** pasada global (`viaje_id=None`, `usuario_id=None`):
  bloquea todas las compras con reservas vencidas en orden ascendente de `id_compra`, que es
  el mismo orden del planificador. Usar dos conjuntos acotados (usuario y viaje) producía un
  interbloqueo real entre dos usuarios con compras vencidas cruzadas; con un conjunto único y
  ordenado no hay ciclo.
- **`abandonar_compra`** no ejecuta ninguna pasada global: bloquea sólo su compra y aplica
  la misma regla acotada a esa compra (reservas `ACTIVA` vencidas → `EXPIRADA`; compra
  `PENDIENTE_PAGO` sin reservas vigentes → `EXPIRADA`).
- **`obtener_compra_pendiente`** usa el filtro por usuario: un subconjunto del mismo orden.

Una reserva vencida nunca se considera válida aunque el planificador no haya pasado (S14).

### F3. Mutación del abandono

`compra.estado = ABANDONADA`, `compra.fecha_hora_abandono = now()`, reservas `ACTIVA → LIBERADA`. Filas conservadas (S6). Sin reembolsos, sin transacciones, sin tiquetes.

### F4. Regla de una compra activa (C3) + concurrencia

1. `pg_advisory_xact_lock(7311, :id_usuario)` como **primera** sentencia de `crear_compra` (constante `BLOQUEO_COMPRA_USUARIO = 7311`), liberada automáticamente por el commit/rollback de la transacción existente.
2. Vencimiento perezoso en una sola pasada global y ordenada (F2).
3. Comprobación de compra activa según C1; si existe → `compra_activa_existente`.
4. Sin índice único sobre `estado`: bloquearía compras nuevas por registros históricos `PENDIENTE_PAGO` cuyas reservas ya expiraron (S8). La invariancia la sostiene el bloqueo consultivo más el vencimiento perezoso. No se añade restricción de unicidad por usuario.
5. `abandonar` **no** toma el bloqueo consultivo: su punto de serialización es `compra … FOR UPDATE` y tomar el consultivo invertiría el orden e introduciría interbloqueo con `crear_compra` (que sí lo tiene y puede esperar por esa misma fila en el vencimiento perezoso).

Orden de bloqueos documentado (mismo en todas las rutas): consultivo de usuario → `viaje`/`silla_bus` `FOR KEY SHARE` → `compra FOR UPDATE` (por `id_compra` ascendente cuando son varias) → `reserva_silla FOR UPDATE` → `pago`/`wompi_intento` (lectura o `FOR UPDATE`). `abandonar`: `compra FOR UPDATE` → `reserva_silla FOR UPDATE` → lectura de pago/intentos, con vencimiento perezoso acotado a esa compra y un único `commit` al final del camino correcto. Sólo dos transacciones bloquean varias filas `compra` —el vencimiento global de `crear_compra` y el job del planificador— y ambas lo hacen en orden ascendente de `id_compra`; el resto toma subconjuntos de ese mismo orden.

## Tasks

- T1 [S1,S2,S16] Diagnóstico, worktree y documento de la feature; ruta: parent; estado: done; commit: 15e9042 (base 46249bc).
- T2 [S3,S4,S6,S8,S14] Backend: estado `ABANDONADA` + migración `0006`, regla de una compra activa con bloqueo consultivo y vencimiento perezoso, `GET /api/compras/pendiente`, `POST /api/compras/{id}/abandonar`, evaluación F1; ruta: gentle-ai-worker; estado: done (12 pruebas de ciclo de vida); commit: 15e9042 + corrección a8496db.
- T3 [S9,S10,S11,S12] Frontend: panel de recuperación, abandono con confirmación, estado «reservada por mí» en el mapa, temporizador desde el backend y refresco al llegar a cero; ruta: gentle-ai-worker + corrección del parent (aviso al entrar directo); estado: done (138 pruebas); commit: ef4ec6c.
- T4 [S15] Pruebas backend de recuperación, abandono, límite global y concurrencia real en PostgreSQL con verificación de filas persistidas; ruta: gentle-ai-worker; estado: done (18 casos, 8 carreras, sonda de sensibilidad); commit: 2855f70.
- T5 [S7,S15] Pruebas Wompi con respuestas controladas: abandono antes del widget, intento abierto, pago pendiente, rechazado, aprobado, confirmación tardía, webhook duplicado, conciliación e incidencia; ruta: gentle-ai-worker; estado: done; commit: 2855f70.
- T6 [S15] Pruebas frontend del panel, la confirmación de abandono, el estado propio del mapa y el temporizador; ruta: gentle-ai-worker; estado: done (10 pruebas nuevas); commit: ef4ec6c.
- T7 [S15] Regresión: suite backend, suite frontend, `tsc --noEmit`, build de producción, validación de migraciones; ruta: parent; estado: done (backend 534, frontend 138, migraciones probadas).
- T8 [S13,S16] `docs/reservation-lifecycle.md` con diagramas, contratos, estrategia de concurrencia, evaluación de limitación de frecuencia y resultados reales; ruta: parent; estado: done; commit: 71fd7e2.
- T10 [S6,S8,S14] Corregir el interbloqueo de `crear_compra` (un solo vencimiento global ordenado) y el defecto transaccional del abandono (vencimiento acotado a la compra y un único punto de confirmación); ruta: gentle-ai-worker; estado: done.
- T11 [S9,S11,S12] Corregir R4-003: recuperación explícita del 409 `compra_activa_existente` con error visible, reintento y manejo de sesión expirada; ruta: gentle-ai-worker; estado: done.
- T12 [S15,S16] Suites completas, nueva revisión nativa del candidato corregido y documentación de resultados; ruta: parent; estado: done (backend 538, frontend 143, linaje `review-152b7073985cbb08` aprobado; limitación de serialización documentada como aceptada).
- T9 [S1] Commits por unidad de trabajo en `fix/reservation-lifecycle`, sin push ni merge; ruta: parent; estado: done. Forma de entrega: 6 commits sobre `origin/develop`; el historial de `develop` ya acumula 70+ commits propios respecto de `main`, así que el PR debe apuntar a `develop`, nunca a `main`, y conviene revisarlo por unidades (backend, UI, pruebas, docs).


## Log

- L1: Solicitud completa del usuario «Corrección del ciclo de vida de reservas y prevención del acaparamiento de sillas», reproducida en S1–S16. Objetivo: recuperar, continuar o abandonar la compra pendiente, impedir el acaparamiento, preservar integridad transaccional y financiera.
- L2: Worktree `Software1_Buses-reservation-lifecycle` creado desde `origin/develop` (46249bc) con rama `fix/reservation-lifecycle`; el repo principal queda en `infra/aws-deployment` intacto.
- L3: Diagnóstico. Causa raíz confirmada: `crear_compra` (`ventas/service.py:43`) no comprueba compras previas del usuario, no existe consulta de compra pendiente ni operación de abandono (`ventas/router.py` sólo expone `POST /compras`, `GET /compras/{id}`, `GET /mis-tiquetes`), y el frontend no persiste ni recupera la compra (`PurchasePage.tsx:299-307` se remonta por parámetros de URL; no hay almacenamiento del identificador). El mapa de sillas sólo distingue `LIBRE/RESERVADA/OCUPADA/INHABILITADA` (`types.ts:28-32`).
- L4: Restricciones verificadas del esquema actual: `uq_reserva_silla_activa_confirmada` parcial sobre `(id_viaje,id_silla)` para `ACTIVA|CONFIRMADA` y `uq_tiquete_vendido_viaje_silla` parcial; no hay bloqueos consultivos ni índices por usuario sobre `estado`. `expirar_reservas_vencidas` ya marca `EXPIRADA` las compras `PENDIENTE_PAGO` sin reservas vigentes, de modo que el histórico no bloquea si la comprobación mira la vigencia real.
- L5: `pagar_simulado` (`pagos/service.py:158`) y `iniciar_intento` (`pagos/wompi_intents.py:18`) ya exigen `PENDIENTE_PAGO` y bloquean `compra FOR UPDATE`; `conciliar` (`pagos/wompi_settlement.py:147`) revalida dentro de la transacción y deriva a incidencia y obligación de reembolso cuando la compra o las reservas ya no son válidas. Por eso el estado nuevo `ABANDONADA` se rechaza automáticamente en las tres rutas sin tocarlas, y el Caso F queda cubierto por el mecanismo existente.
- L6: Decisión de coordinador: no invocar la pasarela durante el abandono (F1.5). Negar la liberación temprana cuando exista un intento Wompi vivo es siempre seguro, evita bloqueos de PostgreSQL durante HTTP externo y delega la resolución en el webhook y la conciliación existentes.
- L7: Decisión de coordinador: no implementar limitación de frecuencia (S13). La regla de una compra activa ya acota el acaparamiento a cinco sillas por usuario y el límite por IP o en memoria sería esquivable, reiniciable y contrario a S13; se documenta la evaluación y la alternativa (Redis o tabla de cuotas) como limitación pendiente.
- L8: Revisión nativa RDD (linaje `review-e53beb23e509f2fb`, escalada a `high` por código compartido y contrato nuevo). El refuter corroboró R1-001/R4-001 (evaluar todos los intentos Wompi, no sólo el último) y R3-001 (Caso B: el abandono de una compra `RECHAZADA` debe permitirse). Corrección aplicada en `a8496db`; el validador dirigido aprobó y la autoridad quedó consumida. Hallazgos informativos R3-002, R4-002 y R4-003 quedan como trabajo separado.
- L9: Resultados reales: suite backend `534 passed` (línea base `504`), frontend `9 archivos / 138 pruebas` (línea base `8 / 128`), `typecheck` y `build` correctos, migración 0006 probada en PostgreSQL descartable, incluida la negativa del downgrade con compras abandonadas. La aprobación nativa cubre el candidato hasta `a8496db`; los commits posteriores son sólo documentación.
- L10: Defectos preexistentes del entorno encontrados y no ocultados: `python -m pytest -q` no recolecta `tests/test_seed_guard.py` sin `PYTHONPATH` absoluto, y `backend/scripts` no es un paquete importable, lo que rompe dos pruebas de `tests/test_seed_prod.py` en un worktree limpio. Se documentó la invocación correcta para la comparación con la línea base.
- L11: Verificación independiente sobre el candidato aprobado (`801390a`). Confirmados: lectura que no extiende la expiración (hash de filas idéntico), seguridad del abandono (cero filas financieras), integridad Wompi (aprobación tardía → 0 tiquetes, incidencia + obligación pendiente), migración 0006 (upgrade, downgrade que se niega, datos intactos), contrato C1/C2 y uso del contrato en el frontend. **Defecto real encontrado**: interbloqueo en `crear_compra` (9/10 en servicio, 10/12 como `500` HTTP) por tomar dos conjuntos de filas `compra` en órdenes opuestos. También señaló R3-002/R4-002 (escrituras del vencimiento perezoso descartadas en la salida idempotente) y R4-003 (recuperación del 409 silenciada en el frontend), y dos imprecisiones de la documentación: el `404` del abandono es más estricto que el `403` preexistente de `GET /compras/{id}`, y la coletilla de F1.2 sobre la UI era inalcanzable porque C1 nunca devuelve compras terminales.
- L12: Correcciones aplicadas tras la verificación. (a) `crear_compra` ejecuta una sola pasada global y ordenada del vencimiento (`id_compra` ascendente, el mismo orden del planificador) en lugar de dos conjuntos acotados; (b) `abandonar_compra` ya no ejecuta pasada global: bloquea su compra, aplica el vencimiento acotado a ella y todas las salidas correctas pasan por un único `commit`; (c) el frontend muestra el resultado de la recuperación del 409 con reintento y manejo de sesión expirada. Pruebas nuevas: carrera de compras vencidas cruzadas (6 repeticiones), repetición de abandono sin escrituras ni filas ajenas, vencimiento persistido del abandono, y cuatro caminos de recuperación en el frontend.
- L13: Segunda revisión nativa, acotada al delta corregido (`801390a..e3955e0`, linaje `review-152b7073985cbb08`, lentes risk/resilience/reliability, 7 archivos, 660 líneas). El refuter corroboró R3-001/R4-001: al unificar el corte, la compra activa se decidía con un corte anterior a las esperas de bloqueo y una reserva vencida en ese intervalo bloqueaba con `409` una compra legítima. Corrección acotada (70 líneas declaradas) en `7ce8d45`: la compra activa vuelve a decidirse con `datetime.now(UTC)`; el corte queda sólo para el vencimiento y la ocupación. Prueba de regresión determinista: sin la corrección `409`, con ella `201`. Validador dirigido aprobado y autoridad consumida. Hallazgo informativo R4-002: la pasada global de vencimiento puede serializar creaciones de usuarios no relacionados cuando el atraso es grande; se acepta como coste explícito y queda documentado.
- L14: Estado final de Git: rama `fix/reservation-lifecycle` con 9 commits sobre `origin/develop`, árbol limpio, sin push, sin merge y sin despliegue. La aprobación vigente cubre el código de `7ce8d45`; los commits posteriores son sólo documentación (`docs/`, `odd/`).
