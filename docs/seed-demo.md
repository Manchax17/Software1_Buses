# Prepará la demo académica A–P en una base aislada

Usá [`compose.seed-demo.yml`](../compose.seed-demo.yml) con Docker local y un proyecto nuevo. Solo se escribe en `transporte_demo`, un PostgreSQL 18 sin puerto publicado y con un volumen propio del proyecto. No uses la base de desarrollo, `.env.prod`, Compose de AWS ni datos reales. Esta guía no despliega ni publica nada.

## Camino rápido

Necesitás Bash, Python 3 y Docker con Compose. Ejecutá desde la raíz del repositorio en una terminal nueva con el contexto local `default` (socket local); no apuntes a un daemon remoto. Conservá la terminal para mantener el proyecto y el ancla de la demo.

### 1. Generá secretos y migrá con la API apagada

```bash
demo_dir=$(mktemp -d /tmp/transporte-seed-demo.XXXXXXXX) || exit 1
demo_project="seed-demo-$(basename "$demo_dir" | tr '[:upper:]' '[:lower:]' | tr '.' '-')"
(
  umask 077
  python3 - <<'PY' > "$demo_dir/compose.env"
from secrets import token_hex
print(f"SEED_DEMO_DB_PASSWORD={token_hex(32)}")
print(f"SEED_DEMO_JWT_SECRET={token_hex(32)}")
PY
) || exit 1
demo() {
  env -i PATH="$PATH" HOME="$HOME" docker --context default compose \
    -f compose.seed-demo.yml -p "$demo_project" --env-file "$demo_dir/compose.env" "$@"
}
demo config --quiet &&
  demo up -d --wait postgres &&
  demo build backend &&
  demo run --rm --no-deps backend alembic upgrade head
```

Continuá solo si los comandos terminaron bien. `--env-file` interpola solo este Compose; no monta el archivo ni carga el `.env` del repo. Compose rechaza el secreto de PostgreSQL o JWT ausente o vacío. La contraseña de PostgreSQL es hexadecimal para poder incluirla en la URL sin escapar caracteres. No muestres el Compose resuelto ni inspecciones o compartas el entorno del contenedor: contienen secretos.

### 2. Cargá calendario, administrador y lote

La API aún no debe estar levantada. `SCHEDULER_ENABLED=false` se mantiene incluso al iniciar la API. Si retomás una demo en marcha, ejecutá primero `demo --profile api stop backend` y cerrá cualquier otro escritor de esa base; no prepares datos con tráfico o migraciones simultáneas.

```bash
read -r -p 'Correo sintético del administrador (dominio example.com): ' demo_admin
demo run --rm --no-deps backend python scripts/seed_prod.py \
  --modo academico --confirmar-base transporte_demo \
  --fecha-inicio "$(TZ=America/Bogota date +%F)" --dias 31 \
  --nombre-admin 'Administración Demo' --correo-admin "$demo_admin"
```

Elegí y confirmá la contraseña del administrador cuando se solicite, sin eco. Es una cuenta distinta de las dos cuentas de compra del lote. El calendario académico no crea clientes; incluye ida y vuelta entre Pamplona y Cúcuta, Bucaramanga, Málaga, Chinácota y Bogotá. Conserva las rutas compatibles y no recalcula horarios registrados ni reactiva viajes cancelados. Se almacena en UTC y se programa en `America/Bogota`. 31 días dan 620 salidas, **no** 620 salidas a la venta: las pasadas o sin disponibilidad no aparecen como comprables. Para diciembre de 2026 usá `--fecha-inicio 2026-12-01 --dias 31` mientras la ventana no haya pasado.

```bash
(
  umask 077
  set -o noclobber
  python3 -c 'from secrets import token_hex; print(token_hex(24))' > "$demo_dir/lote.secreto"
) || exit 1
lote="clase-$(TZ=America/Bogota date +%Y%m%d%H%M%S)"
ancla=$(TZ=America/Bogota date +%FT%H:%M)
escenarios() {
  demo run --rm --no-deps -T backend python scripts/seed_escenarios.py \
    --confirmar-base transporte_demo --confirmar-demo-academica \
    --lote "$lote" --fecha-demo "$ancla" "$@"
}
(
  umask 077
  set -o noclobber
  escenarios --password-stdin < "$demo_dir/lote.secreto" > "$demo_dir/manifiesto.json"
)
```

Abrí `manifiesto.json` **solo si el comando termina con éxito**. Es la guía local del profesor, sin secretos: incluye el lote y ancla, las cuentas demo (`base` y `p`), ruta, horarios, IDs de viaje, compra y tiquete, ocupación, tarifa, importes de reembolso, vencimientos temporales y acciones. Usá la clave de `lote.secreto` solo para ingresar con esas dos cuentas; distribuila por un canal seguro si es necesario. No la copies al manifiesto ni la pegues en comandos, chat o repositorio.

### 3. Abrí la API y comprobá la demo

```bash
demo up -d backend
```

Abrí [Swagger](http://127.0.0.1:8003/docs) y [la comprobación de salud](http://127.0.0.1:8003/api/salud). Solo la API se publica, en `127.0.0.1:8003`; si ese puerto está ocupado, elegí otro agregando `SEED_DEMO_API_PORT` al archivo temporal `compose.env` antes de iniciar la API y ajustá las URL. Si usás Vite, apuntá `VITE_PROXY_TARGET` a ese origen local. No compartas la API por Internet ni uses pasarela, SMTP u OAuth reales.

**Qué abrir:** el JSON del lote para obtener IDs; Swagger o el Portal Viajero y el Panel Administrador para comprobar el estado actual. En el Panel, el **Manifiesto de pasajeros** sigue mostrando datos de ejemplo; no lee este JSON ni acredita pasajeros, ventas u ocupación real. Comprobá los datos sembrados con los endpoints de viajes, compras, pagos y tiquetes afectados.

## Guion del profesor

| Casos | Qué comprobar                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ----- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A–D   | Misma fecha y ruta, buses distintos de 20 sillas. En A quedan 20 libres; en B, 12 después de compras **5+3**; en C, 2 después de **5+5+5+3**; en D, 0 después de **5+5+5+5**, así que no figura en la búsqueda pública. Compará `GET /api/viajes` con `GET /api/viajes/{id_viaje}` y el listado admin.                                                                                                                                                                |
| E     | Mismo bus que D en otro viaje sin cruce: las 20 sillas siguen libres.                                                                                                                                                                                                                                                                                                                                                                                                 |
| F–H   | F se crea aparte, con una silla reservada y no vendida. En G la reserva histórica ya venció: el mapa muestra la silla libre; al consultar la compra como `base` debe pasar a `EXPIRADA` y se puede reservar de nuevo. H tiene un pago rechazado simulado y no emitió tiquete.                                                                                                                                                                                         |
| I–K   | Permanecen vendidos hasta la prueba en vivo. Verificá `cotizacion.vigente`, `desde` y `hasta` en el JSON; usá `GET /api/cancelaciones/cotizacion/{tiquete_id}` como `base` antes de cancelar. Desde el ancla, I sale a +48 h (90 %), J a +8 h (50 %) y K a +90 min (0 %). Probá **K primero**: al salir el bus pierde su ventana. Cancelá con `POST /api/cancelaciones/{tiquete_id}`, comprobá silla libre y reembolso en I/J, y que no haya reembolso positivo en K. |
| L–N   | L es un tiquete distinto, ya cancelado: silla libre y sin segundo reembolso. M está cancelado y N finalizado; no aparecen en la búsqueda pública pero sí en administración.                                                                                                                                                                                                                                                                                           |
| O     | Solo acción. Como administrador, intentá dos `POST /api/admin/viajes` con ruta y horario de A y las parejas `cruce_bus` y `cruce_conductor` del JSON, por separado. Esperá `409` en ambos, sin viaje inválido insertado.                                                                                                                                                                                                                                              |
| P     | Solo acción. En dos sesiones (`base` y `p`), intentá en paralelo reservar la misma silla de A indicada por `id_silla`. Pagá de forma simulada la compra que ganó, intentá recomprar, cancelá ese tiquete y volvé a comprar. Esperá como máximo una venta vigente, sin bloqueo mutuo. Hacelo después de comprobar A.                                                                                                                                                   |

La tarifa es la tarifa vigente de Pamplona → Cúcuta, no un monto fijo de $50.000: compará `tarifa` del escenario y `tarifa_base` de la ruta. Los grupos de compra no cambian la tarifa por persona. El backend calcula los totales y los reembolsos a partir del precio del tiquete; no copies un importe de otro lote.

**Activá F al momento de mostrarla.** Con el lote base intacto y antes de modificarlo con las acciones de arriba, detené la API y ejecutá:

```bash
demo --profile api stop backend && (
  umask 077
  set -o noclobber
  escenarios --activar-f > "$demo_dir/manifiesto-f.json"
)
```

Si terminó bien, reiniciá con `demo up -d backend`, abrí `manifiesto-f.json` y consultá esa silla antes de `expira_en`. La reserva dura **10 minutos** desde su creación y no se renueva. No dejes el sistema esperando ni cambies el reloj: G ya permite comprobar la expiración. Para otra F elegí un lote nuevo con ancla vigente.

## Referencia de los comandos

- **`seed_prod.py`**: `--modo academico --confirmar-base transporte_demo --fecha-inicio AAAA-MM-DD [--dias N]`. La fecha es obligatoria y `--dias` es positivo (31 por defecto). Podés agregar `--nombre-admin` y `--correo-admin` juntos. El calendario rechaza una ventana ya pasada; la misma ventana no duplica viajes y una extensión debe respetar la rotación registrada. `--modo minimo` se describe abajo y `--modo demo-desplegada` en la sección anterior.
- **`seed_escenarios.py`**: `--confirmar-base transporte_demo --confirmar-demo-academica --lote ID --fecha-demo AAAA-MM-DD[THH:MM]`. El ID admite 1–24 letras ASCII, dígitos, guiones o guiones bajos. La hora omitida es 12:00 en Colombia. Para crear el lote o activar F, la hora real debe estar **después de ancla −30 min y antes de ancla +90 min**. Conservá el mismo ID y ancla en las reejecuciones; si se detecta deriva por interacción, elegí otro lote con recursos propios. No se restauran ni se borran datos previos.
- **`--dry-run`** (ambos): valida destino y datos y muestra el plan sin escribir ni pedir contraseña. En escenarios emite JSON de planificación, no prueba que existan los IDs ni es compatible con `--manifiesto`.
- **`--password-stdin`** (ambos): lee una sola línea de una entrada no interactiva cuando hay una cuenta que crear. En Compose usá `-T` y redirección desde un archivo protegido. La alternativa es la captura interactiva con confirmación. Mínimo 16 caracteres y máximo 72 bytes UTF-8; nunca pases la clave como argumento, variable de entorno o valor por defecto. La reejecución de un lote no cambia su contraseña.
- **`--manifiesto RUTA`** (escenarios): escribe un JSON nuevo y no sobrescribe. En el camino rápido guardamos stdout en el host para no montar directorios en el contenedor. Si usás `--manifiesto` dentro de Docker, necesitás un directorio de salida dedicado, accesible para UID 10001; no apuntes a archivos de configuración. Tras un fallo, no abras el archivo como evidencia. Una interrupción abrupta puede dejar un archivo no confirmado; con la API apagada, repetí el mismo lote y ancla con otra ruta y verificá el código de salida antes de usarlo. Nunca confíes en un JSON vacío o residual tras un error.

Ambos comandos requieren Alembic al día y coincidencia del nombre confirmado con la URL efectiva y `SELECT current_database()`. Las guardas rechazan destinos incorrectos y la semilla de escenarios rechaza datos incompatibles o ajenos; los errores transaccionales revierten los cambios, no justifican limpiar una base existente.

### Bootstrap mínimo operativo (referencia, no se ejecuta en la demo)

`seed_prod.py --modo minimo --confirmar-base NOMBRE` necesita `SEED_DB_MODE=operativa`, la URL PostgreSQL y `ENVIRONMENT` explícitos, `SEED_DB_HOST` y `SEED_DB_NAME` coincidentes y scheduler apagado. **No admite `transporte_demo`**. Indicá `--nombre-admin` y `--correo-admin` juntos, `--catalogo ARCHIVO` o ambos. El nombre se recorta y debe tener de 2 a 120 caracteres imprimibles; el correo debe ser válido, de hasta 180 caracteres, y se normaliza a minúsculas. Si ya hay un administrador local activo compatible con ese correo, conserva su nombre y contraseña. Si pertenece a un cliente, una cuenta inactiva o una cuenta de Google incompatible, aborta: no promueve cuentas ni crea clientes.

El catálogo se lee de un JSON UTF-8 con un único campo `rutas`. Ejemplo de forma, sin personas ni credenciales:

```json
{
  "rutas": [
    {
      "origen": "Pamplona",
      "destino": "Cúcuta",
      "distancia_km": "75.00",
      "duracion_estimada_min": 120,
      "tarifa_base": "30000.00"
    }
  ]
}
```

Cada fila tiene exactamente esos cinco campos. Ciudades distintas, imprimibles y de 2 a 100 caracteres tras recortar; cada par dirigido debe ser único. Distancia y tarifa son decimales positivos de hasta 2 decimales y un máximo total de 8 y 12 dígitos, respectivamente. Duración: entero positivo de hasta 2.147.483.647 minutos. Se rechazan claves JSON repetidas y rutas inactivas; las rutas activas existentes se reutilizan informando discrepancias, sin sobrescribirlas. El archivo no debe contener cuentas, claves ni datos de pasajeros.

## Demostración desplegada (datos ficticios en AWS)

Esta modalidad carga **solo** el calendario operativo ficticio en una instalación ya desplegada, para poder probar compras con Wompi Sandbox en un servidor público. No crea usuarios, clientes, compras, pagos, tiquetes, cancelaciones, reembolsos ni transacciones Wompi, y nunca borra filas, tablas ni volúmenes.

### Tres modos, tres destinos

| Modo | Destino | Qué escribe | Qué no toca |
| --- | --- | --- | --- |
| `minimo` | Cualquier base migrada que no sea `transporte_demo` | Un administrador local y/o rutas de un catálogo JSON | Calendario, flota, ventas |
| `academico` | Solo `transporte_demo`, la base aislada de laboratorio | Ciudades, rutas, flota, calendario y, si se indica, un administrador | Ventas ajenas |
| `demo-desplegada` | La base desplegada, confirmada por nombre | Ciudades, rutas, flota y calendario | Usuarios, contraseñas, identidades Google y todas las tablas financieras |

Los tres modos comparten guarda y generador de calendario. Las autorizaciones de un modo no habilitan otro: `demo-desplegada` exige su propio `SEED_DB_MODE` y no acepta `--catalogo` ni `--nombre-admin`.

### Autorizaciones necesarias

| Requisito | Cómo se cumple |
| --- | --- |
| Modalidad explícita | `--modo demo-desplegada` |
| Variable propia, desactivada por defecto | `SEED_DEPLOYED_DEMO_AUTORIZADA=true` |
| Confirmación del nombre exacto | `--confirmar-base transporte_prod`, que debe coincidir con la URL y con `SELECT current_database()` |
| Nombre y host esperados | `SEED_DB_MODE=demo-desplegada`, `SEED_DB_HOST` y `SEED_DB_NAME` |
| Entorno explícito | `ENVIRONMENT` del `.env.prod` que ya usa el backend |
| Scheduler apagado | `SCHEDULER_ENABLED=false` en el contenedor temporal |
| Wompi solo Sandbox | Si `WOMPI_ENABLED=true`, `WOMPI_ENVIRONMENT=sandbox`; con pagos reales la aplicación no arranca |
| Autorización inequívoca | `--confirmar-demo-desplegada` |

**No se necesita ninguna credencial nueva.** Estas autorizaciones no se escriben en `.env.prod`: se pasan al contenedor temporal con `-e` y desaparecen al terminar. La modalidad reutiliza `DATABASE_URL` y `ENVIRONMENT` que el backend ya recibe, y solo lee la configuración de Wompi para rechazar pagos reales.

### Riesgos de datos ficticios en un servidor público

- Los viajes y la disponibilidad quedan visibles para cualquiera que abra el portal: son datos inventados, no ventas.
- Las placas `D26-*` y los conductores `DEMO-D26-*` son ficticios; no los presentes como flota real.
- El calendario no acredita ocupación ni ingresos. Una compra con Wompi Sandbox en el servidor público sigue siendo una prueba: el backend es la única autoridad y solo emite tiquetes si el proveedor confirma.
- La modalidad rechaza bases ajenas y estados parciales, pero no sustituye el respaldo: es una escritura real en la base desplegada.

### Comandos en el EC2

Definí el wrapper en la sesión; no se guarda en el repositorio:

```bash
prod() {
  docker compose \
    --env-file "$HOME/transpamplona/.env.prod" \
    -p transpamplona-prod \
    -f "$HOME/transpamplona/docker-compose.prod.yml" "$@"
}
```

Confirmá los nombres de servicio antes de detener nada: `prod config --services`.

1. Respaldo previo, con permisos restringidos y sin imprimir secretos:

```bash
(umask 077; prod exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
  > "$HOME/transpamplona/respaldo-$(date -u +%Y%m%dT%H%M%SZ).dump")
```

2. Interrumpí el tráfico para no competir por los locks de tabla:

```bash
prod stop backend frontend
prod ps
```

3. Dry-run exacto, sin escrituras:

```bash
prod run --rm --no-deps \
  -e SEED_DB_MODE=demo-desplegada \
  -e SEED_DEPLOYED_DEMO_AUTORIZADA=true \
  -e SCHEDULER_ENABLED=false \
  backend python scripts/seed_prod.py \
  --modo demo-desplegada --confirmar-base transporte_prod \
  --confirmar-demo-desplegada \
  --fecha-inicio 2026-12-01 --dias 31 --dry-run
```

4. Ejecución, con la API detenida:

```bash
prod run --rm --no-deps \
  -e SEED_DB_MODE=demo-desplegada \
  -e SEED_DEPLOYED_DEMO_AUTORIZADA=true \
  -e SCHEDULER_ENABLED=false \
  backend python scripts/seed_prod.py \
  --modo demo-desplegada --confirmar-base transporte_prod \
  --confirmar-demo-desplegada \
  --fecha-inicio 2026-12-01 --dias 31
```

Esperá `viajes: creados=620 reutilizados=0 omitidos=0` y `Errores: 0`. El comando es idempotente: repetirlo informa `creados=0 reutilizados=620` y no duplica nada. Si el calendario ya existía, una ampliación debe ser una ventana posterior sin huecos.

5. Verificación por SQL, sin secretos en pantalla:

```bash
prod exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "
  SELECT (SELECT count(*) FROM ciudad) AS ciudades,
         (SELECT count(*) FROM ruta) AS rutas,
         (SELECT count(*) FROM bus) AS buses,
         (SELECT count(*) FROM silla_bus) AS sillas,
         (SELECT count(*) FROM conductor) AS conductores,
         (SELECT count(*) FROM viaje) AS viajes,
         (SELECT count(*) FROM usuario) AS usuarios;"'
```

Esperá `6, 10, 20, 583, 30, 620` y los **3 usuarios existentes**. Comprobá además que no aparecieron datos financieros:

```bash
prod exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
  SELECT (SELECT count(*) FROM compra) AS compras,
         (SELECT count(*) FROM pago) AS pagos,
         (SELECT count(*) FROM tiquete) AS tiquetes,
         (SELECT count(*) FROM wompi_intento) AS intentos_wompi;"'
```

6. Verificación por API, con el backend arriba (`prod up -d backend`):

```bash
curl -fsS "https://TU_DOMINIO/api/viajes?origen=Pamplona&destino=C%C3%BAcuta&fecha=2026-12-15"
```

Esperá viajes `PROGRAMADO` con `sillas_disponibles` igual a `capacidad_bus`, ninguno para fechas ya pasadas y el detalle disponible en `GET /api/viajes/{id_viaje}`. Si algo falla, el panel muestra el mensaje del backend sin credenciales.

### Recuperación ante errores

- **Error durante la ejecución**: la transacción revierte entera, las filas quedan como antes y el mensaje no incluye secretos. Corregí la causa y repetí el mismo comando.
- **Interrupción**: la conexión del contenedor libera el lock asesor y los locks de tabla; repetí el comando. Una invocación simultánea se rechaza con «Hay otra semilla en ejecución».
- **Datos no deseados**: no borres filas, tablas ni volúmenes. Restaurá el respaldo en una base nueva y apuntá `DATABASE_URL` a ella; volver atrás sobre la misma base es una operación de base de datos con su propio respaldo y ventana de mantenimiento.
- **Wompi**: si el backend quedó con `WOMPI_ENABLED=false`, la prueba pública no se puede hacer. Activalo solo en Sandbox y revertí la configuración al terminar.

## Validación local sin AWS

Con las dependencias de desarrollo instaladas, ejecutá desde la raíz:

```bash
(cd backend && PYTHONPATH=src:scripts python -m pytest -q --tb=line)
(cd frontend && npm ci && npm run test -- --run && npm run typecheck && npm run build)
```

Las pruebas de integración arrancan PostgreSQL 18 descartable con Testcontainers y migran desde cero. Cubren guardas, concurrencia, la secuencia calendario → escenarios y las operaciones de la API. No uses el Compose de desarrollo ni la base de la demo como destino de la suite. Para comprobar la imagen, corré `demo run --rm --no-deps backend python scripts/seed_prod.py --help` y el mismo comando con `scripts/seed_escenarios.py`.

## Cierre y aislamiento

En la misma terminal, `demo --profile api down` retira los contenedores y la red **de ese proyecto**; conserva su volumen. Si solo querés pausar, usá `demo --profile api stop`. Conservá el nombre del proyecto y su `compose.env` privado si vas a reanudar; otra clave no cambia la contraseña de un PostgreSQL ya inicializado.

Si la demo se descarta definitivamente, verificá que el volumen `${demo_project}_seed_demo_data` tiene las etiquetas `com.docker.compose.project` de **tu proyecto** y `com.docker.compose.volume=seed_demo_data` antes de eliminar solo ese volumen por su nombre exacto. No borres volúmenes en bloque ni uses un nombre de otro proyecto. El archivo de secretos y los JSON quedan en `$demo_dir` fuera de Git; archivá exclusivamente la evidencia sin secretos necesaria y descartá el directorio privado cuando ya no haga falta. Nada de estos pasos usa la infraestructura AWS ni las bases existentes.
