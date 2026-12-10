# Sistema web de transporte intermunicipal

Monorepositorio con backend FastAPI, PostgreSQL/Alembic y frontend React/Vite. El alcance de esta actividad es la página 2 del **Diagrama de clases de análisis consolidado**: usuarios y control de acceso, despacho, ventas y reservas, tiquetes, pagos con tarjeta tokenizada o PSE, y cancelaciones y reembolsos.

Esta rama es una **base de implementación**, no un sistema operativo de venta de tiquetes. Hay modelos, migraciones, contratos HTTP y pantallas para el Portal Viajero y el Panel Administrador. Frontend y backend siguen en desarrollo. Las operaciones de negocio sin implementar devuelven HTTP `501` cuando la petición supera las validaciones de entrada y acceso aplicables.

- [Guía del equipo](GUIA_EQUIPO.md) · [PDF](GUIA_EQUIPO.pdf): responsabilidades por rol y criterios de aceptación de cada dominio.
- [Estado de cobertura](ESTADO_CUBIERTO_Y_PENDIENTE.md) · [PDF](ESTADO_CUBIERTO_Y_PENDIENTE.pdf): qué existe en el código y qué falta implementar o verificar.
- [Guía para abrir una pull request sin fork](CONTRIBUIR_PULL_REQUEST.md): cómo trabajar en una rama del mismo repositorio y solicitar revisión.

## Revisión de cambios

El archivo [`CODEOWNERS`](CODEOWNERS) de la raíz define quién revisa las modificaciones, y GitHub lo toma de la rama base de cada pull request. Que la solicitud de revisión aparezca sola depende de la configuración del repositorio y de que la persona revisora tenga acceso de escritura; el archivo por sí solo no exige aprobación, eso se configura con reglas de rama. El flujo para proponer cambios está en [CONTRIBUIR_PULL_REQUEST.md](CONTRIBUIR_PULL_REQUEST.md).

## Estructura

- `backend/src/`: módulos `usuarios`, `despacho`, `ventas`, `pagos`, `cancelaciones` y utilidades `compartido`.
- `backend/alembic/`: historial de migraciones del esquema PostgreSQL.
- `backend/tests/`: pruebas de backend, incluidos contratos e integración con PostgreSQL.
- `frontend/src/`: pantallas, componentes, cliente API y pruebas de frontend.
- `docker-compose.yml`: PostgreSQL 18 para desarrollo local y un servicio opcional `backend` (perfil `api`).
- [`compose.seed-demo.yml`](compose.seed-demo.yml): PostgreSQL 18 aislado y API opcional para [la demo académica A–P](docs/seed-demo.md), sin usar la base ni el `.env` de desarrollo.
- `backend/scripts/`: lanzadores y semillas descritos en **Scripts**.

## Experimentación de IA

Esta rama no activa IA en el portal. Para reproducir el trabajo local, empezá por el [plan técnico](docs/ai/plan.md), los [datasets v1](docs/ai/datasets.md) y el [benchmark de Ollama](docs/ai/benchmark.md). El [piloto](docs/ai/piloto.md) y la [línea base de 600 consultas](docs/ai/linea-base.md) registran los resultados reales. El prototipo de sólo lectura vive aparte en `feat/ai-web-prototype`; consultá su [verificación](docs/ai/verificacion-prototipo.md) antes de abrirlo.

## Scripts

Para `seed_prod.py` y `seed_escenarios.py`, seguí la [guía de la demo aislada y del bootstrap mínimo](docs/seed-demo.md). No los ejecutes con la configuración de la semilla anterior.

Los scripts de esta tabla se ejecutan desde `backend/` con el entorno virtual ya creado.

| Script | Para qué sirve | Lee `.env` | Base de datos |
|---|---|---|---|
| `python3 scripts/demo_seed.py` | Demostración completa: PostgreSQL descartable, migraciones, 620 viajes de diciembre, Google opcional y API en `127.0.0.1:8003`. | Solo `GOOGLE_CLIENT_ID` del `.env` de la raíz, si no está en la terminal | Contenedor propio, borrado al salir |
| `python3 scripts/seed_dev.py` | Semilla anterior: ciudades, rutas, buses, conductores, viajes y cuentas de demostración definidas en el propio script. | Sí | La de `DATABASE_URL` |
| `python3 scripts/seed_dev.py --diciembre-2026 --confirmar-base <base>` | Agrega 620 viajes ficticios de diciembre de 2026; exige que el nombre termine en `_dev` o `_test`. | Sí | La de `DATABASE_URL` |

Del lado del frontend, en `frontend/`: `npm run dev` (portal en <http://localhost:5173>), `npm test`, `npm run build` y `npm run typecheck`.

## Puesta en marcha local

Requisitos: Docker con Compose, Python 3.12 o posterior y Node.js 20.x desde 20.19.0, o Node.js 22.12.0 o posterior.

### Elegí un camino

| Querés… | Usá | Dónde seguir |
|---|---|---|
| Preparar **escenarios A–P** con PostgreSQL 18 aislado | `compose.seed-demo.yml`, con un proyecto y secretos propios | [Demo académica A–P](docs/seed-demo.md) |
| Probar **Google y los 620 viajes juntos**, sin tocar tu base | `python3 scripts/demo_seed.py` desde `backend/` + `npm run dev` desde `frontend/` | **Demostración rápida con Google y 620 viajes** |
| Conservar los datos al reiniciar y administrar las migraciones | PostgreSQL de Compose y el backend manual | **PostgreSQL 18** y **Backend** |

No mezcles dos backends en el puerto `8003`.

### Demostración rápida con Google y 620 viajes

Con Docker local ejecutándose, prepara una vez el entorno de demostración desde la raíz (las versiones fijadas son compatibles entre sí):

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]" "fastapi==0.165.1" "opentelemetry-api==1.45.2"
```

1. Registra el origen `http://localhost:5173` en tu cliente web de Google Cloud como se explica en **Inicio de sesión opcional con Google**. Guarda su ID público en `GOOGLE_CLIENT_ID` en el `.env` de la **raíz del repositorio**. Si la variable ya está exportada en la terminal, prevalece sobre el archivo; si está exportada vacía, desactiva Google. El lanzador no ejecuta el archivo ni expande sus variables. No usa ningún otro valor de ese archivo (ni las URL de base de datos ni el secreto JWT).
2. Desde `backend/`, levanta la API con los viajes:

   ```bash
   python3 scripts/demo_seed.py
   ```

3. En otra terminal inicia Vite como se explica en **Frontend** y abre <http://localhost:5173/ingresar> (no `127.0.0.1`). Si falta el ID, está vacío, tiene un formato inválido o no se puede leer la configuración, el lanzador indica el motivo sin mostrar valores. La demo sigue disponible con correo y contraseña.

Los **620 viajes** son salidas ficticias de bus de diciembre de 2026, no cuentas de usuario. No hace falta cargar otra semilla para probarlos. Puedes crear una cuenta para iniciar sesión y buscar fechas de diciembre que aún no hayan pasado: las salidas pasadas no aparecen como viajes programados.

El lanzador requiere acceso al socket local `/var/run/docker.sock`; crea su propio PostgreSQL 18 en loopback, aplica las migraciones y arranca la API en `127.0.0.1:8003`. Es **descartable**: al terminar con Ctrl+C (o SIGTERM), elimina el contenedor y sus datos, incluidas las cuentas creadas durante esa ejecución. No toca tu base existente. Si necesitas otra API simultánea, usa `python3 scripts/demo_seed.py --port 8004` y ajusta el proxy del frontend.

Las instrucciones siguientes son la alternativa manual: una base **persistente** conserva sus datos al reiniciar. No necesitas crear una base terminada en `_dev` ni cambiar las URL del `.env` para usar la demo descartable.

### PostgreSQL 18

En la raíz, **solo si aún no existe un `.env` local**, crea uno a partir de la plantilla versionada:

```bash
cp env.template .env
```

Si la plantilla no está en tu copia, crea el `.env` a mano con estas variables y **valores propios, nunca compartidos**:

```dotenv
POSTGRES_DB=transporte_db
POSTGRES_USER=transporte_user
POSTGRES_PASSWORD=<elige-una-contraseña-local>
POSTGRES_PORT=5432
DATABASE_URL=postgresql+asyncpg://transporte_user:<la-misma-contraseña>@localhost:5432/transporte_db
ALEMBIC_DATABASE_URL=postgresql+psycopg://transporte_user:<la-misma-contraseña>@localhost:5432/transporte_db
JWT_SECRET=<genera-un-secreto-largo-y-aleatorio>
JWT_EXPIRATION_MINUTES=30
RESERVATION_MINUTES=10
APP_TIMEZONE=America/Bogota
```

Usa la misma contraseña de PostgreSQL en la configuración del contenedor y en la URL del backend. No subas archivos `.env` ni credenciales a Git: el `.gitignore` excluye todas las variantes `**/.env` y `**/.env.*`.

Inicia PostgreSQL y consulta su estado:

```bash
docker compose up -d postgres
docker compose ps postgres
```

Espera a que el servicio figure como `healthy` antes de iniciar el backend. Si el puerto `5432` está ocupado, ajusta `POSTGRES_PORT` y el puerto de `DATABASE_URL` para el backend ejecutado fuera de Docker.

### Backend

Desde la raíz, en una terminal:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

**Antes de migrar una base existente**, lee la siguiente sección. En una base local de desarrollo vacía, aplica el historial y arranca la API:

```bash
alembic upgrade head
alembic current
uvicorn main:app --app-dir src --reload --port 8003
```

#### Backend opcional en Docker Compose

`docker compose up -d postgres` sigue levantando solo la base. Si preferís ejecutar la API en un contenedor junto a ella, usá el perfil `api`. Compose lee el `.env` de la raíz, así que la contraseña de PostgreSQL y el `GOOGLE_CLIENT_ID` público salen de ahí: cada integrante usa los suyos y no hace falta otra configuración. No se usan `VITE_GOOGLE_CLIENT_ID` ni el secreto de cliente de Google.

```bash
docker compose --profile api up -d --build backend
```

La API queda en <http://127.0.0.1:8003>, solo en loopback, y Vite sigue ejecutándose fuera de Compose como se indica en **Frontend**. El contenedor no aplica migraciones al arrancar: sobre una base de desarrollo **vacía**, aplicalas una vez con `docker compose --profile api run --rm backend alembic upgrade head`. Sobre una base que ya tiene datos, revisá y respaldá primero. La demo descartable de `scripts/demo_seed.py` es una alternativa separada; no uses ambas con el puerto 8003 a la vez.

#### Semilla operativa: diciembre de 2026

Desde `backend/`, apuntá `DATABASE_URL` y `ALEMBIC_DATABASE_URL` a la misma base PostgreSQL local y descartable de desarrollo o pruebas. El nombre debe terminar en `_dev` o `_test` (por ejemplo, `transporte_dev`); usá `ENVIRONMENT=local` o `ENVIRONMENT=test`. Aplicá las migraciones y ejecutá:

```bash
alembic upgrade head
python scripts/seed_dev.py --diciembre-2026 --confirmar-base transporte_dev
```

El guard es estricto: con una base llamada `transporte_db` el comando responde `se requiere PostgreSQL local de desarrollo/pruebas y confirmar su nombre (_dev o _test)`. No es un fallo: es la protección que impide cargar datos ficticios en una base que no está marcada como descartable. Si tu `.env` usa `transporte_db` y querés esta semilla, creá una base aparte y apuntá ahí.

Esta orden corre `createdb` dentro del contenedor, donde `POSTGRES_USER` sí existe (en tu shell no está definido, y por eso `-U "$POSTGRES_USER"` falla con `role "root" does not exist`):

```bash
docker compose exec postgres sh -c 'createdb -U "$POSTGRES_USER" transporte_dev'
```

Después cambiá `DATABASE_URL` y `ALEMBIC_DATABASE_URL` en el `.env` de la raíz para que terminen en `/transporte_dev`, reiniciá el backend y cargá la semilla desde `backend/`:

```bash
docker compose up -d backend
cd backend
alembic upgrade head
python scripts/seed_dev.py --diciembre-2026 --confirmar-base transporte_dev
cd ..
```

Ninguno de esos pasos es necesario para probar el ingreso.

El ingreso con correo o con Google **no necesita** esta semilla: solo requiere el esquema migrado y, si querés una cuenta de prueba, `python scripts/seed_dev.py` sin opciones.

El modo agrega 620 viajes ficticios (20 salidas diarias), 20 buses y 30 conductores; no crea ventas ni cuentas. Busca fechas futuras de diciembre de 2026 en el frontend, por ejemplo Pamplona → Cúcuta el 15/12 si todavía no llegó ese día. La búsqueda pública muestra solo viajes programados; la semilla clasifica los que ya empezaron o terminaron según la hora de Colombia. Volver a ejecutar no duplica registros y puede actualizar el estado de los viajes propios a medida que avanza el reloj.

Las rutas activas que ya existan conservan sus tarifas y duraciones si son compatibles con el horario. Por ejemplo, la semilla anterior deja Pamplona → Cúcuta en $25.000 y 110 minutos, y Bucaramanga → Pamplona en $45.000. Las otras tarifas y duraciones son ilustrativas. El modelo no tiene terminales.

Corré el modo de diciembre sin otros procesos escribiendo en la base. Si hay un conflicto de escritura o los recursos de demostración ya se usaron para otros viajes, la carga se cancela sin dejar filas parciales. Sin opciones, `python scripts/seed_dev.py` sigue siendo la semilla anterior, que incluye las cuentas de demostración.

### Migraciones: protección de datos existentes

`0001_esquema_inicial` crea el esquema base. `0002_contratos_equipo` queda en el historial. [`0003_limpieza_diagrama`](backend/alembic/versions/0003_limpieza_diagrama.py) retira columnas históricas ajenas al alcance y vuelve a exigir el hash de contraseña de usuario. Alembic administra el esquema; Docker solo inicia PostgreSQL y, si usás el perfil `api`, el backend sin ejecutar migraciones.

La revisión `0003` requiere aislamiento `READ COMMITTED` y toma bloqueos exclusivos sobre seis tablas antes de comprobar los datos. Si detecta valores no nulos en campos que va a retirar y cuyas guardas exigen `NULL`, u otros datos incompatibles, **interrumpe la migración antes de modificar el esquema**, sin descartar los datos existentes. Consulta el archivo de la migración para ver los campos y las guardas exactas.

Si se detiene, conserva y respalda la base, y revisa con el equipo cómo tratar los datos heredados. Para desarrollo puedes usar otra base vacía sin tocar la anterior.

### Frontend

Desde la raíz, en otra terminal:

```bash
cd frontend
npm install
npm run dev
```

- Portal y panel: <http://localhost:5173>.
- API y contratos OpenAPI: <http://localhost:8003/docs>.
- Salud de la API y de PostgreSQL: <http://localhost:8003/api/salud>.

El proxy de Vite dirige `/api` al backend local. Si cambias su puerto, ajusta `VITE_PROXY_TARGET` y, si corresponde, `VITE_API_DOCS_URL`; usa `VITE_API_URL=/api` para seguir pasando por el proxy.

### Correo opcional de recuperación

El envío viene apagado (`SMTP_ENABLED=false`). Para activarlo solo en una prueba con datos ficticios y un capturador local, sigue la [guía de SMTP y recuperación](docs/smtp-recovery.md). La guía separa la prueba local de la preparación de un futuro despliegue con Amazon SES.

### Inicio de sesión opcional con Google

1. En Google Cloud (Google Auth Platform → Clientes), crea un ID de cliente OAuth de tipo **Aplicación web**. Añade `http://localhost:5173` a **Orígenes autorizados de JavaScript** (sin ruta). Usa ese mismo origen al abrir el portal. Si la app de Google está en modo de prueba, añade allí las cuentas que probarán el ingreso.
2. Define `GOOGLE_CLIENT_ID` con ese ID público en el `.env` de la raíz y reinicia el backend. Para cargar los 620 viajes a la vez, sigue **Demostración rápida con Google y 620 viajes**. No se necesita un secreto de cliente ni una variable adicional en el frontend.
3. Abre <http://localhost:5173/ingresar> (con ese host exacto: `127.0.0.1` es otro origen y Google lo rechaza). El frontend consulta el desafío mediante `/api` en el mismo origen del portal (el proxy de Vite en local) y carga el botón oficial con el logo de Google cuando el backend está configurado. Sin `GOOGLE_CLIENT_ID`, el botón de Google se ve deshabilitado con un aviso y el ingreso por correo y contraseña sigue disponible. En un despliegue, registra el origen HTTPS del portal en Google Cloud y sirve `/api` desde ese mismo origen.

Una identidad de Google nueva puede crear una cuenta de cliente que solo ingresa con Google, sin contraseña local. El sistema no vincula cuentas automáticamente por coincidencia de correo ni concede roles administrativos desde Google. El frontend conserva la sesión emitida por la aplicación, no la credencial de Google.

Las pruebas de frontend simulan Google Identity Services y las respuestas de la API; no comprueban el origen autorizado, la cookie real del desafío ni un inicio de sesión con una cuenta real. Esa comprobación requiere un cliente web autorizado y una prueba manual con el backend integrado.

## API

El prefijo predeterminado es `/api` y la referencia vigente de cada contrato es Swagger en <http://localhost:8003/docs>.

- `GET /salud` comprueba la conexión con PostgreSQL.
- `POST /usuarios/registro`, `POST /usuarios/ingresar` y `GET /usuarios/yo` cubren el alta y la sesión con correo y contraseña.
- `POST /usuarios/recuperar` devuelve un `202` genérico para solicitudes válidas; no confirma que se haya enviado un correo. Con SMTP habilitado, las cuentas aptas pueden recibir un enlace de un solo uso que vence en 30 minutos. `POST /usuarios/restablecer` consume el token; no se imprime en los logs.
- El ingreso con Google usa `GET /usuarios/google/desafio` y `POST /usuarios/google/ingresar`.
- Catálogo, programación de viajes, ventas, pagos simulados y cancelaciones tienen sus propias rutas; las que aún no están implementadas responden `501` con `{"code": "pendiente"}`.

Usá esa respuesta `501` como señal: si una ruta la devuelve, el contrato existe pero la lógica todavía no está. Un `200` de `/api/salud` solo acredita que la API y la base responden.

### Disponibilidad, precio y compra

- **Portal:** la búsqueda pública lista solo viajes programados que todavía no salieron y tienen al menos una silla libre. La fecha se interpreta en `America/Bogota`. Un enlace directo puede mostrar un viaje que ya no admite compras; en ese caso no permite avanzar.
- **Administración:** el listado conserva todos los viajes. El manifiesto muestra datos ficticios de ejemplo: no acredita quién compró ni sirve para medir ocupación real.
- **Precio:** `tarifa_base` es la tarifa vigente de la ruta por pasajero, serializada como string decimal. La interfaz muestra el estimado en COP; el servidor calcula el total de la compra y no lo toma del frontend.
- **Sillas:** la disponibilidad es una instantánea, no una garantía. Si otra operación toma la silla antes de crear la compra, la API responde `409` y la pantalla vuelve a consultar el mapa del viaje.

## Pruebas

Desde `backend/`:

```bash
.venv/bin/python -m pytest -q -m "not integration"   # unitarias y de contrato
.venv/bin/python -m pytest -q                        # incluye integración con Docker
.venv/bin/python -m pytest -q tests/test_trip_availability_postgres.py  # disponibilidad y concurrencia
```

Desde `frontend/`:

```bash
npm test        # vitest
npm run build   # tsc --noEmit && vite build
```

Las pruebas marcadas `integration` levantan su propio PostgreSQL 18 con testcontainers y no tocan tu base de desarrollo. La suite de frontend simula la API y Google Identity Services.

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `503` con `google_no_configurado` en `/api/usuarios/google/desafio` | El backend no recibió `GOOGLE_CLIENT_ID`. Revisa el `.env` de la raíz y reinicia. En la demo, lee el aviso de la terminal y verifica que no haya una variable exportada vacía o inválida que prevalezca sobre el archivo. |
| El botón de Google aparece deshabilitado | Mismo caso anterior. El ingreso por correo y contraseña sigue disponible. |
| `401 Credenciales inválidas` al ingresar | Correo o contraseña incorrectos, o cuenta inexistente. Una cuenta inactiva responde `403`. |
| `423` al ingresar | Cinco intentos fallidos seguidos bloquean la cuenta 15 minutos. El bloqueo vive en memoria del proceso. |
| `501` con `code: pendiente` | Esa operación todavía no está implementada. |
| `502` en la API | Vite no alcanza al backend: verificá que escuche en `8003` y que `VITE_PROXY_TARGET` coincida. |
| `address already in use` en `8003` | La demo y el backend de Compose no pueden usar el mismo puerto a la vez. Frená uno de los dos. |
| Las cuentas desaparecen al reiniciar | La demo usa una base descartable. Para datos persistentes usá el PostgreSQL de Compose y las migraciones explícitas. |

## Alcance

Este repositorio es una base de implementación académica, no un sistema de venta operativo: los pagos son simulados, no hay pasarela real y esta integración de correo no incluye un despliegue productivo. Existe una integración **local y apagada por defecto** con el Widget de Wompi en modo Sandbox: no ejecuta cobros reales ni devoluciones automáticas y no sustituye al simulador. Su alcance, variables y límites están en la [guía de Wompi](docs/wompi-integration.md). Las reglas de negocio pendientes (límites de compra, reservas de diez minutos, política de reembolso y espera máxima de la pasarela) están descritas en la [guía del equipo](GUIA_EQUIPO.md).
