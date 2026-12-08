# Wompi Sandbox (fase 1 local)

La integración Wompi está **apagada por defecto** (`WOMPI_ENABLED=false`) y solo acepta el ambiente **Sandbox**. En esta fase el pago real no se ejecuta: se crean intentos persistentes, se valida el evento firmado, se consulta la transacción con la llave privada y se concilia el resultado. La ejecución automática de reembolsos externos queda para una segunda fase.

## Camino rápido local

```bash
cd backend
.venv/bin/python -m pytest -q tests/test_wompi_config.py tests/test_wompi_contract.py \
  tests/test_wompi_intents.py tests/test_wompi_settlement.py tests/test_wompi_api.py
```

Las pruebas usan PostgreSQL 18 descartable y dobles del proveedor. **No** son evidencia de una transacción real en Sandbox.

## Decisiones de arquitectura

| Tema | Decisión |
|---|---|
| Alcance | Solo Sandbox, solo COP. Cualquier ambiente distinto de `sandbox` o cualquier clave `prod_` se rechaza al arrancar. |
| Persistencia | Cuatro tablas nuevas: `wompi_intento`, `wompi_transaccion`, `wompi_incidencia`, `wompi_obligacion_reembolso`. No se modifican tablas ni enums históricos. |
| Referencia | Se genera y confirma **antes** de devolver parámetros al navegador. Una compra solo puede tener un intento cobrable; el índice parcial lo impone en PostgreSQL. |
| Varias transacciones por referencia | Wompi puede reintentar dentro del widget y producir un `DECLINED` y luego un `APPROVED` con la misma referencia y distinto ID. Cada ID se guarda por separado; un rechazo no cierra el intento. |
| Pago vs. cumplimiento | `estado_financiero` describe el dinero y `estado_operativo` la emisión de tiquetes. Un cobro aprobado sin reserva vigente queda `APROBADO` + `REVISION_MANUAL`. |
| Webhook | Público, sin JWT; autenticado por checksum. Es solo un disparador: los valores definitivos vienen de `GET /v1/transactions/{id}` con llave privada. |
| Bloqueos | Ninguna transacción ni bloqueo de filas permanece abierto durante la petición HTTP externa. La conciliación abre su propia transacción. |
| Simulador | Se conserva para compras sin intento Wompi. Una compra con intento Wompi responde `409` en `/api/pagos/simulado`. |
| Reembolsos | Solo se registra la obligación pendiente. No se ejecuta ni se declara devuelto dinero real. |

## Estados

| Financiero | Operativo | Significado |
|---|---|---|
| `PENDIENTE` | `PENDIENTE` | Intento creado; sin resultado definitivo. |
| `PENDIENTE` | — | Transacción `DECLINED`/`ERROR`: no cierra el intento; el widget puede reintentar. |
| `APROBADO` | `EMITIDO` | Cobro aprobado y tiquetes emitidos una sola vez. |
| `APROBADO` | `REVISION_MANUAL` | Cobro confirmado sin tiquetes (reserva vencida, viaje cancelado o silla ocupada). Obligación de devolución pendiente. |
| `CONCILIACION_MANUAL` | `REVISION_MANUAL` | Importe o moneda observados no coinciden con el intento, o referencia no reconocida. |

Una transacción anulada (`VOIDED`) se guarda como `ANULADO`; si llegaba después de una aprobación genera una incidencia y no revierte los tiquetes por sí sola.

## Contratos HTTP

| Método y ruta | Acceso | Resultado |
|---|---|---|
| `POST /api/pagos/wompi/iniciar` | Cliente propietario | `201` con `referencia`, `monto_centavos`, `llave_publica`, `firma_integridad`, `entorno`. `409` si está deshabilitado o ya existe un intento. |
| `GET /api/pagos/wompi/estado/{id_compra}` | Propietario o admin | Estado financiero y operativo, lista de tiquetes emitidos y mensaje para el pasajero. |
| `POST /api/pagos/wompi/webhook` | Sin JWT, firmado | `200` tras persistir; `401` si la firma no valida; `503` si el proveedor no responde; `422` si el cuerpo o el ambiente son inválidos. |
| `GET /api/admin/incidencias-financieras` | Solo admin | Lista de incidencias con compra, referencia, el **ID y monto del cobro concreto** que la motivó, motivo, fecha y estado. |
| `POST /api/admin/wompi/conciliar` | Solo admin | Consulta un ID externo en Wompi y aplica la conciliación. Registra qué administrador la solicitó y cuándo. No permite imponer estado, importe ni reembolsos. |

No existe ningún endpoint para marcar un reembolso externo como confirmado. La conciliación manual acepta únicamente un identificador externo: el estado, el importe y la referencia provienen del proveedor y de la compra registrada.

## Widget en el navegador (frontend)

El frontend carga `https://checkout.wompi.co/widget.js` una sola vez y abre el widget con un callback. Contrato implementado, contrastado con la documentación oficial y con el script publicado por Wompi (revisado el 2026-12-07):

| Elemento | Contrato |
|---|---|
| `new WidgetCheckout(options)` | `currency`, `amountInCents`, `reference`, `publicKey` y `signature: { integrity }` obligatorios; `redirectUrl` opcional. |
| `instance.open(callback)` | El callback es obligatorio y recibe `{ transaction: { id, status } }` cuando la transacción termina dentro del widget. |
| Origen de los datos | Todo llega del backend en `POST /api/pagos/wompi/iniciar`; el navegador no calcula importes ni firmas. |

Parámetros revisados: `currency` y `amountInCents` salen del intento persistido; `reference` se confirmó antes de responder; `publicKey` es la llave pública de Sandbox; `signature.integrity` se calcula en el backend. `redirectUrl` es opcional y solo se incluye en un origen HTTPS público: se omite en localhost, en loopback (`127.0.0.0/8`, `::1`, `*.localhost`) y en cualquier origen sin HTTPS. No se envía `expirationTime`: es opcional y, al usarlo, la firma de integridad debe incluir la fecha de expiración, lo que exige cambiar ambos lados a la vez.

### Causa del error «No se pudo abrir la pasarela de pagos de Wompi»

`open()` se invocaba sin argumentos. El SDK ejecuta `openModal(true, callback)`, cuya primera mutación es `widgetCallbackSet(undefined)`; esa mutación llama a `logUserError("Debes especificar una función de respuesta")`, y `logUserError` **lanza una cadena** (`"Wompi Widget Error:\n…"`), no un `Error`. Como la validación ocurre antes de mostrar el modal, la pasarela nunca llegaba a abrirse. Además, el `catch` del componente solo reconocía `instanceof Error`, así que el diagnóstico real se descartaba y se mostraba el mensaje genérico.

### Corrección aplicada

- `WidgetCheckoutInstance.open` declara el callback obligatorio y el componente le pasa `handleWidgetResult`.
- `handleWidgetResult` es un no-op deliberado: el resultado del widget es informativo. Ninguna ruta del navegador confirma la compra ni emite tiquetes; la autoridad sigue en el backend (webhook firmado y consulta con llave privada).
- `describeWidgetFailure` normaliza `Error` y cadenas, quita el prefijo del SDK, colapsa espacios, limita el texto y redacta el token completo de claves (`pub_`/`prv_`), secretos (`*_integrity_`/`*_events_`) —incluidos guiones y guiones bajos internos— y hashes de 32 o más caracteres hexadecimales.
- Los dobles de prueba reproducen el contrato real: lanzan la misma cadena si `open()` no recibe función y entregan `{ transaction }` al callback.

### Evidencia experimental: 403 de CloudFront con redirect-url local

Con el callback ya corregido, el Widget abría pero quedaba cargando. Pruebas reales con cURL contra `checkout.wompi.co`:

| Petición | Resultado |
|---|---|
| `GET /p/` sin parámetros | 200 |
| Petición completa del Widget con `redirect-url=http://localhost:5173/compra/resultado/7` | **403** (CloudFront) |
| La misma petición quitando solo `redirect-url`, con importe, referencia, llave pública, firma y cabeceras intactos | 200 |

Conclusión: CloudFront rechaza el origen local en `redirect-url`; no es un problema de importe, referencia, llave ni firma.

### Solución: redirectUrl opcional y callback como retorno local

- `WidgetCheckoutOptions.redirectUrl` es opcional y la clave se **omite** por completo (no vacía ni `undefined`) cuando el origen es loopback o no es HTTPS.
- En un despliegue HTTPS público se conserva `redirectUrl` y la redirección la resuelve Wompi.
- Sin `redirectUrl`, el callback navega a `/compra/resultado/<id_compra>`. El callback **ignora el resultado del widget**: no lee `transaction.status`, no aprueba pagos, no emite tiquetes ni modifica estados. La página de resultados consulta al backend, que sigue siendo la autoridad financiera.
- Pruebas de regresión: `widgetRedirectUrl` para `localhost`, `*.localhost`, `127.0.0.1`, `127.8.9.10`, `[::1]`, HTTPS público y origen público sin HTTPS; `widgetResultPath` para la navegación; y una prueba de punta a punta que verifica que el callback no agrega ninguna petición mutante y que no aparecen tiquetes.

### Consulta de estado en local

`GET /api/pagos/wompi/estado/{id_compra}` lee solo la base local (intento, compra y tiquetes): no consulta al proveedor ni espera webhooks. Como Wompi no puede entregar webhooks a localhost, en desarrollo el intento queda en `PENDIENTE` después del pago y la página de resultados no muestra tiquetes. Es el comportamiento correcto: el navegador no confirma nada.

Para cerrar la prueba en local, un administrador toma el **ID externo** que muestra el panel de Wompi y lo reconcilia con `POST /api/admin/wompi/conciliar`. Esa vía ya existe: consulta el proveedor con la llave privada, verifica importe, moneda y referencia, y emite los tiquetes de forma atómica si corresponde. No hace falta cambiar el backend: el flujo local es Widget → callback → página de resultados (`PENDIENTE`) → conciliación administrativa → `EMITIDO`.

### Repetir la prueba local del widget

1. `docker compose up -d postgres` y, en `backend/`, `uvicorn main:app --app-dir src --reload --port 8003`.
2. En la raíz, `WOMPI_ENABLED=true` con las cuatro variables Sandbox ya documentadas; no las copies a Git ni las imprimas.
3. En `frontend/`, creá `frontend/.env.local` con `VITE_WOMPI_ENABLED=true` y ejecutá `npm run dev` (portal en <http://localhost:5173>).
4. Elegí un viaje, seleccioná una silla, completá un pasajero y reservá; después pulsá **Pagar con Wompi (sandbox)**.
5. La prueba pasa si se abre el modal de Wompi con el importe y la referencia del intento. Si algo falla, el panel muestra «No se pudo abrir la pasarela de pagos de Wompi» seguido de un «Detalle del SDK» ya redactado.
6. Completá el pago con una tarjeta de prueba de Sandbox. En local el Widget no redirige: al terminar, el callback te lleva a `/compra/resultado/<id_compra>`, que consulta al backend y, sin webhook, muestra `PENDIENTE` sin tiquetes.
7. Conciliá desde el panel administrativo con el ID externo que muestra Wompi y volvé a consultar: los tiquetes aparecen solo si el servidor los emitió. Repetí con un pago rechazado y con el webhook perdido. Los pasos 5 a 7 no se acreditan con dobles: exigen Sandbox real.

Verificación automática del frontend: `npm test`, `npm run typecheck` y `npm run build` en `frontend/`.

## Variables de entorno

```dotenv
WOMPI_ENABLED=false
WOMPI_ENVIRONMENT=sandbox
WOMPI_PUBLIC_KEY=pub_test_...
WOMPI_PRIVATE_KEY=prv_test_...
WOMPI_INTEGRITY_SECRET=test_integrity_...
WOMPI_EVENTS_SECRET=test_events_...
WOMPI_TIMEOUT_SECONDS=10
FRONTEND_URL=https://portal.example.com
```

Con `WOMPI_ENABLED=false` no se exigen claves. Al habilitarlo se validan los prefijos `pub_test_`, `prv_test_`, `test_integrity_`, `test_events_`, un origen frontal explícito y un timeout entre 1 y 30 segundos. Los secretos nunca se envían al frontend ni se registran.

## Seguridad del webhook

La firma oficial es SHA256 sobre la concatenación, sin separadores, de los valores indicados en `signature.properties`, más `timestamp` y el secreto de eventos. Como esa concatenación no delimita campos, se aceptan únicamente las tres secuencias cuyo límite inicial es inequívoco (ID; estado e ID; ID, estado e importe) y `timestamp` de diez dígitos enteros. Otras variantes se rechazan de forma cerrada: **puede ser necesario ajustar la lista tras validar contra Sandbox real**. El evento autenticado se usa solo para localizar el intento; el importe, la moneda, la referencia y el estado definitivos se leen del proveedor.

## Activación posterior en AWS (no ejecutar en esta fase)

Antes de la ventana, comprobá que `VITE_WOMPI_ENABLED=true` en el build del frontend coincide con `WOMPI_ENABLED=true` en el backend. Un desajuste muestra un botón que recibe `409` o esconde la interfaz.

1. Obtener las claves de Sandbox del panel de Wompi y guardarlas en el gestor de secretos; nunca en Git, imágenes ni argumentos de compilación.
2. Confirmar que el portal se sirve por HTTPS y que `FRONTEND_URL` coincide exactamente con el origen público.
3. Configurar la URL de eventos de Sandbox en el panel de Wompi apuntando a `https://<host>/api/pagos/wompi/webhook`, con límite de cuerpo y sin caché.
4. Aplicar la migración `0005_wompi` con respaldo previo, verificar el head de Alembic y solo después habilitar `WOMPI_ENABLED=true` recreando el backend.
5. Probar en Sandbox una aprobación, un rechazo, un evento repetido y un pago que llegue después del vencimiento. Una prueba con dobles no sustituye esta comprobación.
6. Revisar que los logs no contengan tokens, firmas, cuerpos completos ni datos bancarios.

## Reversión

- `WOMPI_ENABLED=false` y recrear el backend: dejan de crearse intentos; los webhooks ya recibidos quedan conciliados en base.
- Los eventos pendientes de recibir deben conciliarse manualmente desde el panel antes de desactivar el receptor.
- No ejecutar `downgrade` con datos financieros: la propia migración lo bloquea si existen filas. Conservar las tablas.
- No usar `docker compose down -v` ni borrar volúmenes: se perdería la evidencia de cobros.

## Limitaciones y segunda fase

- Sin búsqueda documentada de transacciones por referencia: si se pierden el ID y el webhook, un administrador puede solicitar la conciliación indicando el ID visto en el panel de Wompi; mientras el resultado siga incierto **no** se permite otro cobro.
- La llamada HTTP externa no se puede cancelar una vez iniciada; un timeout deja el resultado como desconocido y no se reintenta a ciegas.
- Los límites de concurrencia y las colas son por proceso.
- No hay devolución automática: falta comprobar métodos admitidos, permisos de la cuenta, idempotencia y conciliación de resultados inciertos.
- El manifiesto de pasajeros del panel administrativo sigue siendo ficticio y no refleja estas ventas.
- La verificación independiente del adaptador no pudo ejecutarse sobre este worktree; queda pendiente junto con la revisión nativa.
