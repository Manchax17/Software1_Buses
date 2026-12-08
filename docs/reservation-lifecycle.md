# Ciclo de vida de reservas temporales y prevención del acaparamiento de sillas

Documento técnico de la corrección implementada en la rama `fix/reservation-lifecycle`
(worktree `Software1_Buses-reservation-lifecycle`, base `origin/develop` en `46249bc`).

Objetos de control del diagrama conciliado que amplían su responsabilidad:

| Objeto de control | Responsabilidad ampliada |
|---|---|
| GestiónVentas | Recuperación y abandono de compras pendientes. |
| ControlEstadoSillas | Liberación segura y prevención del acaparamiento. |
| PlanificadorExpiracionReservas | Expiración automática y recuperación de disponibilidad. |
| GestiónPagos | Validación del estado de la compra antes del pago. |
| IntegraciónWompi | Coordinación entre reservas y estados financieros externos. |
| GestorTiquetes | Garantía de emisión exclusivamente sobre compras válidas. |

La granularidad conceptual se mantiene: no se introdujeron clases artificiales para
hacer coincidir el código con el UML. Cada responsabilidad vive donde ya vivía
(`ventas`, `pagos`, `pagos/wompi_*`, `compartido/scheduler`) y sólo se extendió el
comportamiento de los servicios y repositorios existentes.

## 1. Problema original

En la instalación desplegada, un usuario que llegaba al checkout y volvía atrás (o
recargaba la página) quedaba con las sillas bloqueadas durante diez minutos y sin
ninguna forma de recuperar ni abandonar la compra. Al reintentar la selección, las
sillas aparecían ocupadas por su propia reserva. Además, nada impedía que el mismo
usuario acumulara varias compras pendientes, reteniendo cinco sillas por compra en
viajes distintos.

Consecuencias: pérdida de continuidad del proceso de compra y reducción artificial de
la disponibilidad comercial, con impacto incluso en la búsqueda pública de viajes.

## 2. Causa raíz identificada en el código

| # | Causa | Evidencia |
|---|---|---|
| 1 | `crear_compra` no comprueba si el usuario ya tiene otra compra con reservas vigentes: sólo valida el viaje, las sillas y su ocupación. | `backend/src/ventas/service.py:43-89` |
| 2 | No existe consulta de «compra activa del usuario»; la API sólo expone creación, detalle por id y tiquetes. | `backend/src/ventas/router.py:15-47` |
| 3 | No existe operación de abandono; el único camino de salida es esperar la expiración. | `backend/src/compartido/scheduler.py:34-43` |
| 4 | El frontend no conserva ni recupera el identificador de compra: `PurchasePage` se remonta por parámetros de URL y vuelve a crear la compra. | `frontend/src/pages/PurchasePage.tsx:299-307` |
| 5 | El mapa de sillas no distingue «reservada por mí» de «reservada por otro»: el propio usuario ve sus sillas como ajenas. | `frontend/src/lib/types.ts:28-32`, `frontend/src/components/SeatMap.tsx:3-27` |
| 6 | `EstadoCompra` no tiene un valor que represente el abandono voluntario. | `backend/src/compartido/enums.py:41-45` |

El diagnóstico del enunciado se confirma: la validación de disponibilidad y la
creación de reservas existen, pero falta el ciclo de vida explícito de la compra
pendiente.

## 3. Nueva regla de negocio

Un usuario registrado puede tener **una sola compra con reservas activas**, con
independencia del viaje. Cada compra conserva el límite de cinco pasajeros y cinco
sillas.

Definición operativa de «compra activa» (no basta el estado):

> compra del usuario con `estado = 'PENDIENTE_PAGO'` **y** al menos una reserva
> `ACTIVA` cuya `fecha_hora_expiracion` sea futura.

Consecuencias:

- sin compra activa → puede crear una nueva;
- con compra activa → puede recuperarla o abandonarla si el estado financiero lo permite;
- reservas vencidas → habilitan una compra nueva aunque la compra siga en `PENDIENTE_PAGO`
  porque el planificador aún no haya pasado;
- compras históricas (`PAGADA`, `RECHAZADA`, `EXPIRADA`, `ABANDONADA`) no bloquean;
- una compra vencida con incidencia financiera pendiente conserva su trazabilidad y
  no bloquea compras nuevas legítimas;
- recuperar una compra **no reinicia** los diez minutos.

## 4. Ciclo de vida de una compra

```mermaid
stateDiagram-v2
    [*] --> PENDIENTE_PAGO: POST /api/compras\n(reserva 10 min)
    PENDIENTE_PAGO --> PAGADA: pago aprobado\n(simulado o Wompi)
    PENDIENTE_PAGO --> RECHAZADA: pago simulado rechazado
    PENDIENTE_PAGO --> EXPIRADA: todas las reservas vencen\n(APScheduler o vencimiento perezoso)
    PENDIENTE_PAGO --> ABANDONADA: POST /compras/{id}/abandonar\n(sin actividad financiera viva)
    PAGADA --> [*]
    RECHAZADA --> [*]
    EXPIRADA --> [*]
    ABANDONADA --> [*]
    note right of EXPIRADA
        Una aprobación externa tardía no cambia
        el estado de la compra: genera incidencia
        financiera y obligación de reembolso.
    end note
    note right of ABANDONADA
        Misma regla: la aprobación tardía no emite
        tiquetes y se resuelve como incidencia.
    end note
```

## 5. Estados de una reserva

```mermaid
stateDiagram-v2
    [*] --> ACTIVA: creación de la compra\n(expira en 10 min)
    ACTIVA --> CONFIRMADA: pago aprobado
    ACTIVA --> LIBERADA: pago rechazado\nabandono explícito
    ACTIVA --> EXPIRADA: vencimiento
    CONFIRMADA --> LIBERADA: cancelación de tiquete\n(con reembolso según regla vigente)
    CONFIRMADA --> [*]
    LIBERADA --> [*]
    EXPIRADA --> [*]
```

Invariantes conservadas: `uq_reserva_silla_activa_confirmada` (una sola reserva
`ACTIVA|CONFIRMADA` por viaje y silla, `backend/src/ventas/models.py:86-92`) y
`uq_tiquete_vendido_viaje_silla` (una sola venta `VENDIDO` por viaje y silla,
`backend/src/ventas/models.py:134-141`). El abandono sólo cambia `ACTIVA → LIBERADA`,
por lo que no puede producir una segunda venta de la misma silla.

## 6. Contratos HTTP

### 6.1 `GET /api/compras/pendiente` (autenticado)

`200` con el objeto o `null` si no hay compra activa. Nunca `404`.

```json
{
  "id_compra": 41,
  "id_usuario": 7,
  "fecha_hora": "2026-01-02T12:00:00-05:00",
  "total": "180000.00",
  "estado": "PENDIENTE_PAGO",
  "id_viaje": 320,
  "origen": "Pamplona",
  "destino": "Cúcuta",
  "fecha_hora_salida": "2026-01-05T06:30:00-05:00",
  "fecha_hora_expiracion": "2026-01-02T12:10:00-05:00",
  "pasajeros": [{ "id_pasajero": 88, "nombre": "Ana", "documento": "1098" }],
  "reservas": [
    {
      "id_reserva": 120,
      "id_viaje": 320,
      "id_silla": 14,
      "numero_silla": "4",
      "estado": "ACTIVA",
      "fecha_hora_expiracion": "2026-01-02T12:10:00-05:00"
    }
  ],
  "estado_financiero": null,
  "puede_continuar": true,
  "puede_abandonar": true,
  "motivo_no_abandonable": null
}
```

`estado_financiero` toma `null`, `PENDIENTE`, `APROBADO`, `RECHAZADO` o
`CONCILIACION_MANUAL`. La lectura es de sólo lectura: no extiende la expiración y no
crea reservas.

### 6.2 `POST /api/compras/{id_compra}/abandonar` (autenticado)

`200`:

```json
{
  "id_compra": 41,
  "estado": "ABANDONADA",
  "abandonada": true,
  "sillas_liberadas": [14, 15],
  "fecha_hora_abandono": "2026-01-02T12:04:11-05:00",
  "mensaje": "Compra abandonada. Las sillas volvieron a estar disponibles."
}
```

Errores: `404` si la compra no existe o pertenece a otro usuario, sin revelar existencia.
Es deliberadamente más estricto que `GET /api/compras/{id}`, que responde `403 sin_permiso`
para una compra ajena (comportamiento previo conservado sin cambios); el abandono prefiere
no distinguir «no existe» de «no es tuya». `409` con `code = "abandono_no_seguro"` cuando
hay actividad financiera que impide liberar.

Una compra ya terminal (`ABANDONADA`, `EXPIRADA` o `RECHAZADA`) responde `200` sin
escribir: no queda ninguna silla retenida y se conserva el historial financiero, que es
lo que el Caso B exige cuando se comprueba que no hay otro pago aprobado o pendiente.

Idempotencia: repetir la solicitud devuelve `200` con `abandonada: true` y
`sillas_liberadas: []`, sin nuevas escrituras.

### 6.3 `POST /api/compras` (modificado)

`409` con `code = "compra_activa_existente"` y un `detail` que nombra el identificador
de la compra pendiente. Los conflictos de silla conservan su mensaje y `code = "conflicto"`.
El `201` no cambia de forma.

### 6.4 Compatibilidad

`CompraOut`, `ReservaOut`, `TiqueteOut`, `GET /api/compras/{id}` y
`GET /api/mis-tiquetes` quedan intactos. `CompraPendienteOut` es un esquema aditivo que
reutiliza `CompraOut` y `ReservaOut`.

## 7. Estrategia de concurrencia

### 7.1 Regla de una compra activa

No basta una consulta previa más un `INSERT`. La estrategia elegida combina tres
mecanismos:

1. **Bloqueo consultivo transaccional por usuario**:
   `pg_advisory_xact_lock(7311, :id_usuario)` como primera sentencia de
   `crear_compra`. Serializa las creaciones del mismo usuario, se libera solo en el
   `commit`/`rollback` de la transacción ya existente y no requiere una tabla nueva.
2. **Vencimiento perezoso del propio usuario** antes de decidir, para que una reserva
   vencida nunca cuente como activa aunque el planificador no haya pasado.
3. **Comprobación de la compra activa** bajo esos dos mecanismos.

Se descartó un índice único sobre `(id_usuario)` con `WHERE estado = 'PENDIENTE_PAGO'`:
bloquearía compras nuevas cuando existan registros históricos pendientes cuyas reservas
ya expiraron, justo el escenario que el requisito prohíbe. Se descartó también
`SERIALIZABLE` global: degradaría el resto del sistema sin necesidad. La invariancia la
sostiene el bloqueo consultivo más el vencimiento perezoso, y el estado persistido
permanece coherente porque el planificador y el vencimiento perezoso usan la misma
función de expiración.

### 7.2 Orden de adquisición de bloqueos

Orden único en todas las rutas del ciclo de vida:

1. consultivo de usuario (`crear_compra` únicamente);
2. `viaje` y `silla_bus` en `FOR KEY SHARE` (creación de compra);
3. `compra` en `FOR UPDATE` — por `id_compra` cuando son varias filas;
4. `reserva_silla` en `FOR UPDATE`;
5. `pago` / `wompi_intento` (lectura o `FOR UPDATE`).

`abandonar` bloquea **sólo esta compra** (`FOR UPDATE`) y después sus reservas; el
vencimiento perezoso que aplica está acotado a esa misma compra, así que la operación
nunca toma filas de otras compras. **No** toma el bloqueo consultivo: hacerlo invertiría
el orden e introduciría un interbloqueo con `crear_compra`, que sí lo tiene.

Sólo hay **dos** transacciones que bloqueen varias filas `compra`, y ambas recorren el
conjunto completo en el mismo orden ascendente de `id_compra`: el vencimiento global de
`crear_compra` y el job del planificador. Una lectura (`GET /pendiente`) o un abandono
toman como máximo un subconjunto de ese orden, nunca uno invertido.

> Corrección posterior a la primera implementación: la versión inicial llamaba a
> `expirar_reservas_vencidas` dos veces dentro de `crear_compra`, una acotada al usuario
> y otra al viaje. Son dos conjuntos de filas `compra` adquiridos en órdenes distintos y
> producían un interbloqueo real (verificado: 9/10 en servicio y 10/12 como `500` HTTP)
> cuando dos usuarios tienen compras históricas vencidas en el viaje del otro. Se
> sustituyeron por **una sola** pasada global y ordenada, que además es el mismo orden que
> usa el planificador.

`pagar_simulado` y `iniciar_intento` ya bloquean `compra FOR UPDATE` y luego las
reservas; `conciliar` bloquea la compra y después el intento y la transacción. El
abandono se serializa contra todos ellos en la fila de la compra.

### 7.3 Casos de carrera

| Carrera | Resultado garantizado |
|---|---|
| Dos creaciones simultáneas del mismo usuario | El consultivo serializa: una crea, la otra recibe `compra_activa_existente`. |
| Dos creaciones de usuarios distintos con compras históricas vencidas cruzadas | Un único vencimiento global en orden ascendente: ambas crean (`201`, `201`) y ninguna sufre interbloqueo. |
| Dos usuarios por la misma silla | El índice parcial `uq_reserva_silla_activa_confirmada` y el bloqueo `FOR KEY SHARE` de sillas: uno gana, el otro recibe conflicto de silla (comportamiento previo conservado). |
| Abandono vs. creación | La creación espera el bloqueo de la compra en el vencimiento perezoso y, tras el `commit` del abandono, no encuentra compra activa. |
| Abandono vs. expiración automática | Ambos bloquean la compra: si expira primero, el abandono es una repetición idempotente sin liberar nada. |
| Abandono vs. pago simulado | Ambos bloquean la compra: si el pago gana, la compra queda `PAGADA` y el abandono responde `409`; si el abandono gana, el pago ve `ABANDONADA` y se rechaza. |
| Abandono vs. inicio de Wompi | Si el intento existe y sigue vivo, el abandono responde `409`; si el abandono gana, `iniciar_intento` no encuentra `PENDIENTE_PAGO` y rechaza. |
| Abandono vs. confirmación externa | La confirmación gana → compra `PAGADA`, abandono `409`. El abandono gana → `conciliar` detecta la compra `ABANDONADA` y deriva a incidencia financiera y obligación de reembolso, sin emitir tiquetes. |
| Expiración vs. confirmación externa | Mecanismo previo conservado: `conciliar` revalida reservas `ACTIVA` y no vencidas dentro de la transacción. |

## 8. Tratamiento de los pagos Wompi

La operación de abandono **nunca** abre una petición HTTP externa. Eso elimina por
diseño el riesgo de mantener bloqueos de PostgreSQL durante una llamada a la pasarela.

Evaluación por caso:

| Caso | Comportamiento |
|---|---|
| A. Sin intento de pago externo | Abandono inmediato; reservas `ACTIVA → LIBERADA`. |
| B. Pago simulado rechazado | El rechazo ya liberó las reservas y marcó la compra `RECHAZADA`; el abandono responde `200` idempotente sin efectos. |
| C. Intento Wompi creado | Cerrar el widget no cancela la referencia. Se evalúan **todos** los intentos de la compra, no sólo el más reciente: un intento antiguo todavía cobrable nunca queda oculto por otro posterior. Con cualquiera `abierto` (o en `PENDIENTE`, `APROBADO`, `CONCILIACION_MANUAL`) se **niega** la liberación temprana y las sillas se conservan hasta la expiración, con explicación al usuario. |
| D. Pago externo pendiente o incierto | Igual que C. La verdad viene del estado almacenado que mantienen el webhook y la conciliación, nunca del frontend. |
| E. Pago aprobado | `409`: el usuario debe usar la cancelación de tiquetes. |
| F. Aprobación posterior a la expiración o al abandono | `conciliar` detecta que la compra o las reservas ya no son válidas, registra incidencia financiera y obligación de reembolso, no emite tiquetes y no marca reembolsos ejecutados. Mecanismo existente, sin cambios. |
| G. Concurrencia abandono/confirmación | Serializada por `compra FOR UPDATE` en ambas rutas; el resultado es «compra confirmada con sus tiquetes» o «compra abandonada/expirada con incidencia si llega la aprobación». Los intentos con varias transacciones externas se evalúan por el estado financiero del intento, no por una transacción aislada. |

## 9. Decisiones de seguridad

- **Propiedad de la compra**: `GET /pendiente` sólo devuelve compras del usuario
  autenticado; `abandonar` responde `404` tanto para una compra inexistente como para
  una ajena, sin revelar existencia.
- **Fuente de verdad**: el navegador no almacena el identificador como estado
  definitivo; la compra se resuelve siempre contra el backend.
- **Enumeración**: no se añaden datos personales de otros compradores al mapa de
  sillas; el estado «reservada por mí» se calcula en el cliente comparando las sillas
  de la compra pendiente propia.
- **Sin liberación destructiva**: no se usa `beforeunload`, `unload` ni `sendBeacon`;
  el abandono es una operación autenticada explícita y la expiración automática sigue
  siendo la red de seguridad ante cierres inesperados.
- **Sin efectos financieros**: el abandono no crea `Pago`, `TransaccionPago` ni
  reembolsos; las filas de compra, pasajeros y reservas se conservan para auditoría y
  se añade `compra.fecha_hora_abandono`.

## 10. Limitación de frecuencia en la creación de compras

Se evaluó y **no** se implementó. Razonamiento:

- la regla de una compra activa ya acota el acaparamiento a cinco sillas por usuario y
  a una sola reserva simultánea, que es el vector principal del problema reportado;
- un limitador en memoria de un solo proceso es esquivable, se reinicia con el backend y
  no es coherente con un despliegue de varios procesos detrás de Nginx;
- un limitador por IP penalizaría a usuarios legítimos que comparten red (el requisito
  pide evitar exactamente eso);
- un limitador distribuido correcto exige estado compartido (Redis o tabla de cuotas con
  ventana deslizante y limpieza), lo que amplía el alcance y añade una dependencia de
  infraestructura que la solicitud pide no introducir innecesariamente.

Queda registrado como limitación pendiente con su alternativa concreta en la sección 12.

## 11. Resultados de las pruebas

Todas las cifras siguientes son salidas reales de las ejecuciones. Las pruebas de
integración usan PostgreSQL 18 en contenedores descartables (`postgres:18-alpine`),
nunca la base desplegada.

### 11.1 Invocación y línea base

El comando documentado en el README (`python -m pytest -q`) no puede recolectar
`tests/test_seed_guard.py` en un worktree limpio (`ModuleNotFoundError: No module named
'seed_guard'`) porque `backend/scripts` no está en el path. Es un defecto preexistente del
entorno, reproducible en una copia del commit base. La invocación usada, tanto en la línea
base como en la rama, es:

```bash
cd backend && PYTHONPATH=$PWD/scripts .venv/bin/python -m pytest -q
```

| Medición | Línea base (`46249bc`, copia limpia) | Rama `fix/reservation-lifecycle` |
|---|---|---|
| Suite backend completa | 504 passed | 538 passed (0 fallos) |
| Suite frontend (`npm test`) | 8 archivos / 128 pruebas | 9 archivos / 143 pruebas |
| `npm run typecheck` | sin errores | sin errores |
| `npm run build` | correcto | correcto |

### 11.2 Módulos nuevos

| Comando | Resultado |
|---|---|
| `pytest -q tests/test_reservation_lifecycle.py` | 15 passed |
| `pytest -q tests/test_reservation_concurrency.py` | 19 passed (una de ellas repite la carrera 6 veces) |
| `pytest -q tests/test_wompi_intents.py tests/test_reservation_lifecycle.py` | 27 passed |
| `pytest -q tests/test_seed_escenarios.py` | 2 passed |
| `pytest -q tests/test_ventas.py` | 13 passed |
| `pytest -q tests/test_integration_postgres.py -k migracion` | 1 passed |

Todas las aserciones de esos módulos leen las tablas (`compra`, `pasajero`,
`reserva_silla`, `tiquete`, `pago`, `wompi_intento`, `wompi_incidencia`,
`wompi_obligacion_reembolso`), no sólo el código HTTP.

### 11.3 Recuperación y abandono (A y B)

Evidencia persistida del camino de abandono, leída de las tablas en el escenario aislado:

- compra: `estado = ABANDONADA`, `fecha_hora_abandono` igual al instante devuelto por la API;
- las dos `reserva_silla` de la compra: `LIBERADA`;
- conteos del escenario `(compra, pasajero, reserva_silla, tiquete, pago, transaccion_pago) = (1, 2, 2, 0, 0, 0)`:
  la compra, sus pasajeros y sus reservas sobreviven y no se creó ningún pago, reembolso
  ni tiquete;
- tras el abandono, otro usuario compra una silla liberada (`201`) y el mismo usuario inicia
  una compra nueva (`201`) → `(3, 4, 4, 0, 0, 0)`;
- repetición de `POST /abandonar`: `200`, `abandonada = true`, `sillas_liberadas = []`,
mismos `estado`, `fecha_hora_abandono`, reservas y conteos;
- compra pagada: `409 abandono_no_seguro` y las filas quedan `PAGADA`/`CONFIRMADA` con
  `(1, 1, 1, 1, 1, 1)`;
- compra ajena o inexistente: `404 no_encontrado`, filas intactas;
- `GET /compras/pendiente` repetido devuelve la misma `fecha_hora_expiracion`: recuperar no
  reinicia los diez minutos.

### 11.4 Acaparamiento y concurrencia real (C y D)

Cada carrera usa sesiones independientes y sincronización explícita (`asyncio.Barrier`,
pares de eventos o retención en una función concreta); ningún caso depende de solapamiento
implícito.

| Carrera | Resultado persistido |
|---|---|
| Dos creaciones simultáneas del mismo usuario | Dos PIDs del servidor compiten por `pg_advisory_xact_lock`; persiste **una** compra, la otra recibe `409 compra_activa_existente` citando la compra vigente. |
| Dos usuarios por la misma silla | `201` / `409 conflicto`; una sola reserva vigente por `(viaje, silla)`. |
| Abandono vs. creación (ambos órdenes) | O bien la compra anterior queda `ABANDONADA` y la nueva se crea, o la nueva recibe `409` y la anterior queda `ABANDONADA`; nunca dos compras activas ni silla doble. |
| Abandono vs. expiración automática (ambos órdenes) | `ABANDONADA` o `EXPIRADA`, nunca ambas; ninguna reserva queda `ACTIVA`; el planificador procesa 0 o 2 filas según el orden. |
| Abandono vs. pago simulado (ambos órdenes) | `PAGADA` con su tiquete y abandono `409`, o `ABANDONADA` y pago `409`: nunca `ABANDONADA` con tiquetes. |
| Abandono vs. inicio de Wompi | Con el intento registrado primero: `409 abandono_no_seguro`, intento `PENDIENTE`/`abierto`, reservas `ACTIVA` y silla bloqueada. Con el abandono primero: `200` y ningún intento vivo. |
| Abandono vs. confirmación externa | Cero tiquetes, `wompi_incidencia = 1`, `wompi_obligacion_reembolso = 1` en estado `PENDIENTE` (ningún reembolso marcado como ejecutado), abandono `409`. |
| Expiración vs. confirmación externa | `REVISION_MANUAL`, reintento del mismo cobro → `REPETIDA`; cero tiquetes, una transacción, una incidencia y una obligación. |

Sonda de sensibilidad (fuera de la suite, sin cambios en el repo): neutralizando
`pg_advisory_xact_lock` la prueba «dos compras simultáneas del mismo usuario» falla con
`(201, 201)` en lugar de `(201, 409)`, y con el bloqueo real pasa. La aserción detecta la
ausencia de la protección.

### 11.5 Wompi (E)

| Caso | Resultado |
|---|---|
| Abandono antes del widget | `200`, sillas liberadas y compra nueva permitida. |
| Intento abierto | `409 abandono_no_seguro`; reservas `ACTIVA`; otro comprador recibe conflicto de silla; `GET /pendiente` informa `estado_financiero = PENDIENTE`, `puede_abandonar = false` con motivo. |
| Intento en `CONCILIACION_MANUAL` | Mismo rechazo; `estado_financiero = CONCILIACION_MANUAL`. |
| Pago simulado `PENDIENTE` | `409` «Hay un pago en curso»; el registro de pago se conserva (`pago = 1`). |
| Pago simulado aprobado | Abandono `409` con el mensaje de cancelación de tiquetes; una sola venta. |
| Aprobación tardía tras vencer las reservas | Cero tiquetes, incidencia y obligación de reembolso `PENDIENTE`. |
| Webhook duplicado con compra ya abandonada/expirada | Dos entregas aceptadas y `REPETIDA`: una transacción, una incidencia, una obligación, cero tiquetes. |
| Webhook duplicado con compra pagada | Un solo tiquete, sin incidencias ni obligaciones; el abandono posterior es `409`. |
| Conciliación administrativa | `REPETIDA` en el segundo intento, sin duplicar incidencias ni obligaciones. |

Ninguna prueba usó credenciales ni la pasarela real: las respuestas del proveedor son
controladas (`Transaction` construida en la prueba).

### 11.6 Migraciones

- `upgrade head` deja el enum `estado_compra` con `ABANDONADA` y la columna
  `compra.fecha_hora_abandono`.
- `downgrade` se niega mientras exista una compra `ABANDONADA`
  (`RaiseError: 0006: existen compras ABANDONADA`), sin tocar datos.
- Tras limpiar esa fila en la base descartable, `downgrade` reconstruye el enum sin
  `ABANDONADA` y elimina la columna; `upgrade` posterior restaura ambos.

### 11.7 Defectos encontrados y corregidos durante la verificación

1. `backend/tests/test_wompi_intents.py` fijaba la cabeza de migraciones en `0005_wompi` y
   fallaba con la migración nueva. Se cambió por la cabeza real
   (`ScriptDirectory.get_current_head()`), de modo que no vuelva a romperse con la próxima
   migración.
2. `backend/tests/test_seed_escenarios_http.py` competía por una silla con dos usuarios que
   ya tenían una compra activa (la reserva del escenario F y una compra creada en el propio
   guion). Bajo la regla nueva esa secuencia ya no es válida. El guion ahora libera ambas
   compras con `POST /compras/{id}/abandonar` y además exige que el perdedor de la carrera
   reciba `conflicto` de silla y no `compra_activa_existente`. El escenario queda más
   exigente que antes, no más laxo.

Un tercer defecto y dos observaciones aparecieron en la verificación independiente posterior y se
tratan en 11.10: el interbloqueo de `crear_compra`, las escrituras descartadas del abandono
idempotente y la recuperación silenciosa del `409` en el frontend.

### 11.8 Pruebas no ejecutadas

- No se ejecutó la suite contra Wompi Sandbox real ni contra AWS; no se desplegó nada.
- No se ejecutaron pruebas manuales en navegador: el frontend se verificó con vitest, jsdom
  y respuestas simuladas de la API.
- No se construyeron las imágenes Docker en esta rama.

### 11.9 Revisión nativa (RDD)

El switch de RDD estaba activo. El assessment inicial devolvió `medium` / `reviewDue: false`;
se escaló a `high` en el ítem 3 porque `crear_compra`, `expirar_reservas_vencidas` y
`EstadoCompra` son código compartido por flujos que la solicitud no nombra (job de
expiración, escenarios de semilla, rutas de pago existentes) y porque `POST /compras` gana
un código de error nuevo.

Resultado: linaje `review-e53beb23e509f2fb`, tres lentes (`review-risk`,
`review-resilience`, `review-reliability`), refuter y validador dirigido.

- **Refuter** corroboró tres hallazgos CRÍTICOS: R1-001 y R4-001 (evaluar sólo el intento
  Wompi más reciente puede ocultar una referencia anterior todavía cobrable) y R3-001 (el
  abandono de una compra `RECHAZADA` devolvía `409`, contra el Caso B).
- **Corrección aplicada** (commit `fix(purchases): evaluate every Wompi attempt and keep
  terminal states abandonable`): se evalúan todos los intentos y las compras ya terminales
  responden `200` sin escribir. El refuter de R1/R4 describía un escenario que el esquema
  actual hace inalcanzable (el índice parcial es único por compra porque `estado_financiero`
  sólo admite los tres valores "vivos"), pero la consulta se corrigió igual para que la
  protección no dependa de esa restricción.
- **Validador dirigido**: aprobado. La autoridad quedó consumida por la confirmación exacta.

### 11.10 Verificación independiente y correcciones posteriores

Una verificación independiente sobre el candidato aprobado encontró un **defecto real**
que la revisión nativa no había visto, además de tres hallazgos informativos. Todos se
corrigieron después de agotar la autoridad anterior, así que la aprobación de la sección
11.9 **no cubre** este último candidato (ver 11.11).

**DEFECTO — interbloqueo en `crear_compra`** (reproducido 9/10 en servicio y 10/12 como
`500` HTTP). La función tomaba dos conjuntos de filas `compra` en órdenes distintos: el
vencimiento acotado al usuario y el acotado al viaje destino. Dos usuarios con compras
`PENDIENTE_PAGO` ya vencidas en el viaje del otro se bloqueaban mutuamente
(`DeadlockDetectedError` sobre `SELECT compra … FOR UPDATE`).

Corrección: `crear_compra` ejecuta **una sola** pasada global y ordenada
(`expirar_reservas_vencidas(session, None, corte)`), el mismo orden ascendente de
`id_compra` que usa el planificador; el abandono ya no ejecuta ninguna pasada global y
vence únicamente su propia compra después de bloquearla. Sólo dos transacciones bloquean
varias filas `compra` y ambas lo hacen en el mismo orden.

**R3-002 / R4-002 — escrituras perdidas en el abandono idempotente.** Las ramas de salida
temprana no confirmaban la transacción, así que la sesión de la petición descartaba el
vencimiento perezoso y retenía los bloqueos hasta el cierre. Corrección sin `commit()`
suelto: todas las salidas correctas construyen su respuesta y llegan a **un único
`commit`** al final; el camino de error conserva `rollback`.

**R4-003 — fallo de recuperación silencioso en el frontend.** Ahora la recuperación es
explícita y cada desenlace tiene salida visible: compra recuperada → aviso S9; fallo de red
o 5xx → mensaje con «Reintentar»; `401/403` → mensaje de sesión expirada con enlace a
`/ingresar`; compra ya vencida → mensaje con vuelta al mapa de sillas. Ningún desenlace
crea una compra, abandona una reserva ni reinicia el temporizador.

Pruebas de regresión añadidas con PostgreSQL real y lectura desde sesiones independientes:
la carrera de compras vencidas cruzadas (6 repeticiones, sin `deadlock detected`, `201`/`201`),
la repetición de abandono que no escribe ni toca filas ajenas, y el vencimiento del abandono
que sí queda persistido. En el frontend, cuatro caminos de recuperación (éxito, red, 5xx,
401) más el caso de compra ya vencida, comprobando que nunca se crea ni se abandona nada.

**Revisión dirigida del delta corregido.** El refuter de esa revisión encontró una regresión
introducida por la propia corrección del interbloqueo: al reutilizar el corte del vencimiento
para decidir la compra activa, una reserva que vence **mientras** la petición espera los
bloqueos seguía contando como activa y `POST /compras` respondía `409 compra_activa_existente`
a una compra legítima. Se corrigió volviendo a decidir la compra activa con la hora real
(`datetime.now(UTC)`), que es lo que hacía la línea base, y conservando el corte sólo para el
vencimiento y la ocupación de sillas. Regresión: el vencimiento perezoso se retrasa para
simular la espera de bloqueos; sin la corrección la prueba devuelve `409` y con ella `201`.

## 11.11 Estado de la revisión del candidato definitivo

La aprobación de 11.9 quedó consumida y **no cubre** los cambios posteriores. Sobre ellos se
abrió un linaje nuevo y acotado (`review-152b7073985cbb08`, rango `801390a..e3955e0`, tres
lentes `risk`/`resilience`/`reliability`, 7 archivos, 660 líneas).

- Los tres revisores corrieron y el refuter corroboró dos hallazgos CRÍTICOS con la misma
  causa: la compra activa se decidía con el corte del vencimiento en vez de con la hora real.
- Se aplicó **una** corrección acotada (70 líneas de diff declaradas): volver a decidir con
  `datetime.now(UTC)`, con prueba de regresión que sin la corrección devuelve `409` y con ella `201`.
- El validador dirigido **aprobó** y la autoridad quedó consumida por la confirmación exacta.

Hallazgo informativo posterior, no bloqueante y aceptado como coste explícito del diseño:

- R4-002: `crear_compra` ejecuta ahora una pasada global de vencimiento, así que con un
  atraso grande de compras vencidas las creaciones de usuarios no relacionados pueden
  serializarse en ese conjunto. Es el precio de eliminar el ciclo de bloqueos (7.2) y está
  acotado por el planificador, que mantiene el atraso cerca de cero cada 60 s.

## 12. Limitaciones y escenarios no verificados

1. **Limitación de frecuencia**: evaluada y no implementada (sección 10). La alternativa
   concreta es un contador por usuario en Redis con ventana deslizante, o una tabla de
   cuotas con limpieza periódica, aplicado sólo a `POST /compras`.
2. **Serialización temporal de creaciones por la pasada global de vencimiento**
   (aceptada explícitamente como limitación de escalabilidad del alcance actual; no se
   optimiza en esta corrección). Condiciones en las que puede manifestarse:
   - `crear_compra` ejecuta una sola pasada de vencimiento que bloquea **todas** las
     compras `PENDIENTE_PAGO` con reservas vencidas, en orden ascendente de `id_compra`,
     y lo hace en cada creación de compra;
   - el atraso de esas filas crece si el planificador está desactivado
     (`SCHEDULER_ENABLED=false`, como en la suite de pruebas), si se retrasa o si hay un
     pico de compras que vencen a la vez (por ejemplo, muchas reservas creadas en el mismo
     minuto de una promoción);
   - con atraso distinto de cero, dos creaciones de usuarios y viajes **no relacionados**
     pueden esperar por las mismas filas vencidas: la latencia de `POST /compras` crece con
     el tamaño de ese atraso, no con la disponibilidad de sillas;
   - con el planificador activo cada 60 s el atraso normal es cero, así que la creación
     habitual no paga contención adicional;
   - no afecta a lecturas, pagos, conciliación ni abandono de una compra concreta (el
     abandono bloquea sólo su propia fila);
   - no se midió bajo carga: no hay prueba de rendimiento ni de latencia en este alcance.

   Si alguna vez importara, las salidas serían acotar la pasada (paginación por keyset o
   `LIMIT`) o mover el vencimiento a un worker dedicado y dejar la creación como lectura;
   ambas quedan **fuera** del alcance de esta corrección.
2. **Carreras con reintentos del planificador**: el planificador mantiene
   `max_instances=1` y `coalesce=True`; no se probó un despliegue con varios procesos donde
   cada uno ejecute su propio planificador. La regla no depende de ello, porque el
   vencimiento perezoso se ejecuta dentro de las operaciones críticas.
3. **Aprobación tardía sobre una compra `ABANDONADA`**: no es alcanzable por la API con la
   regla F1.5 vigente, porque `iniciar_intento` exige `PENDIENTE_PAGO` y el abandono se
   niega ante cualquier intento Wompi vivo. El Caso F se probó por su forma alcanzable
   (reservas ya vencidas cuando llega la aprobación) y produce el mismo resultado exigido:
   cero tiquetes, incidencia y obligación de reembolso pendientes.
4. **Bloqueo durante el pago simulado**: `pagar_simulado` mantiene el bloqueo de la compra
   mientras su pasarela simulada tarda hasta 30 s (comportamiento previo, no modificado).
   Un abandono concurrente puede esperar ese tiempo antes de resolver.
5. **Compra sin reservas `ACTIVA`**: F1.7 sólo niega cuando todas las reservas `ACTIVA`
   vencieron; sin reservas `ACTIVA` el abandono se permite y no hay silla que perder. Se
   documenta aquí porque el requisito no nombra ese caso.
6. **Frontend sin backend real**: el contrato se consumió contra los esquemas Pydantic y la
   suite de vitest; no hubo prueba de extremo a extremo navegador + API en esta rama.
7. **Cierre del navegador**: por diseño no se usa `beforeunload`/`sendBeacon`; la única red
   de seguridad es la expiración de diez minutos.
8. **Sin push, sin merge, sin despliegue**: la rama queda local, según las restricciones.


## 13. Recuperación global de la compra pendiente (mejora de interfaz)

La compra pendiente dejó de estar accesible sólo desde el mapa de sillas: ahora se
consulta, se recupera y se abandona desde cualquier punto del portal de clientes. Es una
mejora **exclusivamente de interfaz**: no añade endpoints, migraciones, bloqueos ni lógica
financiera, y reutiliza el contrato ya descrito en la sección 6.

### 13.1 Una sola consulta

`GET /api/compras/pendiente` se consulta desde un único hook
(`frontend/src/lib/usePendingPurchase.ts`) con la clave `PENDING_PURCHASE_KEY`. La cabecera,
Mis tiquetes, el detalle del viaje y el checkout consumen ese hook: ninguno emite su propia
petición, de modo que no pueden mostrar estados contradictorios.

- Sin sesión no se consulta (`enabled` sólo con token guardado).
- Sin compra activa **no hay sondeo**: el intervalo de 30 s se activa únicamente cuando el
  backend confirma una compra viva, y la frescura se mantiene en 15 s como el resto del
  cliente.
- El refresco al recuperar el foco se pide explícitamente para esta consulta, porque el
  `QueryClient` global lo desactiva.
- El temporizador sigue siendo local y derivado de `fecha_hora_expiracion`; al llegar a cero
  se consulta el estado real. Navegar, recargar o recuperar la compra no reinicia los diez
  minutos.

### 13.2 Puntos de acceso

| Superficie | Qué hace |
|---|---|
| Cabecera compartida | Indicador compacto (reloj) sólo con compra activa; abre un panel con ruta, salida, sillas, pasajeros, total y tiempo restante, con «Continuar con el pago» y «Abandonar compra». Existe también dentro del menú móvil. Sin compra no se renderiza nada. |
| Mis tiquetes | Dos pestañas accesibles, «Compras pendientes» y «Tiquetes adquiridos». La pestaña de pendientes reutiliza el mismo aviso y **nunca** usa la tarjeta de tiquete: sin insignia de estado de tiquete, sin QR, sin comprobante ni documento de viaje. La pestaña de tiquetes conserva íntegras las tarjetas, la cotización y la cancelación. |
| Detalle del viaje y checkout | Si hay compra viva, se muestra el resumen **antes** de pedir datos de pasajeros o de crear otra reserva, con continuar, abandonar y «Seguir consultando viajes». Cerrar no crea ni abandona nada. |

### 13.3 Sesión, sincronización y errores

- Al cerrar sesión o cambiar de usuario se descarta la consulta cacheada
  (`removeQueries`), de modo que nunca se muestra la compra del usuario anterior. La
  limpieza se monta en la cabecera compartida porque el indicador se desmonta justo al
  terminar la sesión.
- La sincronización entre pestañas escucha el evento `storage` de las claves de sesión ya
  existentes; **no** se añade ninguna clave nueva ni se persisten datos de la compra.
- Un error de consulta nunca se interpreta como «no hay compra pendiente»: se muestra el
  motivo con reintento, y `401/403` se trata como sesión expirada con salida a `/ingresar`.
- Si la compra deja de estar activa mientras se consulta (vencida, pagada o abandonada en
  otra pestaña) se informa explícitamente.

### 13.4 Garantías financieras conservadas

La mejora no toca ninguna garantía previa:

- el abandono sigue siendo `POST /api/compras/{id}/abandonar`, sin endpoints alternativos y
  sin liberar sillas desde el navegador;
- el botón de abandono sigue habilitado sólo cuando el backend lo autoriza, y con un intento
  Wompi vivo se muestra el motivo y **no** se presenta el abandono como exitoso;
- el `409 compra_activa_existente` se conserva como respaldo transaccional: la comprobación
  anticipada del frontend es sólo experiencia de usuario;
- no se modifican conciliación, webhooks, reembolsos ni emisión de tiquetes.

### 13.5 Pruebas de la mejora

Suite `frontend/src/test/pending-purchase-visibility.test.tsx` (22 pruebas) más las suites
previas: frontend **10 archivos / 165 pruebas**, `typecheck` y `build` correctos. Backend sin
cambios: 538 pruebas siguen siendo la referencia del ciclo de vida. No se ejecutaron pruebas
de navegador real ni de viewport móvil: la verificación de la variante móvil es sobre el DOM
de jsdom.

### 13.6 Revisión nativa de la mejora y hallazgos informativos

El assessment del delta devolvió `medium` (`reviewDue: false`); por pedido explícito del
usuario se corrió una revisión proporcional al alcance (linaje `review-1e51f3a37557e515`,
rango `b9181cd..fce7d88`, lentes `risk`/`readability`/`reliability`, 3 ejecuciones de
revisor). Resultado: **aprobada sin corrección**; la autoridad quedó consumida. Los
componentes backend no se re-revisaron porque permanecen intactos.

Tres hallazgos informativos, con la verificación independiente de cada uno:

- **R2-001 (confirmado, benigno).** La limpieza por cambio de sesión está implementada dos
  veces: `usePendingPurchase` llama a `usePendingPurchaseSessionSync()` y además repite el
  seguimiento de la firma con su propio `ref`. `removeQueries` es idempotente, así que no
  hay efecto observable, pero son dos fuentes de verdad para lo mismo y contradice la
  decisión D1 de no duplicar. Queda como trabajo separado.
- **R3-001 (parcialmente válido).** `compra` se expone desde la caché aunque la consulta
  esté en error, así que un refresco fallido posterior a una lectura correcta puede dejar
  el indicador de la cabecera mostrando una compra que ya no se pudo verificar. No viola
  D5 (un error nunca se lee como “no hay compra”), y Mis tiquetes y el checkout sí muestran
  el mensaje con reintento, pero la cabecera podría quedar desactualizada hasta el
  siguiente refresco.
- **R3-002 (no reproducido).** La suite sí habilita temporizadores falsos donde el reloj
  importa (`vi.useFakeTimers()` antes de `vi.setSystemTime`, con `vi.useRealTimers()` al
  terminar) y tres ejecuciones consecutivas dieron 22/22 pruebas en verde. La llamada a
  `setSystemTime` del `beforeEach` es redundante, no defectuosa.
