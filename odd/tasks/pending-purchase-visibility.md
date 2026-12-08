# Visibilidad global de compras pendientes

Rama `fix/reservation-lifecycle`, worktree `Software1_Buses-reservation-lifecycle`, base `b9181cd` (11 commits previos que no se reescriben).
Fuente: la solicitud del usuario, citada literalmente en S1–S12.

## Specs

- S1 — «Implementar una experiencia de usuario coherente para consultar, recuperar y abandonar compras pendientes sin obligar al usuario a regresar al proceso original de selección de sillas.» «Esta tarea es principalmente una mejora frontend. No debe convertirse en una reimplementación del ciclo de vida de reservas.»
- S2 — «Revisar la implementación actual de recuperación y abandono.» «Identificar los componentes, hooks, consultas y tipos existentes que puedan reutilizarse.» «No duplicar componentes o lógica que ya estén implementados.»
- S3 — «Incorporar en la cabecera compartida del portal de clientes un indicador de compra pendiente.» «Cuando exista una compra activa:» «Mostrar un indicador de una compra pendiente.» «Permitir abrir un panel desplegable o componente equivalente.» «Mostrar origen, destino, fecha y hora del viaje.» «Mostrar las sillas reservadas.» «Mostrar cantidad de pasajeros.» «Mostrar valor total pendiente.» «Mostrar tiempo restante de la reserva.» «Permitir continuar con el pago.» «Permitir abandonar la compra cuando el backend lo autorice.» «Cuando no exista una compra pendiente, evitar indicadores innecesarios.» «El componente debe funcionar correctamente en escritorio y dispositivos móviles.» «No mostrar información privada de una sesión anterior después de cerrar sesión o cambiar de usuario.»
- S4 — «Incorporar una sección claramente diferenciada para las compras pendientes dentro de la página Mis tiquetes.» «Se propone utilizar dos pestañas o secciones: Compras pendientes. Tiquetes adquiridos.» «Adaptar esta propuesta al diseño existente, evitando duplicar una funcionalidad equivalente si ya está presente.» «Una compra pendiente nunca debe presentarse como un tiquete emitido, pagado o válido para abordar.» «No generar códigos QR, documentos de viaje ni comprobantes de pago para compras pendientes.» «Conservar íntegramente las funcionalidades actuales de los tiquetes adquiridos y sus cancelaciones.»
- S5 — «Cuando un usuario autenticado tenga una compra pendiente vigente e intente iniciar otra operación de compra:» «Informarle antes de solicitar nuevamente los datos de pasajeros o crear otra reserva.» «Mostrar un resumen de la compra existente.» «Permitir continuar con la compra anterior.» «Permitir abandonarla cuando sea financieramente seguro.» «Permitir cerrar la advertencia y seguir consultando viajes.» «No impedir la búsqueda y consulta de viajes.» «No abandonar automáticamente la compra anterior.» «No crear una nueva compra hasta que el backend confirme que la anterior dejó de estar activa.» «Conservar la recuperación existente ante HTTP 409 con código `compra_activa_existente`, porque la comprobación anticipada del frontend no sustituye la protección transaccional del backend.»
- S6 — «Reutilizar el endpoint existente: `GET /api/compras/pendiente`» «Centralizar o compartir su consulta mediante los mecanismos existentes del proyecto.» «Evitar que la cabecera, Mis tiquetes y el proceso de compra mantengan estados independientes y contradictorios.» «Actualizar o invalidar la consulta cuando corresponda: Inicio y cierre de sesión. Creación de una compra. Abandono confirmado. Pago confirmado. Expiración. Recuperación del foco de la aplicación. Conflicto por compra activa existente.» «Considerar sincronización entre pestañas mediante los mecanismos disponibles, sin almacenar datos personales o financieros innecesariamente.» «Utilizar una frecuencia moderada de actualización cuando exista una compra pendiente. Evitar solicitudes al backend cada segundo.» «El temporizador visual puede actualizarse localmente, pero debe derivarse del vencimiento o tiempo restante proporcionado por el backend.» «No reiniciar los diez minutos al navegar, recargar o recuperar una compra.» «Cuando el temporizador llegue a cero, volver a consultar el estado real. No asumir que una modificación visual equivale a liberar las sillas en PostgreSQL.»
- S7 — «Conservar todas las restricciones previamente implementadas.» «Reutilizar: `POST /api/compras/{id}/abandonar`» «No introducir endpoints alternativos para liberar sillas.» «Si existe un intento Wompi que impide abandonar la compra:» «Mostrar una explicación clara.» «No presentar el abandono como exitoso.» «No liberar sillas desde el frontend.» «No crear una nueva compra mientras la anterior continúe activa.» «Permitir consultar o recuperar el proceso de pago según las capacidades existentes.» «No modificar la conciliación financiera, los webhooks, los reembolsos ni las reglas de emisión de tiquetes.» «No confundir abandono de una compra pendiente con cancelación de un tiquete adquirido.»
- S8 — «Contemplar explícitamente: Error de red al consultar la compra pendiente. Error HTTP 500. Sesión expirada. Compra que vence mientras el usuario consulta el panel. Compra pagada o abandonada desde otra pestaña. Conflicto financiero que impide el abandono. Conflicto por creación simultánea de compras.» «Mostrar mensajes comprensibles y permitir reintentar cuando corresponda.» «No interpretar un error de consulta como ausencia confirmada de compras pendientes.»
- S9 — «Trabajar sobre la rama y worktree existentes.» «No crear una rama adicional innecesariamente.» «No modificar migraciones históricas.» «No crear nuevas migraciones salvo que se demuestre una necesidad imprescindible y se consulte previamente.» «No modificar la estrategia de bloqueos de PostgreSQL.» «No modificar la lógica financiera.» «No cambiar el límite de cinco pasajeros por compra.» «No cambiar la duración de las reservas.» «No implementar Redis ni limitación de frecuencia adicional.» «No realizar refactorizaciones ajenas a esta mejora.» «No modificar la infraestructura AWS.» «No utilizar credenciales reales.» «No realizar push, merge ni despliegue.» «Preservar los once commits anteriores y agregar commits nuevos, sin reescribir el historial.»
- S10 — Pruebas obligatorias enumeradas por el usuario (15 puntos): ausencia de compra pendiente, indicador global visible, recuperación desde la cabecera, recuperación desde Mis tiquetes, separación pendientes/tiquetes, abandono exitoso con actualización de vistas, abandono rechazado por intento Wompi, advertencia anticipada, conservación de la expiración al navegar, actualización al vencer, actualización tras pago confirmado, errores de red y sesión expirada, limpieza al cambiar de usuario, conservación del 409, ausencia de regresiones en cancelaciones y pagos. «Ejecutar como mínimo: Suite completa de pruebas frontend. `npm run typecheck`. `npm run build`.» «Si se modifica código backend, ejecutar las pruebas backend correspondientes y la regresión completa antes de cerrar.» «Realizar una revisión proporcional al alcance real del cambio. No repetir innecesariamente las revisiones de componentes backend que permanecen intactos.»
- S11 — «Actualizar `docs/reservation-lifecycle.md` con el nuevo flujo de recuperación global.»
- S12 — «Finalizar con el árbol de trabajo limpio, sin push, merge ni despliegue.» «Si se descubre un defecto crítico en el ciclo de vida existente, documentarlo y comunicarlo antes de ampliar el alcance de esta tarea.»

## Decisiones congeladas del coordinador

### D1. Una sola consulta compartida

`GET /api/compras/pendiente` se consulta con **una** clave de react-query (`PENDING_PURCHASE_KEY`, ya existente en `components/PendingPurchaseNotice.tsx`) desde un único hook reutilizable. Cabecera, Mis tiquetes, detalle de viaje y checkout consumen ese hook; ninguno hace su propia petición.

### D2. Frecuencia

`staleTime` y `refetchInterval` moderados, acotados a "existe compra pendiente": sin compra no hay sondeo periódico; con compra, un refresco de 30 s como máximo (`refetchInterval: 30000`). Nunca 1 s. El temporizador visual sigue siendo local y derivado de `fecha_hora_expiracion`.

El `QueryClient` global de `main.tsx` fija `refetchOnWindowFocus: false`, así que el refresco al recuperar el foco (S6) **no** viene dado: esta consulta debe pedirlo explícitamente (`refetchOnWindowFocus: true`), sin cambiar los valores globales.

### D3. Sin datos sensibles en almacenamiento

No se persiste la compra ni datos personales y **no se añade ninguna clave nueva** a `localStorage` (el test `wompi-checkout.test.tsx:394` exige exactamente `transporte_token` y `transporte_usuario`). La sincronización entre pestañas se limita a escuchar el evento `storage` de las claves de sesión ya existentes: si la sesión cambia en otra pestaña, se descarta la consulta de compra pendiente y la verdad se relee del backend.

### D4. Sesión

Al cerrar sesión o cambiar de usuario se **vacía** la caché de esa consulta (`queryClient.removeQueries({ queryKey: PENDING_PURCHASE_KEY })`) y cualquier estado local derivado; nunca se reutiliza la compra del usuario anterior.

### D5. Errores

Un error de consulta **no** equivale a "no hay compra pendiente": la cabecera no muestra el indicador silenciosamente y los paneles muestran el mensaje con reintento. `401/403` se trata como sesión expirada con salida a `/ingresar`.

### D6. Tiquetes

La sección de pendientes no reutiliza la tarjeta de tiquete ni genera QR, comprobantes ni documentos de viaje. Las pestañas de tiquetes y sus cancelaciones quedan intactas.

## Tasks

- T1 [S1,S2] Inspección de la implementación existente y del contrato real de los endpoints; ruta: parent + gentle-ai-explore; estado: done (dos correcciones a las decisiones: `refetchOnWindowFocus` está desactivado globalmente y `localStorage` no admite claves nuevas).
- T2 [S3,S6,S8] Hook compartido de compra pendiente (una sola consulta, invalidaciones, sesión, errores, sincronización entre pestañas) e indicador global en la cabecera con panel desplegable accesible; ruta: gentle-ai-worker; estado: done.
- T3 [S4] Pestañas «Compras pendientes» / «Tiquetes adquiridos» en Mis tiquetes, reutilizando los componentes de pendiente y sin tocar la tarjeta de tiquete; ruta: gentle-ai-worker; estado: done.
- T4 [S5] Advertencia anticipada al iniciar otra compra, conservando la recuperación del 409; ruta: gentle-ai-worker; estado: done.
- T5 [S10] Pruebas frontend de los 15 puntos obligatorios; ruta: gentle-ai-worker; estado: done.
- T6 [S10,S11,S12] Suites completas, `typecheck`, `build`, revisión proporcional, documentación, commits e informe; ruta: parent; estado: done (frontend 165 pruebas, revisión `review-1e51f3a37557e515` aprobada).

## Log

- L1: Solicitud «Mejora de experiencia de usuario: acceso global a compras pendientes», reproducida en S1–S12. Es una mejora de interfaz sobre el ciclo de vida ya implementado: no se añaden endpoints, migraciones ni cambios en bloqueos, lógica financiera, límite de pasajeros ni duración de reservas. Se preservan los 11 commits anteriores y se añaden commits nuevos.
- L2: Implementación de la mejora. Un solo hook (`lib/usePendingPurchase.ts`) con la clave existente; indicador en la cabecera compartida (escritorio y menú móvil) que reutiliza el aviso, su modal y su mutación de abandono; pestañas accesibles en Mis tiquetes sin reutilizar la tarjeta de tiquete; advertencia anticipada con «Seguir consultando viajes»; errores con reintento y sesión expirada; limpieza de sesión montada en la cabecera; sincronización entre pestañas sólo con las claves de sesión existentes. El `409` se conserva y el pago confirmado invalida la consulta compartida.
- L3: Resultado real: frontend 10 archivos / 165 pruebas (22 nuevas), `typecheck` y `build` correctos. Backend y documentación técnica del ciclo de vida sin cambios de código; 538 pruebas backend siguen siendo la referencia. Un único test existente se ajustó en su *fixture* (`wompi-checkout.test.tsx`): la ruta `/api/compras/pendiente` ahora devuelve `null` como el contrato real, sin cambiar ninguna aserción.
- L4: Revisión proporcional: assessment `medium` con `reviewDue: false`; por pedido del usuario se corrió igual sobre el delta con tres lentes. Aprobada sin corrección. Hallazgos informativos: R2-001 (limpieza de sesión duplicada, benigna), R3-001 (la cabecera puede mostrar una compra cacheada tras un refresco fallido), R3-002 (pretendida no determinación de la suite, no reproducida: 22/22 en tres corridas). No se cambiaron código ni pruebas después de la aprobación para que el árbol entregado coincida con el candidato revisado; los tres quedan documentados como trabajo separado.
- L5: Estado final: 14 commits en la rama (11 previos intactos + 3 nuevos), árbol limpio, sin push, merge ni despliegue.
