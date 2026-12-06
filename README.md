# Sistema web de transporte intermunicipal

Monorepositorio con backend FastAPI, PostgreSQL/Alembic y frontend React/Vite. El alcance de esta actividad es la página 2 del **Diagrama de clases de análisis consolidado**: usuarios y control de acceso, despacho, ventas y reservas, tiquetes, pagos con tarjeta tokenizada o PSE, y cancelaciones y reembolsos.

Esta rama es una **base de implementación**, no un sistema operativo de venta de tiquetes. Hay modelos, migraciones, contratos HTTP y pantallas para el Portal Viajero y el Panel Administrador. Frontend y backend siguen en desarrollo. Las operaciones de negocio sin implementar devuelven HTTP `501` cuando la petición supera las validaciones de entrada y acceso aplicables.

- [Guía del equipo](GUIA_EQUIPO.md) · [PDF](GUIA_EQUIPO.pdf): responsabilidades y criterios de aceptación. Diego es responsable del adaptador de la pasarela; Jefferson, de la política y el proceso de cancelación y reembolso.
- [Estado de cobertura](ESTADO_CUBIERTO_Y_PENDIENTE.md) · [PDF](ESTADO_CUBIERTO_Y_PENDIENTE.pdf): qué existe en el código y qué falta implementar o verificar.
- [Guía para abrir una pull request sin fork](CONTRIBUIR_PULL_REQUEST.md): cómo trabajar en una rama del mismo repositorio y solicitar revisión.

## Revisión de cambios (CODEOWNERS)

El archivo [`CODEOWNERS`](CODEOWNERS) está en la raíz y asigna todos los archivos (`*`) a `@manchax17`. GitHub usa el archivo de la rama base de la pull request. Las solicitudes automáticas dependen de que esa rama contenga el archivo, de la configuración de GitHub y de que `@manchax17` tenga acceso de escritura. El archivo no exige aprobación por sí solo; eso se configura mediante reglas de la rama. Solicita la revisión a `@manchax17` si no aparece automáticamente.

## Estructura

- `backend/src/`: módulos `usuarios`, `despacho`, `ventas`, `pagos`, `cancelaciones` y utilidades `compartido`.
- `backend/alembic/`: historial de migraciones del esquema PostgreSQL.
- `backend/tests/`: pruebas de backend, incluidos contratos e integración con PostgreSQL.
- `frontend/src/`: pantallas, componentes, cliente API y pruebas de frontend.
- `docker-compose.yml`: PostgreSQL 18 para desarrollo local.

## Puesta en marcha local

Requisitos: Docker con Compose, Python 3.12 o posterior y Node.js 20.x desde 20.19.0, o Node.js 22.12.0 o posterior.

### Demostración rápida con 620 viajes

Con Docker local ejecutándose, prepara una vez el entorno de demostración desde la raíz (las versiones fijadas son compatibles entre sí):

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]" "fastapi==0.165.1" "opentelemetry-api==1.45.2"
```

Después, desde `backend/`, inicia todo el backend con un solo comando:

```bash
python3 scripts/demo_seed.py
```

El script usa el socket local `/var/run/docker.sock`, crea un PostgreSQL 18 descartable con puerto aleatorio solo en loopback, aplica Alembic, carga los 620 viajes de diciembre de 2026 y sirve la API en `127.0.0.1:8003`. No usa una base existente ni lee archivos `.env`. Al terminar con Ctrl+C (o SIGTERM), detiene y elimina su contenedor y sus datos; cada ejecución empieza de cero. Requiere acceso al socket local de Docker; no usa un daemon remoto. Para otra API simultánea, usa `python3 scripts/demo_seed.py --port 8004` y configura el proxy del frontend según se indica abajo. En otra terminal inicia Vite como se explica en **Frontend**. Las fechas pasadas no aparecen como viajes programados.

Las instrucciones siguientes son la alternativa manual para una base de desarrollo persistente.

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

#### Semilla operativa: diciembre de 2026

Desde `backend/`, apuntá `DATABASE_URL` y `ALEMBIC_DATABASE_URL` a la misma base PostgreSQL local y descartable de desarrollo o pruebas. El nombre debe terminar en `_dev` o `_test` (por ejemplo, `transporte_dev`); usá `ENVIRONMENT=local` o `ENVIRONMENT=test`. Aplicá las migraciones y ejecutá:

```bash
alembic upgrade head
python scripts/seed_dev.py --diciembre-2026 --confirmar-base transporte_dev
```

El modo agrega 620 viajes ficticios (20 salidas diarias), 20 buses y 30 conductores; no crea ventas ni cuentas. Busca fechas futuras de diciembre de 2026 en el frontend, por ejemplo Pamplona → Cúcuta el 15/12 si todavía no llegó ese día. La búsqueda pública muestra solo viajes programados; la semilla clasifica los que ya empezaron o terminaron según la hora de Colombia. Volver a ejecutar no duplica registros y puede actualizar el estado de los viajes propios a medida que avanza el reloj.

Las rutas activas que ya existan conservan sus tarifas y duraciones si son compatibles con el horario. Por ejemplo, la semilla anterior deja Pamplona → Cúcuta en $25.000 y 110 minutos, y Bucaramanga → Pamplona en $45.000. Las otras tarifas y duraciones son ilustrativas. El modelo no tiene terminales.

Corré el modo de diciembre sin otros procesos escribiendo en la base. Si hay un conflicto de escritura o los recursos de demostración ya se usaron para otros viajes, la carga se cancela sin dejar filas parciales. Sin opciones, `python scripts/seed_dev.py` sigue siendo la semilla anterior, que incluye las cuentas de demostración.

### Migraciones: protección de datos existentes

`0001_esquema_inicial` crea el esquema base. `0002_contratos_equipo` queda en el historial. [`0003_limpieza_diagrama`](backend/alembic/versions/0003_limpieza_diagrama.py) retira columnas históricas ajenas al alcance y vuelve a exigir el hash de contraseña de usuario. Alembic administra el esquema; Docker solo inicia PostgreSQL.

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

### Inicio de sesión opcional con Google

1. En Google Cloud (Google Auth Platform → Clientes), crea un ID de cliente OAuth de tipo **Aplicación web**. Añade `http://localhost:5173` a **Orígenes autorizados de JavaScript** (sin ruta). Usa ese mismo origen al abrir el portal. Si la app de Google está en modo de prueba, añade allí las cuentas que probarán el ingreso.
2. Configura `GOOGLE_CLIENT_ID` en el entorno **del backend** y reinícialo. Por ejemplo, en la terminal desde la que lo inicias: `export GOOGLE_CLIENT_ID='<id-de-cliente-web>.apps.googleusercontent.com'`. El ID de cliente es público; no se necesita un secreto de cliente ni una variable adicional en el frontend.
3. Abre `/ingresar`. El frontend consulta el desafío mediante `/api` en el mismo origen del portal (el proxy de Vite en local) y carga el botón oficial de Google solo si el backend está configurado. Sin `GOOGLE_CLIENT_ID`, permanece disponible el ingreso por correo y contraseña. En un despliegue, registra el origen HTTPS del portal en Google Cloud y sirve `/api` desde ese mismo origen.

Una identidad de Google nueva puede crear una cuenta de cliente que solo ingresa con Google, sin contraseña local. El sistema no vincula cuentas automáticamente por coincidencia de correo ni concede roles administrativos desde Google. El frontend conserva la sesión emitida por la aplicación, no la credencial de Google.

Las pruebas de frontend simulan Google Identity Services y las respuestas de la API; no comprueban el origen autorizado, la cookie real del desafío ni un inicio de sesión con una cuenta real. Esa comprobación requiere un cliente web autorizado y una prueba manual con el backend integrado.

## API: contratos disponibles y lógica pendiente

Con el prefijo predeterminado `/api`, `GET /salud` comprueba la conexión a PostgreSQL. `POST /usuarios/ingresar` inicia sesión con correo y contraseña, y `GET /usuarios/yo` consulta el usuario autenticado. El acceso opcional con Google usa el desafío y el ingreso descritos arriba. Para las operaciones pendientes, Swagger describe el contrato esperado, no un resultado ya implementado:

| Dominio | Ejemplos de rutas de negocio pendientes, relativas a `/api` |
|---|---|
| Usuarios | `POST /usuarios/recuperar` y `/usuarios/restablecer`. |
| Despacho | `GET /ciudades`, `/rutas`, `/buses`, `/conductores`, `/viajes` y `/viajes/{viaje_id}`. También están pendientes el catálogo y la programación administrativa, incluido `PATCH /admin/viajes/{viaje_id}/estado`. |
| Ventas | `POST /compras`; `GET /compras/{compra_id}` y `/mis-tiquetes`. |
| Pagos | `POST /pagos/simulado` y `GET /pagos/{compra_id}`. La primera ruta es un contrato de simulación pendiente, no una pasarela que procese pagos. |
| Cancelaciones | `GET /cancelaciones/cotizacion/{tiquete_id}` y `POST /cancelaciones/{tiquete_id}`. |

Las **reglas pendientes** incluyen un máximo de cinco intentos de acceso y sesiones de 30 minutos; compras de uno a cinco pasajeros y reservas de diez minutos; límite de espera de 30 segundos en la pasarela; y reembolsos del 90 % con más de 24 h de anticipación, 50 % en la franja de 2 a 24 h y 0 % con menos de 2 h. La guía separa estos requisitos y sus pruebas de lo que el código ya ofrece.

## Verificación pendiente

Estos son los comandos previstos, no resultados de aceptación de la versión actual:

- En `backend/`: `pytest -q`. La integración con PostgreSQL requiere Docker; para ejecutar solo pruebas sin esa integración, usa `pytest -q -m "not integration"`.
- En `frontend/`: `npm test` y `npm run build`.

Queda por verificar la migración con bases aisladas, los componentes del portal y del panel que aún no tienen pruebas y los recorridos de extremo a extremo con la API integrada. Una pantalla con respuestas simuladas, un `501` esperado o una respuesta saludable de `/api/salud` no acredita que el negocio funcione.
