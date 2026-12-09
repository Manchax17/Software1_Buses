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
