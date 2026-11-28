# Sistema web de transporte intermunicipal

Monorepositorio con **backend FastAPI**, **PostgreSQL 18 con Alembic** y **frontend React + Vite 8**, según la especificación de scaffolding y la documentación del stack FastAPI.

> Esta entrega es un **scaffolding ejecutable**: las capas están conectadas, la migración y las restricciones críticas funcionan sobre PostgreSQL 18, y las pantallas navegan. Las integraciones que siguen pendientes se enumeran explícitamente más abajo.

---

## 1. Estado de la entrega

### Implementado y verificado

- Backend ASGI con routers separados por subsistema (`usuarios`, `despacho`, `ventas`, `cancelaciones`, `pagos`, `compartido`).
- Configuración por variables de entorno con Pydantic Settings y conexión asíncrona a PostgreSQL con SQLAlchemy 2 + asyncpg.
- Migración inicial de Alembic con las **17 tablas** (16 de negocio + `token_recuperacion`), enums, checks, claves foráneas e índices de la fuente.
- Restricciones críticas en la base:
  - índice único parcial `uq_reserva_silla_activa_confirmada` para reservas `ACTIVA`/`CONFIRMADA`;
  - índice único parcial `uq_tiquete_vendido_viaje_silla`;
  - dos restricciones `EXCLUDE USING gist` en `viaje` (bus y conductor), con rangos `[salida, llegada)` y solo estados `PROGRAMADO`/`EN_CURSO`.
- API inicial: registro/login JWT, catálogo de ciudades/rutas/buses/conductores/viajes, mapa de sillas, creación de compra con reserva de 10 minutos, pago simulado, consulta de tiquetes, cotización/cancelación con reembolso y endpoints de administración.
- Job de APScheduler que expira reservas vencidas cada 60 segundos.
- Frontend con las 10 rutas pedidas, Tailwind CSS, TanStack Query, React Hook Form y Zod.
- Pruebas de importación/contrato, reembolsos en valores frontera, integración con PostgreSQL 18 real (testcontainers) y smoke tests de las pantallas con Vitest + Testing Library.

### Pendiente o limitado (declarado a propósito)

| Tema | Estado |
|---|---|
| Envío real de correo (SMTP/Mailtrap) | **Pendiente**. El token de recuperación se guarda; en entorno local se escribe en el log del backend. No hay envío de correos ni plantillas. |
| Pasarela de pago real | **No existe**. Solo hay adaptador simulado; no se mueve dinero ni se almacenan datos sensibles de tarjeta. La UI permite tarjeta y PSE simulados. |
| Registro con Google y aceptación de términos | **No implementados**. Requieren decisión de producto, soporte real y textos legales; no se simulan. |
| Filtros por tipo de servicio, calendario y edición/eliminación de recursos | **Pendientes de contrato**. La UI los muestra deshabilitados o explica su ausencia; no se presentan como funciones activas. |
| Autenticación endurecida para producción | El token JWT se guarda en `localStorage` (decisión inicial). No hay cookies `httpOnly`, refresh tokens ni protección CSRF. |
| Confirmación por correo de compra/cancelación | **Pendiente**. |
| Actualización automática del mapa de sillas | La API calcula disponibilidad al consultar; el frontend no hace polling continuo. |
| Despliegue en Vercel/Render/Neon | **No configurado** en esta entrega. |
| Seed automático | No se ejecuta desde Docker ni desde Alembic. `scripts/seed_dev.py` es explícitamente de desarrollo. |
| Suite E2E automatizada en el repositorio | **No incluida**. Se realizó una verificación manual con Chromium headless sobre una base aislada; las pruebas automatizadas del repositorio usan Vitest/jsdom. |

---

## 2. Estructura

```text
RepositorioGithub/
├── README.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/0001_esquema_inicial.py
│   ├── scripts/seed_dev.py
│   ├── src/
│   │   ├── main.py
│   │   ├── compartido/
│   │   ├── usuarios/
│   │   ├── despacho/
│   │   ├── ventas/
│   │   ├── cancelaciones/
│   │   └── pagos/
│   └── tests/
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── vitest.config.ts
    ├── index.html
    └── src/
        ├── components/
        ├── lib/
        ├── pages/
        └── test/
```

Cada módulo de negocio contiene `router.py`, `schemas.py`, `service.py`, `models.py`, `repository.py` y `__init__.py`. `compartido` concentra configuración, motor/sesión, base declarativa, enums, seguridad, utilidades, autenticación y planificador.

Los archivos existentes del repositorio original (`SPEC.md`, `Entrega2_Propuestas/`, `paso_1_...md`, `docker-compose.yml` de la raíz, `backend/src/compartido/` de la raíz) **no fueron eliminados ni modificados**.

---

## 3. Requisitos

- **Docker** y **Docker Compose** (para PostgreSQL 18 y para las pruebas de integración).
- **Python 3.12 o superior**. Se recomienda `uv`; también funciona `pip`.
- **Node.js ^20.19.0 o >=22.12.0** (requisito de Vite 8). El proyecto se verificó con Node 22.
- Sin credenciales reales: todos los valores de `.env.example` son locales y de ejemplo.

Versiones principales del frontend: React 19, Vite 8.4, TypeScript 5.9, Tailwind CSS 4.3, TanStack Query 5, React Hook Form 7, Zod 4, React Router 7.

---

## 4. Puesta en marcha local

Todos los comandos asumen que estás en `RepositorioGithub/`.

### 4.1 Base de datos PostgreSQL 18

```bash
cp .env.example .env
docker compose up -d
docker compose ps          # esperar estado healthy
```

El contenedor usa la imagen oficial `postgres:18-alpine`, un healthcheck con `pg_isready` y el volumen `postgres_data` montado en `/var/lib/postgresql` (ruta correcta para PostgreSQL 18). **No hay scripts SQL de inicialización**: Alembic es la única autoridad del esquema.

Si el puerto `5432` está ocupado, cambia `POSTGRES_PORT` en `.env` y ajusta `DATABASE_URL`. Si ya tienes otro contenedor PostgreSQL de este mismo proyecto en ejecución, usa ese contenedor o deténlo antes de levantar este Compose.

### 4.2 Backend

```bash
cd backend

# Opción uv (recomendada)
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -e ".[dev]"

# Alternativa con pip
# python3.12 -m venv .venv
# source .venv/bin/activate
# pip install -e ".[dev]"

alembic upgrade head
python scripts/seed_dev.py     # opcional, datos de demostración
uvicorn main:app --reload --port 8003
```

Si no instalas el paquete en modo editable, ejecuta `PYTHONPATH=src uvicorn main:app --reload --port 8003`.

- API: <http://localhost:8003>
- Swagger: <http://localhost:8003/docs>
- OpenAPI JSON: <http://localhost:8003/openapi.json>
- Salud: <http://localhost:8003/api/salud>

Credenciales de desarrollo creadas por el seed (solo locales):

| Rol | Correo | Contraseña |
|---|---|---|
| Administrador | `admin@transporte.edu.co` | `Admin123*` |
| Cliente | `cliente@transporte.edu.co` | `Cliente123*` |

El seed usa `pwdlib`/bcrypt para generar hashes reales en el momento de ejecutarse. No se copiaron hashes BCrypt inválidos de la fuente. Los viajes se calculan relativos al instante de ejecución, de modo que quedan en el futuro después de insertarse.

### 4.3 Frontend

```bash
cd frontend
npm install
npm run dev
```

- Aplicación: <http://localhost:5173>
- El proxy de Vite redirige `/api` a `http://localhost:8003` (configurable con `VITE_PROXY_TARGET`).
- Para cambiar el puerto del backend, copia `frontend/.env.example` a `frontend/.env.local` y ajusta `VITE_PROXY_TARGET` y `VITE_API_DOCS_URL`. Mantén `VITE_API_URL=/api` para usar el proxy y reinicia Vite después de cambiar la configuración.

Build de producción:

```bash
npm run build      # tsc --noEmit && vite build
npm run preview
```

---

## 5. Variables de entorno

Las variables del backend se leen desde `.env` en `backend/` o desde `../.env` (es decir, `RepositorioGithub/.env` cuando se ejecuta desde `backend/`).

| Variable | Uso | Valor local de ejemplo |
|---|---|---|
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT` | Contenedor PostgreSQL 18 | `transporte_db`, `transporte_user`, `transporte_pass_dev`, `5432` |
| `DATABASE_URL` | Conexión del backend (se normaliza a asyncpg) | `postgresql+asyncpg://transporte_user:transporte_pass_dev@localhost:5432/transporte_db` |
| `ENVIRONMENT`, `DEBUG` | Perfil de ejecución | `local`, `false` |
| `API_PREFIX` | Prefijo de la API | `/api` |
| `CORS_ORIGINS` | Orígenes permitidos, separados por coma | `http://localhost:5173,http://127.0.0.1:5173` |
| `JWT_SECRET`, `JWT_ALGORITHM`, `JWT_EXPIRATION_MINUTES` | Firma y vida del token | secreto local de ejemplo, `HS256`, `60` |
| `RESERVATION_MINUTES` | Duración de la reserva de silla | `10` |
| `SCHEDULER_ENABLED` | Activa APScheduler | `true` |
| `APP_TIMEZONE` | Zona de presentación | `America/Bogota` |
| `SMTP_*` | Correo (pendiente) | valores locales de Mailtrap/dev |
| `VITE_API_URL` | URL que usa el frontend | `/api` |
| `VITE_PROXY_TARGET` | Destino del proxy de Vite | `http://localhost:8003` |
| `VITE_API_DOCS_URL` | Enlace a Swagger en el pie de página | `http://localhost:8003/docs` |

No se incluyen secretos reales ni credenciales productivas. Para producción deben generarse un `JWT_SECRET` distinto y credenciales propias.

---

## 6. Base de datos y migraciones

La revisión `0001_esquema_inicial` crea:

- Enums: `rol_usuario`, `estado_general`, `estado_bus`, `estado_silla`, `estado_viaje`, `estado_compra`, `estado_reserva`, `estado_tiquete`, `metodo_pago`, `estado_pago`, `tipo_transaccion`, `estado_transaccion`, `estado_cancelacion`.
- 17 tablas: `usuario`, `token_recuperacion`, `ciudad`, `ruta`, `bus`, `silla_bus`, `conductor`, `viaje`, `compra`, `pasajero`, `reserva_silla`, `tiquete`, `pago`, `datos_tarjeta`, `datos_pse`, `transaccion_pago`, `cancelacion`.
- `CREATE EXTENSION IF NOT EXISTS btree_gist` antes de las restricciones de exclusión.
- Importes `NUMERIC(12, 2)`, fechas/horas `TIMESTAMPTZ` y almacenamiento en UTC.
- Corrección de `ruta.estado`: el valor por defecto es `'ACTIVO'` (no `'ACTIVA'`).
- Índices parciales y restricciones `EXCLUDE` con SQL directo, tal como exige la especificación.

Comandos:

```bash
cd backend
alembic upgrade head
alembic current
alembic downgrade base
alembic upgrade head
```

El `downgrade` elimina las tablas y los enums creados por la revisión, pero **no elimina `btree_gist`**: es una extensión compartida de la base y la reversión no asume su propiedad ni su uso exclusivo.

### Verificación del esquema

```bash
docker compose exec postgres psql -U transporte_user -d transporte_db \
  -c "select count(*) from information_schema.tables where table_schema='public' and table_name <> 'alembic_version';"
# 17
```

Si ya existía un volumen de desarrollo con una revisión previa llamada `0001_esquema_inicial`, `alembic upgrade head` la reconoce como head y no vuelve a crear el esquema. Para una base limpia, crea otra base (`CREATE DATABASE ...`) o elimina el volumen **solo si aceptas perder los datos** (`docker compose down -v`).

### Restricciones comprobadas

En una base aislada se verificó:

- inserción de dos reservas `ACTIVA`/`CONFIRMADA` para el mismo `(id_viaje, id_silla)` → SQLSTATE **23505**;
- solapamiento de viajes del mismo bus → SQLSTATE **23P01**;
- solapamiento del mismo conductor → SQLSTATE **23P01**;
- viajes contiguos (`llegada == salida`) → sin conflicto;
- viajes en estado `CANCELADO` solapados → sin conflicto (fuera del predicado de la exclusión);
- reservas `LIBERADA` y tiquetes `CANCELADO` → no compiten con los índices parciales.

Estas comprobaciones están automatizadas en `backend/tests/test_integration_postgres.py`.

---

## 7. API inicial

Todas las rutas cuelgan de `/api`.

| Método y ruta | Descripción | Acceso |
|---|---|---|
| `GET /salud` | Estado de la API y PostgreSQL | Público |
| `POST /usuarios/registro` | Registro de cliente | Público |
| `POST /usuarios/ingresar` | Login y token JWT | Público |
| `GET /usuarios/yo` | Usuario autenticado | Token |
| `POST /usuarios/recuperar` | Solicita token de recuperación | Público |
| `POST /usuarios/restablecer` | Cambia contraseña con token | Público |
| `GET /ciudades`, `/rutas`, `/buses`, `/conductores` | Catálogo | Público |
| `GET /viajes?origen=&destino=&fecha=` | Búsqueda de viajes | Público |
| `GET /viajes/{id}` | Detalle y mapa de sillas | Público |
| `POST /compras` | Crea compra y reserva sillas por 10 min | Cliente |
| `GET /compras/{id}` | Consulta compra propia | Cliente |
| `GET /mis-tiquetes` | Tiquetes del usuario | Cliente |
| `POST /pagos/simulado` | Pago simulado tarjeta/PSE | Cliente |
| `GET /pagos/{compra_id}` | Consulta pago | Cliente |
| `GET /cancelaciones/cotizacion/{tiquete_id}` | Reembolso estimado | Cliente |
| `POST /cancelaciones/{tiquete_id}` | Cancela y registra reembolso | Cliente |
| `GET /admin/viajes` | Todos los viajes | Administrador |
| `POST /admin/ciudades`, `/rutas`, `/buses`, `/conductores`, `/viajes` | Crear recursos | Administrador |
| `PATCH /admin/viajes/{id}/estado` | Cambiar estado | Administrador |

Reglas implementadas en el backend:

- máximo **5 pasajeros** por compra (Pydantic y servicio);
- reserva de sillas por **10 minutos**;
- liberación de reservas vencidas por APScheduler y disponibilidad calculada aunque el job aún no haya corrido; al crear una compra se expiran en la misma transacción las reservas `ACTIVA` vencidas, de modo que la disponibilidad y el índice único parcial coincidan;
- compra dentro de una transacción; si una silla ya no está libre, se revierte y se responde `409`;
- pago simulado determinista: se rechaza si el token contiene `RECHAZ` o si `ultimos4` es `0000`; no se guardan datos sensibles de tarjeta (solo token de prueba, últimos 4 y franquicia);
- reembolso con `Decimal`: **> 24 h → 90 %**, **2–24 h inclusive → 50 %**, **< 2 h → 0 %**;
- cruces de bus/conductor rechazados por PostgreSQL (`23P01`) y traducidos a `409`.

El detalle exacto de contratos está en Swagger (`/docs`) y en `frontend/src/lib/types.ts`.

---

## 8. Frontend

Rutas solicitadas:

| Ruta | Contenido |
|---|---|
| `/` | Inicio y buscador de viajes (React Hook Form + Zod) |
| `/viajes` | Resultados de búsqueda desde la API |
| `/viajes/:id` | Detalle y mapa visual de sillas con estado + texto/ícono |
| `/compra` | Selección de hasta 5 sillas, datos de pasajeros y pago simulado (protegida) |
| `/mis-tiquetes` | Tiquetes, cotización y cancelación (protegida) |
| `/ingresar` | Inicio de sesión |
| `/registro` | Registro con confirmación de contraseña |
| `/recuperar` | Solicitud y restablecimiento con token |
| `/admin/recursos` | Ciudades, rutas, buses y conductores (solo administrador) |
| `/admin/rutas` | Alias que redirige a `/admin/recursos` |
| `/admin/viajes` | Programación de viajes (solo administrador) |

Estados de silla: disponible (verde, `○`), reservada (ámbar, `◐`), ocupada (rojo, `●`), inhabilitada (gris, `×`) y seleccionada (azul marino, `✓`). El estado no depende solo del color.

### Alineación visual con los mockups

- Identidad **TransPamplona** con azul marino, naranja y tipografías Poppins/Inter.
- Tres composiciones: sitio público con cabecera y pie, autenticación dividida con fotografía y formulario, y administración con cabecera superior, barra lateral azul y contenido claro.
- Inicio con hero, buscador superpuesto, destinos destacados desde tarifas reales, pasos de uso y tarjetas de confianza.
- Resultados con barra de búsqueda, filtros de horario funcionales, tarjetas horizontales y paginación del lado del cliente.
- Detalle con cabina de bus, pasillo, leyenda accesible y selección de hasta cinco sillas; la selección se comparte con `/compra` mediante parámetros de URL.
- Compra en dos pasos: datos de pasajeros y reserva; después, temporizador real del servidor, pago tarjeta/PSE simulado y resumen.
- Tiquetes agrupados por compra, con cancelación por silla y diálogo accesible de previsualización de reembolso.
- Administración con pestañas, búsqueda, tablas, formulario de viaje con fecha/hora separadas, error de conflicto 409 y cambio de estado.

Las fotografías son alternativas locales de Wikimedia Commons, no capturas de los mockups. La marca, el favicon y la ilustración del bus son originales. Créditos, licencias y cambios están en [`frontend/public/images/ATTRIBUTION.md`](frontend/public/images/ATTRIBUTION.md).

### Pruebas de pantallas

```bash
cd frontend
npm test
```

Las **16 pruebas** de Vitest + Testing Library renderizan las rutas con datos simulados, comprueban la redirección sin sesión, el bloqueo de administración a un cliente, la pantalla 404, la selección de sillas, la preselección en compra y la apertura/cierre del diálogo de reembolso. Además se realizó una verificación manual con Chromium headless sobre una base aislada: 16 capturas (1440×1000 en escritorio y 390×844 en móvil), sin errores de consola ni `pageerror`, incluyendo búsqueda → detalle → reserva → pago simulado → tiquetes → diálogo de cancelación, y administración con usuario autorizado.

---

## 9. Pruebas

Desde `backend/`:

```bash
# Pruebas rápidas, sin Docker
pytest -q -m "not integration"

# Todo, incluyendo PostgreSQL 18 real con testcontainers
pytest -q
```

Resultados obtenidos en esta entrega:

- `pytest -q -m "not integration"` → **16 passed**.
- `pytest -q` → **18 passed** (16 unitarias/contrato + 2 de integración).
- `pytest -q -m integration` → **2 passed**:
  - ciclo de migración desde cero, reversión, reaplicación, 17 tablas, `23505`, `23P01`, intervalos contiguos y estados excluidos;
  - flujo HTTP completo: administrador crea recursos y viaje, se rechaza un cruce, cliente se registra, compra, paga, consulta y cancela con reembolso del 90 %.
- `npm test` → **16 passed** (13 de rutas/estados + 3 de interacción: sillas, compra preseleccionada y diálogo de reembolso).
- `npm run build` → typecheck y build correctos (Vite 8.4).
- `alembic check` sobre una base recién migrada → **No new upgrade operations detected** (modelos y migración alineados).
- Verificación manual en Chromium headless sobre una base aislada: 16 capturas (1440×1000 en escritorio y 390×844 en móvil), sin errores de consola ni `pageerror`; flujo búsqueda → detalle → reserva → pago aprobado → tiquetes → diálogo de cancelación, y panel administrativo con usuario autorizado. La base de prueba se eliminó al terminar.

Las pruebas de integración requieren Docker en ejecución. Si Docker no está disponible, usa `-m "not integration"`.

---

## 10. Decisiones de arquitectura

- **SQLAlchemy asíncrono** con `asyncpg`, `AsyncSession` por petición y `Depends` de FastAPI. El estilo es consistente en todos los repositorios.
- **Alembic es la única autoridad del esquema**. La aplicación no llama `metadata.create_all` y Docker no ejecuta SQL de inicialización.
- **JWT en cabecera `Authorization: Bearer`** y almacenamiento en `localStorage`. Es una decisión inicial de scaffolding; para producción conviene evaluar cookie `httpOnly` + CSRF (la documentación del stack deja la decisión abierta).
- **UTC en base de datos** (`TIMESTAMPTZ`) y presentación en `America/Bogota` con `Intl.DateTimeFormat` en el frontend.
- **Pagos simulados** y datos de tarjeta mínimos. No se procesan pagos reales.
- **Correo pendiente**: el token de recuperación se genera y almacena como hash; en local se registra en el log del backend para poder probar el flujo.
- **Semillas de desarrollo** separadas en `scripts/seed_dev.py`, sin IDs supuestos y con fechas relativas a la ejecución.

---

## 11. Solución de problemas

- **`alembic upgrade head` falla con “Can't locate revision”**: la base apunta a una revisión antigua. Crea una base nueva (`CREATE DATABASE transporte_local_alt;` y ajusta `DATABASE_URL`) o, si aceptas perder los datos, recrea el volumen con `docker compose down -v`.
- **El puerto 5432 está ocupado**: cambia `POSTGRES_PORT` en `.env` y `DATABASE_URL`; para el frontend no cambia nada.
- **Vite 8 no arranca**: verifica `node --version`; necesita ≥ 20.19.0 o ≥ 22.12.0.
- **`/api` devuelve 404 en el frontend**: comprueba que el backend esté en `http://localhost:8003` y que `VITE_PROXY_TARGET` sea correcto.
- **Las pruebas de integración fallan al iniciar el contenedor**: confirma que Docker esté corriendo y que la imagen `postgres:18-alpine` pueda descargarse.
- **Login con las credenciales del seed falla**: ejecuta `python scripts/seed_dev.py` después de `alembic upgrade head` y usa exactamente los correos/contraseñas de la tabla de desarrollo.

---

## 12. Referencias internas

- `SPEC.md` — especificación de esta entrega.
- `Entrega2_Propuestas/documentacion_stack_proyecto_fastapi.md` — stack y decisiones del proyecto.
- `paso_1_infraestructura_git_y_base_de_datos_postgresql_18.md` — fuente del esquema relacional (secciones 5 y 6).
