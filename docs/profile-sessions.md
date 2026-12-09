# Perfil de usuario, sesiones persistentes y seguridad de la cuenta

Documento técnico de la integración implementada en la rama `feat/profile-session-integration`
(worktree `Software1_Buses-profile-integration`).

| Referencia | SHA |
|---|---|
| Base (`origin/develop`) | `0a99247` |
| Persistencia de sesiones y bloqueo (etapa 1) | `b62364b` |
| Documento de continuidad | `a1a9e6e` |
| Sesión persistente en el token, perfil y contraseña | `c45e2db` |
| Página de perfil en el frontend | `23b6efe` |
| Rama original de Juan Sebastián Ayala Fernández | `888a631` (`feat/auth-seguridad`) |

## 1. Qué se integró y por qué

La rama de Juan Sebastián aportaba cuatro cosas que `develop` no tenía: perfil de usuario,
sesiones persistentes, bloqueo persistente de la cuenta y un JWT con identificador de sesión.
Su rama estaba 85 commits por detrás de `develop`, así que fusionarla habría borrado trabajo
posterior. La integración recupera el diseño y lo reescribe sobre la arquitectura actual.

| Funcionalidad | Rama original | `develop` anterior | Implementación integrada | Evidencia |
|---|---|---|---|---|
| Tabla de sesiones | `0004_sesiones_y_bloqueo` sobre `0003` | no existía | `0007_sesiones_y_bloqueo` sobre `0006` | `alembic heads` → un solo head; prueba de migración |
| Claim `sid` en el JWT | sí | JWT sin estado | sí, obligatorio | `test_profile_sessions.py::test_login_abre_sesion_persistente_y_el_token_lleva_sid` |
| Validación del `sid` por petición | no | no aplica | en `compartido/auth.py` | `test_token_sin_sid_se_rechaza`, `test_sid_inexistente_o_de_otro_usuario_se_rechaza` |
| Revocación efectiva | cerrar fila | no existía | `POST /usuarios/salir`, `cerrar-otras`, cambio de contraseña, recuperación | `test_salir_revoca_el_token_actual`, `…conserva_la_actual_y_revoca_las_demas` |
| Bloqueo de cuenta | mapa en memoria del proceso | mapa en memoria | columnas `intentos_fallidos`/`bloqueado_hasta` con `FOR UPDATE` | `test_bloqueo_persistente_sobrevive_al_proceso`, `test_dos_fallos_concurrentes_no_pierden_incrementos` |
| Perfil editable | `PATCH` sólo `nombre` | no existía | `PATCH /usuarios/yo`, sólo `nombre` | `test_perfil_actualiza_solo_el_nombre`, `test_perfil_rechaza_campos_no_editables` |
| Cambio de contraseña | sí | no existía | `POST /usuarios/cambiar-contrasena` | `test_cambiar_contrasena_*` |
| Página de perfil | `ProfilePage.tsx` | no existía | `frontend/src/pages/ProfilePage.tsx` | `frontend/src/test/profile.test.tsx` |
| Acceso desde el encabezado | avatar enlazado | no existía | avatar y nombre enlazados a `/perfil` | `profile.test.tsx`, `PublicLayout.tsx` |
| Google (verificación) | `tokeninfo` por URL | JWKS + nonce + `google_sub` | **se conserva la de `develop`**; sólo se añade la apertura de sesión | `test_google_auth.py` (todas) |
| SMTP de recuperación | `usuarios/mailer.py` propio | `compartido/correo.py` + `recovery_mail.py` | **se conserva la de `develop`**; no se añadió un segundo SMTP | `test_password_recovery.py`, `test_smtp_*.py` |
| Manifiesto, despacho, `AdminTripsPage` | ~800 líneas nuevas | no existía | **fuera de alcance** (ver §8) | — |
| Correo electrónico editable | no | no | **no**, sólo lectura, documentado | `test_perfil_rechaza_campos_no_editables[correo]` |

## 2. Cambios en la base de datos

Una sola migración aditiva, `backend/alembic/versions/0007_sesiones_y_bloqueo.py`,
`down_revision = 0006_reservation_lifecycle`:

- `usuario.intentos_fallidos INTEGER NOT NULL DEFAULT 0`
- `usuario.bloqueado_hasta TIMESTAMPTZ NULL`
- tabla `sesion` (`id_sesion` `String(36)` PK, `id_usuario` FK `ON DELETE CASCADE`,
  `fecha_expiracion`, `activa` por defecto `TRUE`, `creada_en` por defecto `now()`),
  con índices `idx_sesion_usuario` e `idx_sesion_expiracion`.

`downgrade` rechaza revertir si la tabla no existe y elimina sólo lo que esta revisión creó.
No toca tablas financieras, reservas, compras, tiquetes ni `google_sub`.

Segunda migración, `backend/alembic/versions/0008_intentos_cambio_contrasena.py`
(`down_revision = 0007_sesiones_y_bloqueo`), también aditiva:

- `usuario.intentos_contrasena_fallidos INTEGER NOT NULL DEFAULT 0`
- `usuario.bloqueado_contrasena_hasta TIMESTAMPTZ NULL`

Son el contador y el bloqueo de la verificación de la contraseña actual en el perfil. Están
separados de los del ingreso a propósito (ver §4.4) y no crean tablas nuevas.

El nombre de tabla es **singular** (`sesion`), la convención del repositorio; la rama original
usaba `sesiones`.

## 3. Endpoints

Todos bajo `settings.api_prefix` (`/api`). Los protegidos exigen un JWT con `sid` válido.

| Método y ruta | Qué hace | Errores propios |
|---|---|---|
| `PATCH /usuarios/yo` | Actualiza `nombre` (recorta espacios, 2–120). El resto de campos se rechaza. | 422 si envía `correo`, `rol`, `estado` o un nombre inválido |
| `POST /usuarios/cambiar-contrasena` | Verifica la actual, rechaza reutilizarla, revoca las demás sesiones y los tokens de recuperación | 400 contraseña actual incorrecta o nueva igual; 409 cuenta de Google; 423 demasiados intentos |
| `POST /usuarios/salir` | Cierra la sesión del token actual | 401 si la sesión ya no existe |
| `GET /usuarios/sesiones` | Lista las sesiones vigentes propias: `creada_en`, `fecha_expiracion`, `actual` | — |
| `POST /usuarios/sesiones/cerrar-otras` | Cierra todas menos la actual y devuelve `{cerradas}` | — |

`GET /usuarios/sesiones` **no expone** el `id_sesion`: ese valor viaja en el JWT del propio
usuario y no hace falta para ninguna acción de la interfaz (cerrar la actual y cerrar las demás
no necesitan identificadores).

## 4. Decisiones de seguridad

1. **El `sid` se valida en cada petición.** Revocar la fila `sesion` invalida el token aunque su
   firma siga vigente y aunque falte para su `exp`.
2. **Un JWT sin `sid` se rechaza.** No se mantiene un mecanismo de autenticación alternativo.
   Consecuencia deliberada: los tokens emitidos antes de este cambio dejan de valer y cada
   usuario debe iniciar sesión una vez tras el despliegue.
3. **Serialización de credenciales contra revocación.** `authenticate` toma la fila del usuario
   con `SELECT … FOR UPDATE` **antes** de verificar la contraseña y mantiene el bloqueo hasta el
   `commit`; `change_password` y `reset_password` toman el mismo bloqueo. Un inicio de sesión
   concurrente con un cambio de contraseña sólo puede fallar (lee el hash nuevo) o quedar con su
   sesión cerrada por el cambio (que revoca todas las demás en la misma transacción). Nunca
   sobrevive una sesión emitida con credenciales recién invalidadas.
4. **Bloqueo persistente y atómico.** El contador se incrementa con la fila bloqueada; nunca con
   un `+= 1` sin bloqueo. El intento fallido se confirma con `commit` **antes** de responder 401,
   porque es el dato que hace que el bloqueo sobreviva a un reinicio del backend.
   La verificación de la contraseña actual en el perfil usa el **mismo mecanismo con un contador
   propio** (`intentos_contrasena_fallidos` / `bloqueado_contrasena_hasta`, migración `0008`):
   cinco fallos dejan la operación bloqueada quince minutos con 423
   `cambio_contrasena_bloqueado`, el quinto intento se confirma con `commit` igual que en el
   ingreso, y con el límite alcanzado **no se compara ninguna contraseña**, así que el endpoint
   deja de ser un oráculo. No comparte estado con el contador de ingreso: un error de tipeo en el
   perfil no bloquea la entrada, un intento fallido de entrada no consume intentos del perfil y
   rotar de sesión no reinicia el límite (el contador es de la cuenta, no de la sesión).
5. **Anti-enumeración.** Una cuenta inexistente recibe la misma respuesta HTTP y el mismo código
   que una contraseña incorrecta, y **no escribe filas**: su bloqueo vive en un mapa en memoria
   acotado. Las cuentas reales nunca dependen de ese mapa. La respuesta es idéntica; el tiempo no
   se iguala artificialmente (la cuenta real paga la verificación de bcrypt y el `commit` del
   intento), así que una diferencia de latencia sigue siendo observable por un atacante paciente.
6. **Cuentas de Google.** `google_sub` sigue siendo la identidad, nunca el correo. Una cuenta sin
   `password_hash` no recibe una contraseña local desde el perfil: el cambio responde 409 y
   remite a la recuperación.
7. **Cambio de contraseña completo en una transacción.** Hash nuevo, invalidación de los tokens
   de recuperación pendientes, cierre de las demás sesiones y contador de intentos a cero. La
   sesión que hace el cambio se conserva.
8. **Recuperación de contraseña revoca todas las sesiones.** El token de recuperación sigue
   siendo de un solo uso, de 30 minutos y guardado como hash.
9. **Cerrar sesión, cambiar la contraseña o revocar sesiones no abandona compras ni libera
   reservas.** Son operaciones de autenticación; el ciclo de vida de las reservas no cambia.
10. **El correo de la cuenta es de solo lectura** en esta iteración. Cambiarlo exige un flujo de
    verificación que el encargo excluye explícitamente.
11. **Los 401 de sesión revocada son distinguibles** (`code: "no_autenticado"`), y sólo ése
    dispara la salida automática en el frontend; el 401 de un inicio de sesión fallido no.
12. **La caché del navegador está acotada a la cuenta.** Las consultas del perfil llevan el
    identificador del usuario en la clave y cerrar la sesión vacía la caché de React Query: otra
    cuenta en el mismo navegador no puede ver datos de la anterior. El 401 sólo cierra la sesión
    si el token que lo produjo sigue siendo el vigente, así una respuesta tardía de una sesión
    anterior no expulsa a quien acaba de ingresar.
13. **Cerrar sesión no espera a la red.** El estado local se borra antes de avisar al backend, y
    el aviso viaja con el token capturado previamente; una respuesta lenta o perdida nunca deja
    el token en el navegador. **Eso no equivale a una revocación garantizada en el servidor**: si
    la petición no llega, la fila `sesion` sigue activa hasta que venza, y el token seguiría
    sirviendo para quien lo tuviera. La revocación efectiva requiere que la petición llegue, que
    se cierre la sesión desde otro dispositivo o que la contraseña se cambie o restablezca.

## 5. Frontend

- `frontend/src/pages/ProfilePage.tsx`: cuenta (avatar con iniciales, nombre editable en línea,
  correo de sólo lectura, rol y estado), seguridad (cambio de contraseña en modal), actividad
  (próximos viajes, historial, cancelados, número de viajes, **importe de tiquetes vigentes**,
  destino más frecuente), compra pendiente reutilizando `usePendingPurchase`, y sesiones activas
  con «cerrar las demás» y cierre de la sesión actual.
- `frontend/src/App.tsx`: `/perfil` con carga diferida dentro de `ProtectedRoute`, bajo
  `PublicLayout`.
- `frontend/src/components/PublicLayout.tsx`: avatar y nombre enlazados a `/perfil`. El
  indicador de compra pendiente sigue igual y en el mismo lugar.
- `frontend/src/lib/auth.tsx`: `logout` asíncrono que cierra primero el estado local y después
  avisa al backend con el token capturado; limpia siempre, incluso si la respuesta falla o nunca
  llega (la sesión del servidor sólo se revoca si el aviso llega: ver §4.13). Manejo central de la
  sesión revocada (`SessionExpiredRedirect` + `SessionExpiredNotice`) que sólo actúa si el token
  del 401 sigue vigente, y vaciado de la caché de consultas al cerrar sesión.
- Las claves de caché del perfil, los tiquetes y las sesiones incluyen el identificador de la
  cuenta, de modo que la caché de un usuario no puede servirse a otro.
- `frontend/src/lib/api.ts`: `updateMe`, `changePassword`, `getSesiones`, `cerrarOtrasSesiones`,
  `logout`, y el enganche central del 401 con comprobación del token.
- No se añadieron claves de `localStorage`: siguen siendo `transporte_token` y
  `transporte_usuario`.

El importe que se muestra es la suma de los tiquetes **vigentes** (emitidos y no cancelados). No
es un «gasto neto» ni un balance: las compras abandonadas o expiradas no son visibles por ningún
endpoint actual (ver §7).

## 6. Compatibilidad con lo existente

- **Google OAuth**: sin cambios en la verificación (JWKS, nonce, cookie de desafío, `google_sub`).
  Lo único nuevo es que el inicio de sesión con Google también abre una fila `sesion` y firma un
  token con `sid`.
- **SMTP**: intacto. No se recuperó `usuarios/mailer.py`; la recuperación sigue usando
  `compartido/correo.py` y `usuarios/recovery_mail.py`, con tokens hasheados y límites por correo
  e IP. El cambio de contraseña autenticado no envía correo.
- **Reservas y compras pendientes**: sin cambios. Las pruebas del ciclo de vida de reservas,
  abandono y compra pendiente siguen pasando.
- **Wompi**: sin cambios. No se tocaron webhooks, conciliación, reembolsos ni emisión de tiquetes.
- **Cancelaciones**: sin cambios.
- **Manifiesto y despacho**: no se tocaron.

## 7. Limitaciones conocidas

1. **Un re-login masivo al desplegar.** Todos los JWT emitidos antes de este cambio carecen de
   `sid` y se rechazan. Es intencional.
2. **El correo no se puede editar** desde el perfil.
3. **`/perfil` deriva la actividad de `mis-tiquetes`.** Las compras abandonadas o expiradas no son
   visibles por ningún endpoint, así que no aparecen en el historial.
4. **Un tercero puede bloquear una cuenta** intentando entrar cinco veces. Mitigación actual:
   ventana de 15 minutos, desbloqueo al expirar y al restablecer la contraseña. No se añadió
   captcha ni límite por IP (fuera de alcance).
5. **La purga de sesiones inservibles ocurre al abrir sesión y al listarlas**, no en cada
   petición. Con muchas sesiones simultáneas podría competir por bloqueos de fila con un cambio
   de contraseña; PostgreSQL resolvería un eventual interbloqueo abortando una transacción, y el
   coste está acotado por `idx_sesion_usuario` e `idx_sesion_expiracion`.
6. **El bloqueo de la cuenta se sostiene mientras dure la solicitud**: verificar bcrypt con la
   fila bloqueada mantiene el bloqueo unos milisegundos por intento. Es el precio de que C1 se
   cumpla en un despliegue con varios workers.
7. **El límite de `cambiar-contrasena` sólo protege esa operación.** Tras cinco verificaciones
   fallidas de la contraseña actual, la cuenta queda quince minutos sin poder cambiar la
   contraseña desde el perfil (423), pero **entrar, cerrar sesiones y restablecer por recuperación
   siguen funcionando**. Es deliberado: comparte los valores del bloqueo de ingreso pero no el
   contador, así que un error de tipeo en el perfil no deja a nadie fuera de su cuenta.

   El límite es **de la cuenta, no de la sesión**. Eso es lo que impide eludirlo rotando sesiones
   —el contador sobrevive a cualquier sesión nueva—, pero también implica que quien tenga un token
   válido puede provocar el bloqueo con cinco intentos equivocados. El impacto está acotado a
   propósito: caduca solo, no toca el ingreso ni la revocación, y el dueño conserva dos salidas que
   no exigen la contraseña —`POST /usuarios/sesiones/cerrar-otras` (expulsa la sesión ajena) y la
   recuperación por correo, que limpia ambos contadores—. Un contador por sesión habría reducido
   esa molestia a cambio de permitir cinco intentos por cada sesión comprometida; se eligió el
   contador de cuenta para no debilitar la protección contra el sondeo de contraseñas. No se añadió
   captcha ni límite por IP.

## 8. Fuera de alcance (recomendación separada)

La rama de Juan incluía ~800 líneas de manifiesto de viaje, despacho y pantallas de
administración (`AdminTripsPage`, `adminGetManifiesto`). No se integraron: son una funcionalidad
distinta, con su propio contrato y sus propias decisiones de autorización. Merecen una revisión
aparte sobre `develop` actual, no un añadido lateral a esta rama.

## 9. Resultados de las pruebas

Línea base medida en un árbol separado sobre `0a99247` (mismo `pytest -q` completo y
`npm test -- --run`):

| Medición | Antes (`0a99247`) | Después (`57e5f2f`) |
|---|---|---|
| Backend (`pytest -q`) | 538 passed | **573 passed**, 0 fallos, 0 errores |
| Frontend (`npm test -- --run`) | 165 passed (10 archivos) | **179 passed** (11 archivos) |
| `npm run typecheck` | limpio | limpio |
| `npm run build` | correcto | correcto (`✓ built in 395ms`) |
| `docker compose --profile api build` | correcto | correcto |

La diferencia de 35 pruebas backend y 14 frontend es exactamente el total de casos nuevos; no se
eliminó ninguna prueba y sólo se reescribió una del frontend cuyo contrato cambió (afirmaba que
`/perfil` respondía 404).

### 9.1 Backend

- Suite completa: `573 passed` en 484 s, con PostgreSQL 18 real por testcontainers en las pruebas
  marcadas `integration` (migraciones, concurrencia, reservas, Wompi, recuperación, semillas).
- Validación de migraciones: incluida en la suite (`test_integration_postgres.py`), que aplica
  `upgrade head` y `downgrade base` sobre PostgreSQL 18 real.
- `docker compose --profile api build`: imagen del backend construida sin errores.

Pruebas nuevas:

- `backend/tests/test_profile_sessions.py` — 35 casos sobre PostgreSQL 18 real: `sid`
  ausente/ajeno/vencido/revocado, salida, listado sin identificadores, cierre de las demás,
  cambio de contraseña (éxito, actual incorrecta, reutilización, tokens de recuperación, cuenta
  Google), perfil y campos no editables, bloqueo persistente y su expiración, anti-enumeración,
  cuenta inactiva, límite de intentos del cambio de contraseña (con su independencia respecto del
  ingreso, su vencimiento, su reinicio y ocho intentos simultáneos), y concurrencia real con dos y
  cuatro hilos más una carrera entre inicio de sesión y cambio de contraseña.
- `frontend/src/test/profile.test.tsx` — 14 casos: acceso anónimo rechazado, edición de nombre,
  sesión revocada, 401 de ingreso fallido, salida correcta, fallida y sin respuesta del backend,
  listado y cierre de las demás sesiones, estadísticas e historial, modal de contraseña, caché
  acotada por cuenta vaciada al salir, 401 tardío que no cierra un ingreso nuevo, edición tardía
  que no revive una sesión cerrada, y bloqueo por intentos mostrado en el diálogo.

## 9.2 Revisión independiente

Dos ciclos de revisión nativa de Gentle AI sobre `a1a9e6e..HEAD`, con lentes de riesgo,
resiliencia y confiabilidad, más un verificador dirigido por corrección. El primero encontró tres
defectos críticos reales en el frontend —caché de consultas compartida entre cuentas y 401 sin
comprobación del token vigente— corregidos en `bdfe0d6`. El segundo, ya sobre el árbol final,
encontró uno más: una respuesta tardía de edición de perfil podía resucitar la sesión cerrada o
sobrescribir la identidad de otra cuenta, corregido en `81073f0`. Cada corrección llevó su prueba
de regresión, verificada roja sin el arreglo. Ambos ciclos cerraron **aprobados** y su autoridad
quedó quemada.

Además se ejecutó `gentle-ai-verify` como verificador independiente sobre `a1a9e6ed..b0adda9`:
sin bloqueadores, 566 pruebas backend y 177 frontend verdes por su cuenta (además de sus propias
sondas sobre `sid`, concurrencia y bloqueo), y seis advertencias; las que no cambian comportamiento
se aplicaron en `c90b323`. La advertencia sobre el contador en `cambiar-contrasena` queda como
limitación documentada (§7.7) y la de reintento tras expirar el bloqueo fue **refutada** por el
refutador del proveedor.

Tras el segundo ciclo quedó abierta una advertencia informativa (R1-001): el cambio de contraseña
no limitaba los intentos con la contraseña actual. Se resolvió como trabajo posterior,
con contador persistente propio y seis pruebas nuevas (§4.4 y §7.7), y esa resolución se sometió a su
propio ciclo de revisión, que la aprobó en el primer pase. Los dos avisos que dejó —el límite es de
la cuenta y no de la sesión, con su mitigación— quedan recogidos en §7.7.

Las pruebas de concurrencia no usan `asyncio.gather` dentro del mismo bucle: el verificador de
bcrypt bloquea el hilo, así que dos peticiones del mismo proceso nunca compiten por la fila.
Cada intento corre en su propio hilo con su propio motor, que es lo que hace un despliegue con
varios workers y lo que ejercita de verdad el `SELECT … FOR UPDATE`.

## 10. Ejecución local

```bash
cd ~/SOFTWARE_BUSES/Software1_Buses-profile-integration

# Backend (el entorno virtual ya existe en backend/.venv)
cd backend
PYTHONPATH=$PWD/scripts .venv/bin/python -m pytest -q              # suite completa
PYTHONPATH=$PWD/scripts .venv/bin/python -m pytest -q tests/test_profile_sessions.py

# Frontend
cd ../frontend
npm ci
npm test -- --run
npm run typecheck

# Aplicación completa con base descartable (crea su propio PostgreSQL y borra todo al salir)
cd ../backend
python3 scripts/demo_seed.py          # API en http://127.0.0.1:8003
# en otra terminal
cd ../frontend && npm run dev         # portal en http://localhost:5173
```

Para comprobar el perfil a mano: registrar una cuenta en
<http://localhost:5173/registro>, entrar, hacer clic en el avatar del encabezado y verificar
(a) el nombre editable, (b) el cambio de contraseña con el aviso de que las demás sesiones se
cierran, (c) las sesiones activas abriendo el portal en una ventana privada, (d) el cierre de la
sesión actual y (e) que un enlace de `mis-tiquetes` sigue funcionando.

## 11. Despliegue y reversión

Despliegue: `alembic upgrade head` antes de arrancar la API nueva (añade una tabla y dos
columnas nullable/`DEFAULT`, sin reescritura de datos) y avisar del re-login único.

Reversión: `alembic downgrade -1` elimina la tabla `sesion` y las dos columnas de bloqueo. Las
sesiones son efímeras, así que perderlas es el efecto esperado; el contador de intentos vuelve a
cero. Si hiciera falta revertir sólo el código, el backend anterior ignora la tabla y las columnas
sobrantes, pero los tokens emitidos con `sid` dejarán de valer en él.
