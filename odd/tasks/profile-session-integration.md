# Continuidad — Integración de perfil, sesiones persistentes y seguridad

Documento de traspaso entre sesiones. Escrito al cerrar la primera etapa (auditoría,
aislamiento y persistencia). **No contiene secretos**: ni credenciales, ni tokens, ni claves,
ni cadenas de conexión de producción.

Worktree: `~/SOFTWARE_BUSES/Software1_Buses-profile-integration`
Rama: `feat/profile-session-integration` (local, **sin push**)
Último commit: `b62364b`

---

## 1. Plan integral y restricciones (resumen operativo)

Objetivo: recuperar de `feat/auth-seguridad` (trabajo de Juan Sebastián Ayala Fernández) el
perfil de usuario, las sesiones persistentes y el bloqueo persistente, integrándolos sobre
`develop` **sin perder** ninguna mejora posterior (Google con JWKS + `google_sub`, recuperación
con tokens hasheados y límites, ciclo de vida de reservas, una compra activa por usuario,
abandono seguro, indicador global de compra pendiente, Wompi con conciliación e incidencias).

Restricciones vigentes (no negociables):
- No fusionar `feat/auth-seguridad` con `develop`; no reemplazar archivos en bloque.
- No tocar `main`, `develop` ni `infra/aws-deployment`; no push, merge remoto ni despliegue.
- No usar la base de producción; PostgreSQL desechable y aislado.
- No modificar migraciones históricas ya aplicadas.
- No eliminar funcionalidades existentes para resolver conflictos.
- No exponer credenciales, contraseñas, tokens, claves SMTP ni secretos de Wompi.
- No usar `git reset --hard`, `git clean -fd` ni operaciones destructivas.
- Preservar cambios locales ajenos; mantener la arquitectura modular y los contratos.
- Detenerse sólo ante bloqueo real, decisión funcional no cubierta u operación irreversible.

## 2. SHA exactos auditados

| Ref | SHA | Nota |
|---|---|---|
| `origin/develop` (base de esta rama) | `0a99247ea9ba9bad611969c1d92e5674b95b0974` | incluye la PR #25 (`fix/reservation-lifecycle`) ya fusionada |
| `origin/feat/auth-seguridad` (rama de Juan) | `888a631f13d7b34993dab51e1610e2717af42eae` | creció desde `4bcf0e1` |
| `origin/infra/aws-deployment` | `81a20e1a30161f97fb3bcf2131956bdf8bf63b9b` | no se toca |
| Ancestro común | `94d4603f2371bc134829e697576bd2adddc952bb` | |
| Commits exclusivos de Juan | `7c69bf3` (auth, sesiones, recuperación), `4bcf0e1` (acceso al perfil), `888a631` (sesiones, perfil, manifiesto) | 3 commits |
| Distancia | 85 commits por detrás de develop | |
| Volumen | 35 archivos, +2399 / −219 | |

Head de migraciones en develop: **`0006_reservation_lifecycle`** (verificado con
`git ls-tree origin/develop backend/alembic/versions/`). Por eso la nueva migración es `0007`.

## 3. Decisiones sobre las contribuciones de Juan

| Área | En la rama de Juan | En develop | Decisión |
|---|---|---|---|
| Tabla de sesiones + `intentos_fallidos`/`bloqueado_hasta` | `0004_sesiones_y_bloqueo` sobre `0003` | no existe | **Adaptada** a `0007` sobre `0006` |
| JWT con claim `sid` | sí | JWT sin estado | **Adaptada** (núcleo del requisito) |
| `POST /usuarios/salir`, `GET /usuarios/sesiones`, `POST /usuarios/sesiones/cerrar-otras` | sí | no | **Recuperar** |
| Incremento del contador de intentos | `user.intentos_fallidos += 1` (pierde incrementos concurrentes) | mapa en memoria del proceso | **Reescrito** con `FOR UPDATE` (hecho en `b62364b`) |
| `PATCH /usuarios/yo` | `UsuarioUpdate` con sólo `nombre` | no existe | **Recuperar** (inmune a asignación masiva) |
| `POST /usuarios/cambiar-contrasena` | sí | no | **Adaptar**: + invalidar tokens de recuperación, + cuentas Google (`password_hash` NULL) |
| `ProfilePage.tsx`, ruta `/perfil`, avatar enlazado | sí | no | **Recuperar y adaptar** conservando el indicador de compra pendiente |
| Cambio de correo | no permitido | no existe | **Solo lectura**, documentado como pendiente |
| Google (`tokeninfo` por URL) | implementación antigua | JWKS + nonce + `google_sub` | **Descartada la suya**; sólo se añade creación de sesión |
| `usuarios/mailer.py` | SMTP paralelo propio | `compartido/correo.py` + `recovery_mail.py` | **Descartado** (no duplicar SMTP) |
| Manifiesto / despacho / `AdminTripsPage` / `adminGetManifiesto` | ~800 líneas | no existe | **Fuera de alcance**: auditar y recomendar integración separada |

Atribución: diseño original de Juan Sebastián Ayala Fernández (`7c69bf3`, `4bcf0e1`,
`888a631`); migración, nomenclatura y concurrencia reelaboradas aquí. No se falsifican autores.

## 4. Estado del commit `b62364b`

`feat(auth): persist sessions and account lockout in PostgreSQL` — etapa 1 cerrada y verde.

- Migración `0007_sesiones_y_bloqueo` (aditiva, `down_revision = 0006_reservation_lifecycle`):
  `usuario.intentos_fallidos INTEGER NOT NULL DEFAULT 0`, `usuario.bloqueado_hasta TIMESTAMPTZ
  NULL`, tabla `sesion` (`id_sesion` String(36) PK, `id_usuario` FK CASCADE, `fecha_expiracion`,
  `activa` default TRUE, `creada_en` default now()), índices `idx_sesion_usuario` e
  `idx_sesion_expiracion`. `downgrade` con guarda explícita y sin pérdida silenciosa.
- Modelos ORM: `Sesion`, columnas de bloqueo y `Usuario.sesiones`.
  Nombre de tabla **singular** (`sesion`), convención del repositorio; Juan usaba `sesiones`.
- Repositorio: `add_session`, `purge_dead_sessions`, `get_active_session`,
  `list_active_sessions`, `close_session`, `close_other_sessions`, `close_user_sessions`,
  `register_failed_attempt` (atómico con `FOR UPDATE`), `clear_failed_attempts`.

## 5. Archivos modificados y su propósito

| Archivo | Propósito |
|---|---|
| `backend/alembic/versions/0007_sesiones_y_bloqueo.py` | nueva migración (la de Juan habría creado una segunda rama de Alembic) |
| `backend/src/usuarios/models.py` | `Sesion`, `intentos_fallidos`, `bloqueado_hasta`, relación `sesiones` |
| `backend/src/usuarios/repository.py` | consultas de sesiones y contador de intentos atómico |
| `backend/tests/test_integration_postgres.py` | `TABLAS = 23` (+`sesion`); único cambio en pruebas existentes, documentado |

## 6. Pruebas ejecutadas y resultados reales

| Comando | Resultado |
|---|---|
| `pytest -q tests/test_integration_postgres.py -k migracion` | **1 passed** (cadena `upgrade head` → `downgrade base`) |
| `python -c "import usuarios.repository, usuarios.models"` | imports OK |
| Línea base backend/frontend | **538 passed** / **165 passed** (10 archivos), `typecheck` y `build` correctos |

La línea base se midió sobre el árbol idéntico de `develop` (`0a99247` = `c404e56` + merge) en la
sesión anterior, con la suite completa y PostgreSQL 18 en contenedor. **No** se volvió a medir en
este worktree: el job de línea base quedó interrumpido (el log muestra sólo `deps backend OK` y
el proceso `pytest` ya no estaba vivo). Repetirla es el primer paso de la próxima sesión.

Nota de entorno preexistente: `python -m pytest -q` a secas no recolecta `tests/test_seed_guard.py`
(`seed_guard` no es importable) y rompe dos pruebas de `tests/test_seed_prod.py`. No es una
regresión de este trabajo; se usa `PYTHONPATH=$PWD/scripts`.

## 7. Tareas pendientes con requisitos y criterios de aceptación

**Etapa 2 — validación de sesión en autenticación**
- `compartido/auth.py`: además de firma, vigencia, usuario y estado, validar `sid`: sesión
  existente, `activa`, no vencida, del mismo usuario. JWT sin `sid` → 401 (forzar re-login;
  no mantener un mecanismo alternativo).
- Criterio: token revocado, vencido, con `sid` inexistente o de otro usuario → 401 en cualquier
  recurso protegido; token válido con sesión activa → 200. Token previo a la migración → 401.

**Etapa 3 — servicio y endpoints de sesiones, bloqueo y contraseña**
- `_open_session` unificada para contraseña y Google (UUID `sid`, `jwt_expiration_minutes`).
- `logout`, `list_sessions`, `close_other_sessions`; `POST /api/usuarios/salir`,
  `GET /api/usuarios/sesiones`, `POST /api/usuarios/sesiones/cerrar-otras`.
- Bloqueo persistente sustituyendo el mapa en memoria, **conservando 5 intentos / 15 minutos**;
  usuario inexistente conserva la protección en memoria (anti-enumeración) sin escribir en BD.
- `PATCH /api/usuarios/yo` (sólo `nombre`, trim, 2–120, rechaza vacío).
- `POST /api/usuarios/cambiar-contrasena`: verifica actual, valida nueva 8–72, rechaza igual a la
  anterior, hash actual, cierra las demás sesiones, conserva la actual, invalida tokens de
  recuperación, todo en un commit; cuenta Google (`password_hash` NULL) → 409 con indicación de
  usar recuperación, sin asignar contraseña insegura.
- Criterios: dos fallos concurrentes no pierden incrementos; bloqueo sobrevive reinicio;
  desbloqueo al expirar; contador a cero tras login válido; cerrar sesión invalida el JWT en
  backend; recuperación de contraseña cierra todas las sesiones.

**Etapa 4 — frontend**
- `ProfilePage` adaptada: nombre, correo (solo lectura), rol y estado, edición de nombre,
  cambio de contraseña, sesiones activas con cierre de las demás y de la actual, próximos viajes,
  salidas anteriores, cancelados, estadísticas e importe de **tiquetes vigentes** (nunca
  “gasto neto”), destino frecuente. Compra pendiente reutilizando el hook existente.
- `api.ts`, `types.ts`, `auth.tsx` (`logout` real que llama al backend y limpia siempre),
  `App.tsx` (`/perfil` dentro de `ProtectedRoute`), `PublicLayout` (avatar enlazado **sin quitar**
  el indicador de compra pendiente), manejo de 401/sesión revocada.
- Criterios: nombre actualizado en el encabezado sin re-login; `/perfil` rechaza anónimos;
  sesión revocada expulsa con mensaje claro; sin tokens en `localStorage` más allá de los dos
  existentes.

**Etapa 5 — pruebas**
- Perfil, contraseñas, sesiones, bloqueo e historial según §11 del encargo, con PostgreSQL real
  para concurrencia y bloqueos (nunca sólo SQLite). Frontend: perfil, 401, sesión revocada,
  Google y recuperación sin regresión.
- Regresión completa backend + frontend, `typecheck`, `build`, validación de migraciones,
  `docker compose build` de backend y frontend.
- Criterio: comparar contra la línea base (538 / 165) y explicar cualquier diferencia.

**Etapa 6 — documentación y revisión**
- `docs/profile-sessions.md` con SHA base y de la rama, funcionalidades recuperadas/adaptadas/
  descartadas, archivos, endpoints, cambios de BD, decisiones de seguridad, compatibilidad
  (Google, SMTP, reservas, Wompi), resultados antes/después, limitaciones, ejecución local,
  despliegue, reversión, referencias a los commits de Juan y la tabla comparativa
  «Funcionalidad | Rama original | Develop anterior | Implementación integrada | Evidencia».
- Revisión final independiente (regresiones de auth, autorización, datos de otros usuarios,
  concurrencia, sesiones revocadas, migraciones, Google, SMTP, reservas/Wompi, compilación).
- Criterio: hallazgos relevantes resueltos y pruebas afectadas re-ejecutadas. No declarar una
  revisión independiente si no se realizó.

## 8. Decisiones de seguridad que deben mantenerse

1. `sid` en el JWT y validación en cada petición: revocar en la base invalida el token aunque la
   firma siga vigente.
2. JWT sin `sid` se rechazan; no se mantiene compatibilidad indefinida con tokens previos.
3. Contador de intentos **atómico** (`FOR UPDATE`); nunca volver a `+= 1` sin bloqueo.
4. Protección anti-enumeración: misma respuesta para cuenta inexistente, inactiva y con envío
   fallido; el bloqueo de usuarios inexistentes no crea filas.
5. Google: `google_sub` como identidad, JWKS + nonce; **nunca** vincular cuentas por coincidencia
   de correo. El correo ya es autoridad verificada por Google.
6. SMTP: sólo `compartido/correo.py` + `recovery_mail.py`; no `usuarios/mailer.py`; tokens de
   recuperación hasheados, un solo uso, 30 min, límites por correo e IP, enlace desde
   `FRONTEND_URL`, token sólo en el fragmento.
7. Cambio de contraseña: verifica la actual, rechaza reutilizarla, revoca las demás sesiones y los
   tokens de recuperación en el mismo commit; cuentas Google no reciben contraseña insegura.
8. Correo de la cuenta: sólo lectura en esta iteración.
9. Cerrar sesión, cambiar contraseña o revocar sesiones **no** abandona compras ni libera reservas.
10. No tocar Wompi, conciliación, webhooks, reembolsos ni emisión de tiquetes.

## 9. Comandos y configuración para pruebas aisladas

```bash
cd ~/SOFTWARE_BUSES/Software1_Buses-profile-integration

# Backend
cd backend
python3 -m venv .venv && .venv/bin/pip -q install -e '.[dev]'
PYTHONPATH=$PWD/scripts .venv/bin/python -m pytest -q                    # suite completa (~7 min)
PYTHONPATH=$PWD/scripts .venv/bin/python -m pytest -q tests/test_...py   # dirigida
# El contenedor de pruebas es postgres:18-alpine (testcontainers, imagen ya cacheada; Docker requerido).
# Escape hatch sin Docker: VENTAS_TEST_DATABASE_URL=postgresql+asyncpg://... (base desechable).

# Frontend
cd ../frontend && npm ci && npm test -- --run && npm run typecheck && npm run build

# PostgreSQL aislado + alembic (proyecto y puerto propios; nunca 5432 del compose por defecto)
cd .. && POSTGRES_PORT=55440 docker compose -p transpamplona-profile-test up -d postgres
ALEMBIC_DATABASE_URL="postgresql+asyncpg://transporte_user:...@127.0.0.1:55440/transporte_db" \
  backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
docker compose -p transpamplona-profile-test down -v     # borra sólo el volumen de este proyecto
```

Reglas de aislamiento: proyecto compose `transpamplona-profile-test`, puerto propio (p. ej. 55440),
volumen exclusivo, `.env` de pruebas propio. Nunca `transporte_prod`, nunca recursos AWS.

## 10. Riesgos técnicos detectados

1. **Colisión de revisiones**: `0007_sesiones_y_bloqueo` cuelga de `0006_reservation_lifecycle`. Si
   otra rama crea su propio `0006`/`0007` sobre `0005`, al integrarse habrá dos cabezas y hará
   falta un `alembic merge` (trivial: tablas distintas).
2. **Tokens previos**: al exigir `sid`, todos los JWT emitidos antes del despliegue dejarán de
   valer; es intencional, pero debe comunicarse (re-login masivo).
3. **Bloqueo malicioso**: un tercero puede bloquear la cuenta de otro intentando entrar 5 veces.
   Mitigación actual: ventana de 15 minutos y desbloqueo por recuperación de contraseña. No se
   añade captcha ni límite por IP en esta iteración (fuera de alcance).
4. **Purga de sesiones** en cada apertura: coste acotado por índices; vigilar si crece el volumen.
5. **`/perfil` depende de `mis-tiquetes`**: el historial se deriva de tiquetes reales; compras
   abandonadas o expiradas **no** son visibles por ningún endpoint actual (limitación a documentar).
6. **Frontend acoplado**: `PublicLayout` ya contiene el indicador de compra pendiente; cualquier
   reemplazo en bloque desde la rama de Juan lo eliminaría.
7. **Contexto de sesión**: en la sesión anterior los subagentes dejaron de estar disponibles y el
   contexto llegó al ~50 %; conviene continuar en una sesión nueva con delegación disponible.

## 11. Cómo continuar desde la etapa 2 (sin repetir la auditoría)

1. `cd ~/SOFTWARE_BUSES/Software1_Buses-profile-integration && git log --oneline -3` →
   debe estar `b62364b` sobre `0a99247`, árbol limpio.
2. **No repetir** la auditoría de la rama de Juan: sus versiones ya están extraídas en
   `/tmp/juan/` (models, service, repository, router, schemas, mailer, auth, config, migración,
   `test_usuarios.py`, `ProfilePage.tsx`, `api.ts`, `auth.tsx`, `types.ts`, `PublicLayout.tsx`,
   `GoogleButton.tsx`, `App.tsx`, `LoginPage.tsx`, `RegisterPage.tsx`, `RecoverPage.tsx`). Si esa
   carpeta ya no existe: `git show origin/feat/auth-seguridad:<ruta> > /tmp/juan/<archivo>`.
3. Leer este documento, `odd/tasks/` para el estilo, y el código actual de
   `backend/src/usuarios/{service,repository,router,schemas}.py`, `compartido/auth.py` y
   `frontend/src/lib/{api,auth,types}.ts` antes de editar.
4. Ejecutar primero la línea base completa (sección 9) y registrar los números.
5. Implementar por etapas con un commit por unidad (sección 7), empezando por la etapa 2.
6. Al terminar: suites completas, `typecheck`, `build`, migraciones, `docker compose build`,
   documento `docs/profile-sessions.md`, revisión independiente. **No** push, merge ni despliegue.

---

## 12. Especificación vigente (`S#`)

Cadenas del encargo, literales:

- **S1** «Validación del identificador de sesión `sid`.»
- **S2** «Integración de sesiones con autenticación convencional y Google.»
- **S3** «Revocación efectiva de JWT.»
- **S4** «Bloqueo persistente y seguro ante concurrencia.»
- **S5** «Servicios de actualización de perfil y cambio de contraseña.»
- **S6** «Endpoints y esquemas correspondientes.»
- **S7** «Integración de `ProfilePage.tsx`.»
- **S8** «Acceso al perfil desde el encabezado.»
- **S9** «Historial y estadísticas de viajes.»
- **S10** «Consulta y cierre de sesiones.»
- **S11** «Pruebas automatizadas.»
- **S12** «Verificación visual mediante navegador.»
- **S13** «Documentación técnica final.»
- **S14** «Revisión independiente, si está disponible.»
- **C1** «No permitir que un inicio de sesión concurrente emita una sesión válida utilizando
  credenciales que acaban de ser invalidadas.»
- **C2** «Conserva el diseño y las contribuciones útiles de Juan, adaptándolos a la arquitectura
  actual.»
- **C3** «Preservar íntegramente Google OAuth, SMTP, Wompi, reservas, compras pendientes,
  cancelaciones y las demás funcionalidades existentes.»
- **C4** «No introducir cambios de correo electrónico sin verificación, otro sistema SMTP
  paralelo ni modificaciones de manifiesto o despacho fuera del alcance.»

## 13. Tareas

| ID | Requisito | Ruta | Estado |
|---|---|---|---|
| T1 | Persistencia de sesiones y bloqueo (migración, modelos, repositorio) | inline | hecho `b62364b` |
| T2 | S1, S3: validar `sid` en cada petición protegida | `compartido/auth.py` | hecho |
| T3 | S2, S4, S5, S6, S10: servicio y endpoints de sesión, bloqueo, perfil y contraseña | `usuarios/*` | hecho |
| T4 | S7, S8, S9, S10: perfil en el frontend, acceso desde el encabezado, historial y sesiones | `frontend/src/**` | hecho `23b6efe` |
| T5 | S11: pruebas backend y frontend | `backend/tests`, `frontend/src/test` | hecho (`57e5f2f` corrige tres suites) |
| T6 | S12, S13, S14: verificación visual, `docs/profile-sessions.md`, revisión | `docs/` | hecho |

## 14. Registro

**L1** — Encargo recibido (literal): «# Continuación de la integración de perfil y seguridad /
Continúa el trabajo iniciado en la sesión anterior dentro del siguiente worktree:
`~/SOFTWARE_BUSES/Software1_Buses-profile-integration` / Rama: `feat/profile-session-integration`. /
Estado esperado: HEAD `a1a9e6e`, documento de continuidad; implementación inicial `b62364b`; base
develop `0a99247`; rama original de Juan Sebastián `feat/auth-seguridad`, commit `888a631`. /
Instrucciones iniciales: comprobar el estado de Git y el worktree; leer íntegramente el documento de
continuidad; usarlo como especificación principal; no repetir la auditoría ni reimplementar la
migración, los modelos o el repositorio existentes; verificar brevemente la consistencia de la
primera etapa. El entorno virtual del backend ya está instalado; las dependencias del frontend
todavía deben instalarse mediante `npm ci`. Los archivos originales de Juan pueden estar en
`/tmp/juan/`; si no existen, recuperarlos de `888a631`. Implementación pendiente: validación del
identificador de sesión `sid`; integración de sesiones con autenticación convencional y Google;
revocación efectiva de JWT; bloqueo persistente y seguro ante concurrencia; servicios de
actualización de perfil y cambio de contraseña; endpoints y esquemas correspondientes; integración
de `ProfilePage.tsx`; acceso al perfil desde el encabezado; historial y estadísticas de viajes;
consulta y cierre de sesiones; pruebas automatizadas; verificación visual mediante navegador;
documentación técnica final; revisión independiente, si está disponible. Conserva el diseño y las
contribuciones útiles de Juan, adaptándolos a la arquitectura actual. Invariantes: preservar
íntegramente Google OAuth, SMTP, Wompi, reservas, compras pendientes, cancelaciones y las demás
funcionalidades existentes; no introducir cambios de correo electrónico sin verificación, otro
sistema SMTP paralelo ni modificaciones de manifiesto o despacho fuera del alcance; prestar
atención a las condiciones de carrera entre inicio de sesión, bloqueo, cambio de contraseña,
recuperación y revocación de sesiones; no permitir que un inicio de sesión concurrente emita una
sesión válida utilizando credenciales que acaban de ser invalidadas. Línea base: 538 backend y 165
frontend; la ejecución de referencia en este worktree quedó interrumpida. Si se necesita la línea
base exacta, usar `0a99247` en un entorno separado. Ejecutar las pruebas completas al finalizar,
incluyendo PostgreSQL real, concurrencia, migraciones, TypeScript, build de Vite y construcción
Docker. Usar pruebas focalizadas durante el desarrollo. Trabajar de forma autónoma; commits
pequeños; actualizar el documento cuando sea necesario; delegar lo que no genere conflictos.
Restricciones: no push; no abrir ni fusionar pull requests; no modificar develop, main ni
infra/aws-deployment; no usar bases de producción; no desplegar en AWS; no modificar migraciones
históricas; no exponer secretos; no eliminar cambios existentes para resolver incompatibilidades.»

**L2** — Línea base reproducida en un worktree separado sobre `0a99247`: 538 pruebas backend y 165
frontend, idénticas a las documentadas. La medición se hizo con `pytest -q` completo y
`npm test -- --run` sobre un venv y un `npm ci` propios de ese árbol.

**L3** — Etapa 2 y 3 implementadas: `create_access_token` exige `session_id`; `compartido/auth.py`
valida `sid` contra la fila `sesion` (activa, vigente, del mismo usuario) y rechaza tokens sin
`sid`; el inicio de sesión bloquea la fila del usuario con `FOR UPDATE` antes de verificar la
contraseña, y el cambio de contraseña toma el mismo bloqueo, de modo que nunca se emite una sesión
con una contraseña recién invalidada (C1). El intento fallido se confirma con `commit` antes de
responder 401 para que el bloqueo sobreviva a un reinicio; el mapa en memoria queda solo para
correos inexistentes (anti-enumeración, sin escribir filas).

**L4** — Pruebas: `backend/tests/test_profile_sessions.py` (28 casos, PostgreSQL 18 real) cubre
`sid` ausente/ajeno/vencido/revocado, salida, listado sin identificadores, cierre de las demás,
cambio de contraseña, tokens de recuperación, cuentas Google, perfil y campos no editables,
bloqueo persistente y su expiración, anti-enumeración, y concurrencia real con dos y cuatro
hilos y con cambio de contraseña simultáneo.

**L5** — Etapa 4 delegada a un worker con las superficies de edición acotadas a
`frontend/src/{pages/ProfilePage.tsx,App.tsx,components/PublicLayout.tsx,lib/{api,types,auth}.ts(x),test/}`.
Resultado verificado por el orquestador: 174 pruebas, `typecheck` y `build` en verde; el
indicador de compra pendiente del encabezado quedó intacto y no se añadieron claves de
`localStorage`.

**L6** — Verificación visual real (S12): Chrome 156 sin interfaz, vía CDP, contra
`backend/scripts/demo_seed.py` (PostgreSQL descartable) y `npm run dev`. Se creó una cuenta,
se emitieron tres tiquetes pagados y se abrieron dos sesiones reales. `/perfil` renderizó
«Cuenta», «Seguridad», «Mi actividad» (con «Importe de tiquetes vigentes») y «Sesiones activas»
con la marca «Esta sesión», a 1440 y a 390 px; el avatar del encabezado expone
`aria-label="Mi perfil: …"`. Sin excepciones de JavaScript; el único 503 visto fue un corte
`ERR_NETWORK_CHANGED` de Chrome, no del backend (su registro no tiene errores).

**L7** — La suite completa del backend destapó dos suites roto por el cambio (import local de
los helpers de sesión y una lista `usuarios` eliminada) y una aserción de migración que comparaba
`SELECT * FROM usuario` (0007 añade dos columnas al final). Corregidas en `57e5f2f` conservando
la intención de cada prueba.

**L8** — Revisión nativa independiente sobre `a1a9e6e..HEAD` con lentes de riesgo, resiliencia y
confiabilidad: encontró tres defectos críticos introducidos por esta rama en el frontend —caché de
React Query compartida entre cuentas, caché no vaciada al cerrar sesión y un 401 sin comprobar si
el token seguía vigente—. Corregidos en `bdfe0d6` con tres pruebas de regresión que se verificaron
rojas sin el arreglo (3 failed / 9 passed) y verdes con él. El validador dirigido aceptó la
corrección, el ciclo se cerró **aprobado** y la autoridad quedó quemada.

**L9** — Verificación independiente con `gentle-ai-verify`: sin bloqueadores, 566 pruebas backend
y 177 frontend verdes por su cuenta, y seis advertencias. Se aplicaron las que no cambian
comportamiento: aserción del `password_hash` en la cuenta Google, valores por defecto de las
columnas nuevas de 0007, un caso nuevo de cuenta desactivada con sesión vigente, eliminación de
`get_active_session` (código muerto) y corrección de la frase de la documentación sobre el tiempo
de respuesta. Se dejan como limitación documentada el vaciado del mapa anti-enumeración al llenarse
y el conteo de intentos por contraseña sobre cuentas de Google.



**L10** — Segundo ciclo de revisión sobre el árbol final: encontró que una respuesta tardía de
edición de perfil podía restaurar la identidad de una sesión cerrada o sobrescribir la de otra
cuenta. Corregido en `81073f0` con `updateUser` condicionado a que el token siga existiendo y la
cuenta guardada sea la misma; prueba de regresión roja sin el arreglo. Ciclo cerrado **aprobado**.
Queda como limitación documentada (§7.7 de `docs/profile-sessions.md`) que `cambiar-contrasena` no
incremente el contador de intentos fallidos, y el hallazgo sobre el reintento tras expirar el
bloqueo fue refutado por el proveedor.

**L11** — Encargo de cierre: resolver el hallazgo R1-001 (intentos ilimitados de contraseña actual
en `POST /usuarios/cambiar-contrasena`). Se añadió la migración `0008_intentos_cambio_contrasena`
con un contador y un bloqueo **propios de esa operación**, separados de los del ingreso, sobre el
mismo bloqueo de fila ya existente (orden usuario → sesiones intacto): cinco fallos → 423
`cambio_contrasena_bloqueado` durante 15 minutos, quinto intento confirmado con `commit`, y con el
límite alcanzado no se compara ninguna contraseña. Seis pruebas nuevas en backend (límite,
independencia bidireccional con el ingreso, vencimiento, reinicio tras éxito, limpieza por
recuperación y ocho intentos concurrentes) y una en frontend que verifica el mensaje del 423 en el
diálogo. Verificado rojo con la comprobación del límite neutralizada (2 failed). Además se
precisó en la documentación que el cierre de sesión sin red no garantiza la revocación en el
servidor.
