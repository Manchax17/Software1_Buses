# Disponibilidad comercial de viajes
Base: `origin/develop` (`6021dc9a7baf528fbd486a58bfa5f6a11086d924`). Rama: `fix/trip-availability`. Fuente: `PLAN_CORRECCIONES_DISPONIBILIDAD.md`.

## Specs
- S1 — «Implementa, prueba y documenta cambios mínimos compatibles con los contratos existentes. No hagas merge, no despliegues en AWS, no modifiques secretos ni infraestructura.» «Presenta evidencia y abre PR hacia develop únicamente si el propietario autoriza la publicación.» «Configurar una BD de pruebas aislada, nunca la BD de infraestructura ni AWS.»
- S2 — «En `list_viajes`, revisar todos los consumidores de `solo_programados` antes de modificar su semántica». Público: `Viaje.estado == EstadoViaje.PROGRAMADO`, `Viaje.fecha_hora_salida > func.now()`, `disponibles_subq > 0`. «No filtrar admin.» «Mantener filtros origen/destino/fecha en America/Bogota y orden de salida.» «no introducir reglas nuevas sin justificar.»
- S3 — «las subconsultas EXISTS de ReservaSilla/Tiquete deben correlacionarse con la silla candidata y el viaje exterior, sin introducir un FROM viaje independiente que mezcle ocupaciones de otros viajes». «Alinear list_viajes, count_disponibles, get_sillas_mapa y ventas.repository.mapa_ocupacion; comprobar que CONFIRMADA sin tiquete no produzca discrepancias injustificadas. Una silla inhabilitada no cuenta como disponible; no descontar dos veces una silla con reserva y tiquete.»
- S4 — «Exponer tarifa de ruta con nombre consistente (propuesta `tarifa_base`), manteniendo compatibilidad y representación Decimal/JSON.» «Calcular total de detalle según sillas seleccionadas y tarifa, formatear COP. No usar precio enviado por cliente como autoridad; crear_compra debe seguir calculando importe en servidor.» «Revisar flujo checkout y evitar precios ficticios o cero silencioso. No cambiar política de pagos sin necesidad.»
- S5 — «TripsPage: backend como fuente de verdad; defensa adicional ante resultados obsoletos, filtrar disponibilidad positiva antes de paginar y aplicar filtros horarios; conservar estados de carga/error/vacío y conteos. No ocultar viajes en AdminTripsPage.» «TripDetailPage: impedir continuar si no está PROGRAMADO, salida no futura o no hay sillas disponibles; validar selección contra mapa actualizado. Mantener acceso al detalle informativo por URL directa si corresponde. Mostrar mensaje de agotado/no comercializable. No confiar en reloj cliente para seguridad.» «Revisar manejo de 409 y refetch de disponibilidad, evitar que una selección obsoleta continúe silenciosamente. Revisar PurchasePage sin reescribir arquitectura. Usar tarifa del backend y formato COP; probar 1 y 5 pasajeros.»
- S6 — «Conservar bloqueos, transacciones, índices y HTTP 409 ante ocupación. La búsqueda es una instantánea, no garantía de compra.» «Auditar que cancelación libere la reserva confirmada y cambie el tiquete de estado de manera atómica, que pago rechazado/vencido no deje ocupación permanente, y que pago tardío no genere sobreventa. Verificar política de reembolso contra enunciado y código, incluyendo límites exactos de 2 y 24 horas. Documentar hallazgos nuevos; separar cambios amplios de pagos en otro PR si exceden alcance. No llamar pasarelas reales.»
- S7 — «Revisar si el manifiesto administrativo sigue mostrando pasajeros ficticios hardcodeados; no presentarlo como evidencia real de ocupación. Si aún no existe endpoint real, documentarlo como bloqueo separado.» «Escenarios académicos: fase posterior y PR separado».
- S8 — «Usar fechas relativas a un reloj controlado, no diciembre fijo para tests. PostgreSQL real aislado para consultas, restricciones y concurrencia; mocks no sustituyen integración.» Matriz del plan:

| Caso | Resultado público | Resultado admin / compra |
|---|---|---|
| Futuro vacío | aparece con capacidad habilitada | admin lo ve |
| Parcialmente vendido | aparece con conteo exacto | mapa coincide |
| Todas las sillas vendidas | no aparece | admin lo ve con 0; compra 409 |
| Todas reservadas vigentes | no aparece | admin lo ve con 0 |
| Reserva vencida sin tiquete | vuelve a aparecer | silla libre, nueva compra posible |
| Reserva confirmada + tiquete vendido | descuento único | mapa ocupado |
| Tiquete cancelado y reserva liberada | recupera disponibilidad | historial se conserva |
| Silla inhabilitada | no cuenta | no se puede comprar |
| Dos viajes del mismo bus | ocupaciones independientes | no hay contaminación entre viajes |
| CANCELADO / EN_CURSO / FINALIZADO | no aparece | admin los ve |
| PROGRAMADO con salida pasada o igual a ahora | no aparece | compra rechazada |
| Dos clientes intentan misma silla | disponibilidad puede cambiar | máximo una reserva/venta válida |
| Filtro por fecha Bogotá, incluyendo medianoche | fecha correcta | orden correcto |
| Precio por 1 y 5 pasajeros | tarifa correcta | total backend coincide |
| Acceso admin sin autorización | no aplica | rechazo 401/403 según contrato |

- S9 — «Ejecutar suite backend (incluyendo integración con PostgreSQL), frontend (tests, typecheck/build). Registrar comandos, exit codes, totales y fallos preexistentes. Si falta infraestructura, declarar pruebas no ejecutadas y no afirmar éxito. Verificar diff y ausencia de secretos.»

- S10 — «Continúa trabajando exclusivamente en la rama `fix/trip-availability`, dentro del worktree actual.» «Conserva todos los cambios funcionales implementados.» «No modifiques `infra/aws-deployment`.» «No utilices credenciales ni bases de datos de producción.» «No ejecutes operaciones destructivas.»
- S11 — «Investiga las tres pruebas de Docker Compose que dependen del archivo `.env`.» «Prepara un entorno local de pruebas utilizando `env.template` y credenciales exclusivamente de desarrollo.» «Evalúa si las pruebas deben ser independientes de configuraciones locales.» «Investiga la discrepancia del nombre de restricción de la migración de Google.» «Contrasta la migración, los modelos SQLAlchemy, las restricciones reales de PostgreSQL y las expectativas de la prueba.» «No deshabilites pruebas ni cambies sus expectativas únicamente para conseguir una suite en verde.»
- S12 — «Revisa el diff completo de los cambios en ventas, reservas y pagos.» «Documenta el orden de adquisición de bloqueos antes y después de la corrección.» «Comprueba su compatibilidad con pagos, expiración de reservas y cancelaciones.» «Verifica que no se introduzcan nuevos deadlocks, sobreventas ni inconsistencias transaccionales.» «Ejecuta repetidamente las pruebas de concurrencia sobre PostgreSQL real.»
- S13 — «Identifica los archivos modificados y nuevos mediante `git status`, `git diff` y `git ls-files --others --exclude-standard`.» «Resuelve el problema de delimitación del candidato que impidió iniciar la revisión nativa.» «Solicita nuevamente la revisión independiente.» «Si no es posible realizarla, documenta el bloqueo y no la declares completada.»
- S14 — «Ejecuta la suite completa del backend.» «Ejecuta las pruebas del frontend.» «Ejecuta el chequeo de tipos y el build.» «Verifica que no existan secretos, archivos `.env`, datos personales ni artefactos innecesarios en el diff.» «Confirma que los escenarios académicos siguen fuera del alcance.»
- S15 — «Actualiza `odd/tasks/trip-availability.md` con las evidencias.» «Separa claramente las correcciones funcionales de las correcciones preexistentes de pruebas. Si estas últimas requieren cambios sustanciales, propón una rama y PR independientes.» «Si todas las validaciones son satisfactorias y se cumplen las políticas del repositorio, prepara los commits correspondientes.» «No hagas push, no abras la pull request y no hagas merge sin autorización.»

## Tasks
- T1 · S2–S4, S8 · Backend: búsqueda, mapa, tarifa Decimal y contratos · verificado · `76a51e3`.
- T2 · S4–S5, S8 · Frontend: búsqueda/detalle/checkout, precios y conflictos · verificado · `86127d5`.
- T3 · S2–S4, S6, S8 · PostgreSQL y auditoría de compra, pagos y cancelación · matriz y carreras aprobadas · `a2ca593`.
- T4 · S1, S7, S9 · Documentar límites, verificar unidades y ejecutar suites · evidencia registrada en este documento y README.
- T5 · S10–S11 · Resolver pruebas preexistentes de Compose y Google sin tocar configuración productiva · verificado · `4e6643b` (separado).
- T6 · S12 · Auditar orden de bloqueos y repetir regresiones en PostgreSQL · verificado, corte `a2ca593` y evidencia en L13–L16.
- T7 · S13–S15 · Validar suite completa, comprobar privacidad, delimitar los cortes y pedir revisión · verificado y registrado en L17–L18.

## Log
- L1 — «@PLAN_CORRECCIONES_DISPONIBILIDAD.md  mira este archivo y por favor haz los cambios pertinentes como lo dice alli si tienes preguntas hazmelas saber».
- L2 — El árbol original tiene modificaciones de infraestructura; se creó y registró el worktree separado `Software1_Buses-fix` en `fix/trip-availability`. No copiar credenciales, no publicar. El plan se limita a la corrección funcional hasta que se acuerde una fase académica posterior.
- L3 — Lectura de `6021dc9`: `list_viajes` tiene solo los consumidores público/admin. El backend ya calcula el total desde `Ruta.tarifa_base`, pero el contrato de viaje no expone esa propiedad y la UI muestra `—` o cero. La tarifa expuesta es la vigente de la ruta, no un precio histórico ni una autorización de cobro. Usar un único instante UTC parametrizable por búsqueda/mapa para guardar una frontera estricta y preservar las pruebas con reloj fijado. UI no es control de seguridad. El manifiesto continúa etiquetado como ficticio; el endpoint real queda fuera de este cambio.
- L4 — T1 observó SQL RED con `FROM reserva_silla, viaje` en el `EXISTS` interno; GREEN compila sin ese `FROM` suelto y pasan 38 pruebas focales. T2 observó 17 fallos RED; GREEN 20 focales, 74 frontend y build. Los cambios están sin commit hasta contrastarlos con PostgreSQL y correr la suite aplicable. Docker local 29.10.1 y `postgres:18-alpine` ya están disponibles; T3 usa solo contenedores aislados.
- L5 — T3: matriz real en PostgreSQL 18, RED sobre `6021dc9`: 10 fallos y 4 aprobadas; GREEN del corte de disponibilidad: 14 aprobadas. Los tests existentes de pagos/cancelación/reembolsos: 14 aprobados. La auditoría halló y reprodujo `40P01` (pago 201, recompra 500 y un solo tiquete); el cambio acotado a `FOR NO KEY UPDATE` en las filas de viaje y silla deja pasar el `KEY SHARE` de emisión de tiquete y mantiene exclusión entre compradores. La regresión de carrera y la de dos compradores: 2 aprobadas; la recompra ahora responde 409. Se preserva la política de pagos (no se cambió qué pasa con un pago iniciado antes del vencimiento). La ruta de lectura sin bloqueo produjo el mismo SQL, stderr y código de salida en prueba diferencial. Hallazgo aparte: el rollback de cancelación fue atómico, pero ante un fallo inyectado al guardar el reintegro el mensaje «El tiquete ya fue cancelado» no corresponde al estado real; no se cambió en este corte.
- L6 — La verificación independiente estructural no halló un defecto nuevo y luego repitió las dos carreras contra PostgreSQL 18 descartable (2 pasaron). El frontend pasó de nuevo (74 pruebas, typecheck y build). Primera suite backend completa: 162 aprobadas, 5 fallos. Restaurado el import de `EstadoSilla` usado por la creación administrativa de buses; se lanzó la suite corregida en contenedores efímeros y sin credenciales de AWS.
- L7 — Contraste sobre un archivo de `6021dc9` en temporal: se reprodujeron los otros cuatro fallos (tres de Compose por depender de un `.env` local inexistente, uno de la migración Google `0004` por una diferencia en el nombre esperado de la restricción). No copiar secretos ni cambiar esos contratos ajenos a esta corrección; el repositorio exige las pruebas en verde antes del commit.
- L8 — Segunda suite backend completa: `python -B -m pytest -q -p no:cacheprovider --tb=short --disable-warnings --basetemp <temporal>/pytest <worktree>/backend/tests` con Docker local y entorno limpio, exit 1: 163 aprobadas, 4 fallos; son exactamente los cuatro reproducidos en `6021dc9`. El recorrido HTTP que fallaba por el import de despacho pasó. No se hicieron commits, push, PR, merge ni despliegue. El worktree de AWS conserva su rama y cambios locales.
- L9 — Riesgo ítem 4 (bloqueos concurrentes de PostgreSQL); verificación independiente de las dos carreras aprobada. La evaluación nativa no pudo evaluar el candidato de trabajo por archivos nuevos sin declaración. No se congeló un candidato ni se inició una revisión; queda pendiente para el corte aislado una vez resuelto el bloqueo de pruebas.
- L10 — Solicitud de segunda etapa (verbatim):

> Continúa trabajando exclusivamente en la rama `fix/trip-availability`, dentro del worktree actual.
>
> El objetivo de esta segunda etapa es cerrar los bloqueos de validación y preparar los cambios para una pull request hacia `develop`.
>
> 1. **Preservación del trabajo**
>    - Conserva todos los cambios funcionales implementados.
>    - No modifiques `infra/aws-deployment`.
>    - No utilices credenciales ni bases de datos de producción.
>    - No ejecutes operaciones destructivas.
>
> 2. **Resolver los cuatro fallos de la suite**
>    - Investiga las tres pruebas de Docker Compose que dependen del archivo `.env`.
>    - Prepara un entorno local de pruebas utilizando `env.template` y credenciales exclusivamente de desarrollo.
>    - Evalúa si las pruebas deben ser independientes de configuraciones locales.
>    - Investiga la discrepancia del nombre de restricción de la migración de Google.
>    - Contrasta la migración, los modelos SQLAlchemy, las restricciones reales de PostgreSQL y las expectativas de la prueba.
>    - No deshabilites pruebas ni cambies sus expectativas únicamente para conseguir una suite en verde.
>
> 3. **Auditoría de concurrencia**
>    - Revisa el diff completo de los cambios en ventas, reservas y pagos.
>    - Documenta el orden de adquisición de bloqueos antes y después de la corrección.
>    - Comprueba su compatibilidad con pagos, expiración de reservas y cancelaciones.
>    - Verifica que no se introduzcan nuevos deadlocks, sobreventas ni inconsistencias transaccionales.
>    - Ejecuta repetidamente las pruebas de concurrencia sobre PostgreSQL real.
>
> 4. **Revisión independiente**
>    - Identifica los archivos modificados y nuevos mediante `git status`, `git diff` y `git ls-files --others --exclude-standard`.
>    - Resuelve el problema de delimitación del candidato que impidió iniciar la revisión nativa.
>    - Solicita nuevamente la revisión independiente.
>    - Si no es posible realizarla, documenta el bloqueo y no la declares completada.
>
> 5. **Validación final**
>    - Ejecuta la suite completa del backend.
>    - Ejecuta las pruebas del frontend.
>    - Ejecuta el chequeo de tipos y el build.
>    - Verifica que no existan secretos, archivos `.env`, datos personales ni artefactos innecesarios en el diff.
>    - Confirma que los escenarios académicos siguen fuera del alcance.
>
> 6. **Entrega**
>    - Actualiza `odd/tasks/trip-availability.md` con las evidencias.
>    - Separa claramente las correcciones funcionales de las correcciones preexistentes de pruebas. Si estas últimas requieren cambios sustanciales, propón una rama y PR independientes.
>    - Si todas las validaciones son satisfactorias y se cumplen las políticas del repositorio, prepara los commits correspondientes.
>    - No hagas push, no abras la pull request y no hagas merge sin autorización.
>
> Entrega un informe final con los archivos modificados, las causas de los fallos, las soluciones aplicadas, los resultados de las pruebas, los riesgos restantes y los hashes de los commits, si fueron creados.

- L11 — Compose: `--env-file` controla interpolación, pero no reemplaza el `env_file: .env` del servicio. Las pruebas copian el YAML versionado a su propio temporal y generan un `.env` sintético tomando las claves comprobadas de `env.template`; no leen el del equipo ni inician servicios. Se mantiene el chequeo de puertos/servicios y se verifica que solo el backend reciba el ID de Google sintético. Los cinco casos focales de Compose y migración pasaron en 11,43 s (exit 0).
- L12 — Google 0004: la convención `ck_%(table_name)s_%(constraint_name)s` agrega el prefijo a un nombre ya prefijado. Modelo y catálogo real coinciden en `ck_usuario_ck_usuario_metodo_autenticacion`. El test exige que exista, esté validada y rechace las tres combinaciones inválidas por esa restricción; conserva unicidad, trigger de inmutabilidad y downgrade protegido y posterior exitoso. No se reescribió una migración aplicada ni cambió el esquema.
- L13 — Auditoría de adquisición de bloqueos (diff completo de `ventas`, `pagos` y `cancelaciones`; no hay delta de código en estos dos últimos):

| Flujo | Antes | Después y compatibilidad |
|---|---|---|
| Crear compra | `Viaje FOR UPDATE` → `SillaBus FOR UPDATE` (orden `id_silla`) → compras pendientes con reservas vencidas `FOR UPDATE` (orden `id_compra`) → actualización de reservas y compras | Mismo orden; solo viaje y sillas pasan a `FOR NO KEY UPDATE`. Sigue excluyendo otras compras y actualizaciones de esas filas, pero admite el `KEY SHARE` de las FK al emitir un tiquete. |
| Pagar | `Compra FOR UPDATE` → `ReservaSilla FOR UPDATE` (orden `id_reserva`) → escritura de pago y emisión; la FK de tiquete pide `KEY SHARE` de viaje y silla. | Sin cambio. Ese `KEY SHARE` ya no espera el bloqueo de la recompra, por lo que se rompe el ciclo con esta mientras espera la compra. |
| Expirar | Compras `PENDIENTE_PAGO` con reservas activas vencidas `FOR UPDATE` (orden `id_compra`) → `UPDATE` de esas reservas y compras; usa el mismo orden compra–reserva que pago. | Sin cambio, tanto desde compra como desde el planificador. No opera sobre una reserva confirmada de una compra ya pagada. |
| Cancelar | `Tiquete FOR UPDATE OF tiquete` → reserva confirmada `FOR UPDATE` → actualización, eventual reintegro y commit. El pago se consulta sin bloqueo exclusivo. | Sin cambio. Se verifica que otra compra recibe 409 mientras la cancelación no confirma, y solo puede comprar esa silla después del commit. |

- L14 — Los índices únicos parciales siguen como segunda barrera. Las pruebas repetidas verifican casos concretos (dos compradores, pago en curso frente a recompra de vencida y cancelación frente a recompra); no prueban ausencia de todos los deadlocks posibles bajo cualquier carga. Los escenarios académicos y el despliegue AWS siguen fuera.
- L15 — `pytest ... tests/test_trip_availability_postgres.py -k 'concurrente or interbloqueo'`: tres pasadas con PostgreSQL 18 efímero (3+3+3 aprobadas, 13 deseleccionadas por pasada, exit 0). El verificador inicial pidió un candidato delimitado. Un índice temporal permitió crear el árbol Git inmutable de backend `4aa2c0b37ae5410c1f4b5f54e8b2e0cd5e7df3e2` sin modificar el índice real; el verificador independiente archivó ese árbol y observó 5+3 aprobadas (dos comandos, ambos exit 0).
- L16 — Suite completa de backend con `env -i … python -B -m pytest -q -p no:cacheprovider --tb=short --disable-warnings --basetemp <temporal>/pytest <worktree>/backend/tests` y Docker local: 168 aprobadas, 929 advertencias, exit 0. `npm test -- --reporter=dot`: 74 aprobadas; `npm run typecheck` y `npm run build -- --outDir <temporal>/dist`: exit 0. `git status`, `git diff --check` y `git ls-files --others --exclude-standard` comprobados. Revisión de los archivos y búsqueda acotada de patrones de credenciales/correos ajenos a fixtures: sin hallazgos; no se usaron archivos de entorno reales ni se incluyeron artefactos.
- L17 — Cortes locales verificados sobre `6021dc9`: `4e6643b` para las pruebas preexistentes; `76a51e3` para disponibilidad/API; `86127d5` para el frontend; `a2ca593` para concurrencia y la matriz PostgreSQL. Los tres primeros fueron evaluados de forma nativa como riesgo medio y sin revisión obligatoria. El contenido final de `backend/` coincide con el árbol verificado independientemente (`git diff --quiet 4aa2c0b3 a2ca593 -- backend`, exit 0). Para una PR futura usá base `develop`, no los cambios acumulados desde `main`. No se publicó nada.
- L18 — Revisión nativa del corte `86127d5..a2ca593` (riesgo ítem 4) aprobada y cerrada, `review-474ca8ae928f5524`, tres lentes. Aviso no bloqueante R3-001: la prueba de rollback fija el mensaje preexistente «El tiquete ya fue cancelado» aunque un fallo al registrar el reintegro no cancela el tiquete. Se deja como seguimiento separado, sin corregir la política ni el mensaje de cancelación en este corte.
