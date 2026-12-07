# Correo de recuperación: prueba local y preparación de SES

**Estado: deja `SMTP_ENABLED=false` hasta completar las revisiones y obtener autorización del operador.** La prueba local captura el correo y usa su enlace para verificar el restablecimiento por API; no valida AWS ni el proxy efectivo de Ubuntu. El `202` no prueba que se haya enviado correo.

## Prueba local con un capturador

1. Prepara [el backend manual](../README.md#backend) y una instancia PostgreSQL 18 **descartable**, con puerto propio, datos ficticios y migraciones al día. Define `SMTP_TEST_DATABASE_URL` en tu terminal con la URL de esa instancia; no reutilices una base ya existente ni variables del despliegue. `127.0.0.1` dentro de un contenedor no apunta al capturador de la máquina anfitriona.
2. Si tienes Mailpit instalado, levanta un capturador sin relay, limitado a loopback. Su interfaz queda en <http://127.0.0.1:8025>:

   ```bash
   mailpit --smtp 127.0.0.1:1025 --listen 127.0.0.1:8025
   ```

3. Desde la raíz, inicia el backend con valores sintéticos solo para ese proceso. Detén antes cualquier otra API local en el puerto `8003`:

   ```bash
   cd backend
   : "${SMTP_TEST_DATABASE_URL:?Define la URL de PostgreSQL descartable}"
   DATABASE_URL="$SMTP_TEST_DATABASE_URL" DATABASE_HOST= SCHEDULER_ENABLED=false \
     ENVIRONMENT=local DEBUG=false SMTP_ENABLED=true \
     SMTP_HOST=127.0.0.1 SMTP_PORT=1025 SMTP_USER= SMTP_PASSWORD= \
     SMTP_FROM=emisor@example.com SMTP_STARTTLS=false SMTP_SSL=false \
     SMTP_TIMEOUT_SECONDS=15 FRONTEND_URL=http://localhost:5173 \
     .venv/bin/python -m uvicorn main:app --app-dir src --host 127.0.0.1 --port 8003 \
     --workers 1 --no-proxy-headers
   ```

4. Desde la raíz, en otra terminal, inicia el [frontend ya preparado](../README.md#frontend):

   ```bash
   cd frontend
   VITE_API_URL=/api VITE_PROXY_TARGET=http://127.0.0.1:8003 npm run dev -- --host localhost --port 5173 --strictPort
   ```

### Lista de comprobación

- [ ] Registra una cuenta activa con contraseña, por ejemplo `cuenta-recuperacion@example.com`. Solicita recuperación en <http://localhost:5173/recuperar>. La API debe responder `202` con `{"detail":"Si el correo existe, se generó un enlace de recuperación"}`.
- [ ] En Mailpit debe aparecer un solo mensaje con el asunto **Restablece tu contraseña | TransPamplona**, en texto plano y HTML. El botón **Restablecer contraseña** debe abrir el origen configurado y la ruta `/recuperar`. No copies el enlace ni el token a una terminal, captura o informe.
- [ ] Abre el enlace desde el capturador y comprueba que el fragmento desaparezca de la barra de direcciones. Cambia la contraseña, inicia sesión con la nueva y comprueba que el mismo enlace no permite otro cambio.
- [ ] Solicita recuperación para `sin-cuenta@example.com`, sin registrarla: debe responder el mismo `202`, sin correo nuevo. Detén la API y el capturador al terminar; si vuelves a iniciar la API, deja `SMTP_ENABLED=false` salvo para otra prueba controlada.

### Verificación automatizada

Desde `backend/`, con el entorno virtual de desarrollo:

```bash
.venv/bin/python -m pytest -q tests/test_smtp_settings.py tests/test_smtp_transport.py
.venv/bin/python -m pytest -q tests/test_password_recovery_smtp_capture.py::test_real_smtp_capture_and_reset
```

El primer comando comprueba la configuración y el transporte con dobles SMTP; no prueba una entrega de red ni un certificado real. El segundo requiere Docker para un PostgreSQL 18 descartable y usa el transporte SMTP de Python contra un capturador TCP local, sin TLS ni SES. Comprueba que el token se confirmó antes del envío, captura el MIME y lo usa para restablecer la contraseña vía API. No sustituye la prueba del navegador ni la verificación aparte de la imagen de backend (`DOCK-01`).

## Configuración y comportamiento

Configura estas variables **en el backend** y reinícialo para aplicar los cambios. Los valores locales se documentan en [`env.template`](../env.template); no guardes credenciales reales en la plantilla, Git, comandos, capturas ni logs.

| Variable | Valor local de la plantilla | Regla |
|---|---|---|
| `SMTP_ENABLED` | `false` | Actívalo explícitamente solo después de revisar la configuración. Apagado, no se emiten tokens nuevos ni se intenta el envío. |
| `SMTP_HOST`, `SMTP_PORT` | `localhost`, `1025` | Host SMTP sin esquema ni ruta; puerto entre 1 y 65535. |
| `SMTP_FROM` | `no-reply@transporte.local` | Dirección de remitente sin nombre visible. En SES debe corresponder a una identidad verificada. |
| `SMTP_USER`, `SMTP_PASSWORD` | vacíos | Déjalos vacíos para el capturador. Si usas autenticación, configura ambos con valores ASCII imprimibles. Son obligatorios en producción con SMTP habilitado. |
| `SMTP_STARTTLS`, `SMTP_SSL` | `false`, `false` | Activa como máximo uno: STARTTLS o TLS implícito. Producción con SMTP habilitado exige uno de los dos. Se verifican certificado y host; no se vuelve a texto plano si TLS falla. |
| `SMTP_TIMEOUT_SECONDS` | `15` | Timeout de las operaciones del socket en segundos (1–30); no es un plazo total de entrega. |
| `FRONTEND_URL` | `http://localhost:5173` | Origen público explícito: esquema, host y puerto si hace falta; sin ruta, usuario, contraseña, query ni fragmento. HTTP solo en loopback para `local`/`dev`/`development`/`test`/`testing`; en producción, HTTPS. No se toma de `Host`, `Referer` ni otras cabeceras de la solicitud. |

Para una solicitud válida, la API responde igual si la cuenta no existe, está inactiva, solo usa Google, o no se puede enviar. El control esperado es emitir el `202` antes del trabajo de recuperación específico de la cuenta y confirmar el hash del token en PostgreSQL antes de cualquier SMTP. Una emisión nueva invalida los enlaces anteriores. El enlace vence a los 30 minutos, es de un solo uso y lleva el token solo en el fragmento (`/recuperar#token=…`), no el correo ni la contraseña. React retira el fragmento del historial con un reemplazo, no acepta tokens de la query y mantiene el token del enlace solo en memoria. El token y la contraseña nueva se envían en el cuerpo del POST de restablecimiento, no en URLs ni cabeceras.

### Capacidad y proxy

- **Entrega:** después del último envío ASGI del `202`, un trabajo en memoria abre su propia sesión PostgreSQL para comprobar la cuenta y confirmar el token. Cierra la sesión antes de ejecutar SMTP en un hilo. Hay hasta **4 cupos por proceso**; si no hay cupo, no se inicia el trabajo. La entrega del cuerpo al servidor ASGI no certifica su recepción en el cliente. No hay cola durable ni reintento automático: un reinicio puede perder trabajo admitido o un correo cuyo token ya quedó confirmado. Un timeout tampoco demuestra que el servidor SMTP no lo aceptara.
- **Abuso:** en ventanas de 15 minutos desde el primer uso se admiten hasta **3 solicitudes por correo normalizado** y **20 por IP**, con hasta 4096 correos y 2048 IP en memoria por proceso. Sin IP, al exceder un límite o si no hay espacio para una clave nueva, se mantiene el `202` genérico sin emitir token. Los contadores se pierden al reiniciar y no se comparten. El ensayo con 4096 correos sintéticos largos y 2048 IPs retuvo aproximadamente **2,14 MiB** de asignaciones Python del limitador (`tracemalloc`), no el RSS total ni una garantía para todas las entradas. Al colmarse rechaza claves nuevas y recupera espacio al expirar la ventana.
- **Despliegue:** usa **un solo worker y una sola instancia** si dependes de estos límites; antes de escalar hace falta un limitador compartido o en el perímetro. Sin proxy, desactiva cabeceras reenviadas (`--no-proxy-headers`). Detrás de un proxy, impide el acceso directo al backend, haz que el proxy descarte las cabeceras reenviadas del cliente y genere la IP confiable, y configura Uvicorn con `--proxy-headers` y `--forwarded-allow-ips` para las IP reales del proxy, nunca `*`. La aplicación usa la IP que Uvicorn entrega como cliente.

## Frontera de confianza y evidencia local

| Severidad | Hallazgo y control | Evidencia y límite |
|---|---|---|
| Alta, corregida | Antes del `202`, la cuenta elegible hacía trabajo PostgreSQL adicional y podía esperar un lock, aunque el cuerpo fuera igual. La búsqueda, el commit y SMTP ahora quedan después del último envío ASGI. | Pruebas con barreras y PostgreSQL verifican que ninguna consulta de cuenta preceda al cuerpo para elegibles o no elegibles. No es una medición de tiempo constante en la red ni una garantía de entrega. |
| Alta si el borde no normaliza | El Nginx interno versionado en `073ece4` toma `X-Real-IP` (por defecto el peer) y acepta `http`/`https` de `X-Forwarded-Proto` (por defecto `$scheme`). Reenvía un único `X-Forwarded-For` con ese cliente. Si Ubuntu deja pasar valores del visitante, el Nginx interno puede entregarlos como confiables a Uvicorn y falsear la IP usada por el limitador. | Los fragmentos de `frontend/nginx.conf` y `docker-compose.prod.yml` coinciden con el objeto Git. Allí el frontend se publica en `127.0.0.1:8080` por defecto, el backend solo expone `8003` en la red interna y Uvicorn confía en `172.30.50.10`. No se inspeccionó el virtual host efectivo de Ubuntu. |
| Media | La vista de recuperación instala `no-referrer` al entrar y restaura la política normal al salir, incluso sin recargar. Exige además `Referrer-Policy: no-referrer` y `Cache-Control: no-store` en la respuesta de `/recuperar`, y `Cache-Control: no-store` en las respuestas de la API de recuperación. | La prueba DOM verifica entrada, cambio de formulario, salida y reentrada, junto con las regresiones de fragmento y almacenamiento. Firefox descartable, sobre el build con cabeceras simuladas y todo en loopback, observó el fragmento retirado, un request sin `Referer` en recuperación y el `Referer` normal al volver a iniciar sesión; el desafío de Google fue simulado. No verifica un CDN, Analytics, Google ni los encabezados de la API desplegada. |

En PostgreSQL 18.7 se repitieron tres rondas de cuatro escenarios antes y después de los cambios: emisión simultánea, consumo simultáneo con un solo éxito, releer después del lock y expiración durante la espera. En la API real de pruebas se observó `no-store` en `202`, `200`, `400`, `422` y `503`, sin cambiar login ni rutas ajenas. Timeout, autenticación inválida, destinatario rechazado y desconexión durante el envío mantuvieron la respuesta genérica, sin reintento, filtración ni invalidación del token más reciente. Las pruebas de SMTP apagado, cuenta inactiva y Google-only verificaron ausencia de entrega. Dos procesos distintos admitieron su propia cuota: el reinicio no preserva el límite.

La prueba ASGI local ejecuta el `ProxyHeadersMiddleware` instalado de Uvicorn: el peer exacto `172.30.50.10` puede aportar cliente y esquema normalizados, otros peers no, y sin cabeceras se conserva la conexión original. Casos: IPv4/IPv6, HTTPS/HTTP, vecino de subred, loopback y ausencia de cabeceras. No abre sockets y no sustituye una comprobación de despliegue. Además, un laboratorio de dos saltos con Nginx de la imagen `nginx:stable-alpine` y red externa deshabilitada aprobó `nginx -t`: el borde de laboratorio reemplazó ambos campos de IP y el protocolo, eliminó `Forwarded`, y el Nginx interior versionado entregó lo recibido del borde. No se inspeccionó el virtual host activo de Ubuntu ni se verificó TLS en ese laboratorio. En la fase anterior, Chromium 145 con API simulada verificó enlace, fragmento, referrer, almacenamiento, POST y recarga; tampoco fue una prueba del proxy ni de SES.

```bash
cd backend
.venv/bin/python -m pytest -q tests/test_password_recovery.py tests/test_password_recovery_smtp_capture.py \
  tests/test_smtp_settings.py tests/test_smtp_transport.py tests/test_google_auth.py tests/test_recovery_proxy_trust.py
for ronda in 1 2 3; do
  .venv/bin/python -m pytest -q tests/test_password_recovery.py \
    -k 'simultaneous or consumer_rechecks or expire_while' || exit 1
done
```

```bash
cd frontend
npm test -- src/test/recovery.test.tsx
npm test
npm run typecheck
npm run build
```

Suite posterior a las correcciones: **381 backend** (incluido PostgreSQL 18.7), **87 frontend**, chequeo de tipos y build en verde. La imagen Python 3.12 sin red confirmó SMTP apagado, el `202` genérico, la respuesta 422 sin entradas sensibles y `no-store`. Se revisaron de forma independiente los cinco parches originales y los dos diffs correctivos; esa lectura no equivale a una ejecución independiente de la suite ni a aprobación nativa. La revisión nativa de seguridad sigue pendiente por la indisponibilidad registrada del proveedor. No usar estos resultados para activar producción sin esa revisión y sin las comprobaciones del entorno efectivo.

## Amazon SES en Ohio: procedimiento exclusivo del operador

**No ejecutar en esta fase.** No se accede a Ubuntu ni se hacen cambios en AWS, IAM, SES, DNS, EC2 o bases operativas. La activación y la comprobación manual con SES requieren revisiones aprobadas y autorización explícita para una ventana de operación. Si algún control falla, conserva `SMTP_ENABLED=false`.

### 1. Respaldar y cerrar la frontera en Ubuntu

1. Identifica el virtual host HTTPS efectivo del portal, sus includes y la configuración efectiva de arranque del backend. Anota la versión desplegada, el procedimiento autorizado de reinicio y los encabezados de seguridad y caché actuales por ruta. Guarda un respaldo **nuevo** de esa configuración de despliegue en el mecanismo protegido habitual, sin imprimir ni exportar secretos. En Ubuntu, con `vhost` sustituido por la ruta real bajo `/etc/nginx/` del archivo activo (no el enlace simbólico), valida y respalda todo el árbol, incluidos los includes:

   ```bash
   vhost=/etc/nginx/sites-available/portal.example.com
   sudo nginx -t && sudo test -f "$vhost" || exit 1
   backup=$(sudo mktemp -d /root/nginx-smtp.XXXXXXXX) || exit 1
   sudo cp -a /etc/nginx "$backup/" || exit 1
   ```

   Guarda la ruta del respaldo en el registro privado del cambio. No adjuntes un volcado de la configuración al ticket.
2. Confirma que **solo** el Nginx de Ubuntu llega al frontend por `127.0.0.1:8080` (o el puerto loopback aprobado), que el backend no tiene puerto publicado ni ruta directa desde fuera y que solo el frontend interno ocupa `172.30.50.10`. `docker ps --format '{{.Names}} {{.Ports}}'` sirve para comprobar publicaciones sin volcar variables; revisa también la red y el firewall efectivos. Loopback no autentica al proceso local: confirma también que el host y quienes acceden a la red interna están dentro de la frontera de confianza. Confirma en el arranque de Uvicorn `--proxy-headers` y `--forwarded-allow-ips 172.30.50.10` (o `FORWARDED_ALLOW_IPS=172.30.50.10` sin un argumento que lo contradiga). Nunca uses `*` ni una subred para esta topología. Fija **un worker y una instancia**; comprueba los procesos y las réplicas efectivos, incluido cualquier `WEB_CONCURRENCY` u override. Los 4 cupos de envío, los límites 3/correo y 20/IP y la memoria del limitador se aplican a cada proceso, no al conjunto.
3. En todos los caminos del virtual host que reenvían tráfico al frontend interno (también `/api/`), **sobrescribe** estos tres campos. Usa estas líneas en un include compartido, por ejemplo `/etc/nginx/snippets/smtp-portal-proxy.conf`; no las dupliques en un mismo contexto. Conserva en el include los ajustes de proxy efectivos que deban seguir aplicándose, como `Host`, y revisa que ninguna regla `real_ip` permita que el visitante controle `$remote_addr`. No uses `$http_x_real_ip`, `$http_x_forwarded_for`, `$http_x_forwarded_proto` ni `$proxy_add_x_forwarded_for` en el borde; no anexes una cadena entrante.

   ```nginx
   proxy_set_header Host $host;
   proxy_set_header X-Real-IP $remote_addr;
   proxy_set_header X-Forwarded-For $remote_addr;
   proxy_set_header X-Forwarded-Proto $scheme;
   proxy_set_header Forwarded "";
   ```

### 2. Aplicar y comprobar el aislamiento HTTP

En el mismo virtual host HTTPS, crea una ubicación exclusiva de la vista de recuperación. El ejemplo cubre `/recuperar` y sus variantes de mayúsculas o barra final aceptadas por el router; no aplica a `/api`, `/ingresar`, recursos ni otras vistas. Adapta el `proxy_pass` al **mismo** destino de loopback que usa el portal y conserva los controles de acceso y el routing existentes. Si ya existe una ubicación que captura esta ruta (por ejemplo, un `^~`), integra allí la regla con el mismo alcance y comprueba qué ubicación gana.

```nginx
location ~* ^/recuperar/?$ {
    include /etc/nginx/snippets/smtp-portal-proxy.conf;
    include /etc/nginx/snippets/smtp-portal-recovery-inherited.conf;
    proxy_hide_header Referrer-Policy;
    proxy_hide_header Cache-Control;
    proxy_cache off;
    expires off;
    add_header Referrer-Policy "no-referrer" always;
    add_header Cache-Control "no-store" always;
    proxy_pass http://127.0.0.1:8080;
}
```

- Crea `smtp-portal-recovery-inherited.conf` con los `add_header` efectivos que se aplicaban antes a la ruta, **excepto** `Referrer-Policy` y `Cache-Control` (si no hay otros, deja el include vacío). Conserva sus valores y modificadores, por ejemplo los de HSTS y CSP si existían. Nginx normalmente no hereda los `add_header` del nivel superior si declaras otros en la ubicación. Si la configuración efectiva usa `add_header_inherit merge`, desactiva esa herencia solo en esta ubicación para no duplicar el include. No añadas `add_header_inherit` en versiones que no lo soportan. Revisa también el `proxy_set_header` efectivo en cada ubicación que ya declaraba alguno. No desplaces ni dupliques cabeceras en otras rutas.
- Excluye solo la vista de recuperación y los endpoints sensibles de cachés que pudieran ignorar `no-store`. Excluye la recuperación de analítica y grabaciones de sesión. No registres query strings de recuperación, cuerpos de solicitud o respuesta, tokens, contraseñas ni credenciales SMTP en ningún salto. Los enlaces generados no llevan secretos en la query, pero ignorar una query en React no impide que un proxy registre un valor que el visitante puso allí. No añadas una política global al CDN o a Google como parte de este cambio. Si el portal ya tiene una política global distinta del valor habitual del navegador, verificala también al navegar sin recargar: la vista restaura el valor previo de un meta explícito y, si no hay meta, usa `strict-origin-when-cross-origin`. Un header global distinto sin meta no es visible para la vista y necesita validación antes de activar.
- Con SMTP **aún apagado**, valida y recarga únicamente si la sintaxis pasa:

  ```bash
  sudo nginx -t && sudo systemctl reload nginx
  ```

- Solo en la ventana autorizada, comprueba sobre el origen real (sustituye el marcador) el estado `200` y exactamente una cabecera `Referrer-Policy: no-referrer` y una `Cache-Control: no-store` en recuperación. En `/ingresar` y `/registro` deben coincidir con su línea base, igual que las demás cabeceras de seguridad en las tres rutas. El comando solo muestra estado y las dos cabeceras indicadas; no incluyas cookies ni tokens en la petición:

  ```bash
  set -o pipefail
  origin=https://portal.example.com
  for route in /recuperar /ingresar /registro; do
    printf '%s\n' "$route"
    curl -fsS -o /dev/null -D - "$origin$route" |
      awk 'tolower($0) ~ /^(http\/|referrer-policy:|cache-control:)/ {print}' || exit 1
  done
  ```

- Con tráfico sintético autorizado, verifica ambos saltos del proxy en un entorno desechable o con el procedimiento de diagnóstico aprobado: los valores reenviados coinciden con el peer y esquema que observa el borde, no con cabeceras del visitante. No habilites un endpoint de depuración en producción. Confirma la inaccesibilidad externa del frontend loopback y del backend, la política de login al salir de la vista y el `no-store` efectivo de la API de recuperación tanto para éxito como para errores pertinentes. No interpretes la prueba ASGI como evidencia de estos controles del host.

### 3. Configurar SES y autorizar la activación

Prepara este esquema **sin secretos** en el mecanismo protegido de arranque del backend (no es una configuración para el Compose local):

```dotenv
ENVIRONMENT=production
SMTP_ENABLED=false
SMTP_HOST=email-smtp.us-east-2.amazonaws.com
SMTP_PORT=587
SMTP_STARTTLS=true
SMTP_SSL=false
SMTP_TIMEOUT_SECONDS=15
SMTP_FROM=no-reply@example.com
FRONTEND_URL=https://portal.example.com
```

1. En **US East (Ohio), `us-east-2`**, comprueba que el remitente siga verificado y reutiliza el par SMTP de SES ya validado, si sigue vigente y autorizado. Inyecta ambos valores como `SMTP_USER` y `SMTP_PASSWORD` desde el almacén autorizado, solo al backend. No uses una clave genérica de API de AWS, no generes otro par salvo rotación y no imprimas ni copies los valores.
2. Sustituye `SMTP_FROM` y `FRONTEND_URL` por el remitente verificado y el origen HTTPS real sin ruta, query ni fragmento. En **Sandbox**, usa un destinatario verificado o el simulador de SES; el simulador no prueba recepción ni permite abrir el enlace. El Sandbox permite 200 mensajes por 24 horas y 1 por segundo; solicita salida por separado antes de enviar a destinatarios no verificados. El remitente debe seguir verificado. Comprueba DKIM, alineación DMARC (DKIM o SPF con MAIL FROM alineado) y gestión de rebotes y quejas.
3. Solo después de aprobar las revisiones, verificar ambos pasos anteriores y obtener permiso explícito, cambia a `SMTP_ENABLED=true` en el entorno protegido. Recrea **solo el backend**, usando la imagen aprobada ya disponible y un worker. No basta `docker compose restart`: no vuelve a cargar el entorno. Si se usa `docker-compose.prod.yml`, conserva el proyecto Compose del despliegue y su `env_file` efectivo; el `--env-file` del comando sirve para interpolación y no reemplaza ese archivo de servicio. `DEPLOY_DIR` y `DEPLOY_INTERPOLATION_FILE` son rutas que fija el operador, no valores de credenciales:

   ```bash
   cd "${DEPLOY_DIR:?Ruta del despliegue autorizado}" || exit 1
   : "${DEPLOY_INTERPOLATION_FILE:?Ruta de interpolación del despliegue}"
   docker compose --env-file "$DEPLOY_INTERPOLATION_FILE" -f docker-compose.prod.yml config --quiet &&
     docker compose --env-file "$DEPLOY_INTERPOLATION_FILE" -f docker-compose.prod.yml \
       up -d --no-deps --no-build --pull never --force-recreate backend &&
     docker compose --env-file "$DEPLOY_INTERPOLATION_FILE" -f docker-compose.prod.yml ps backend
   ```

   Comprueba que el servicio arrancó y conservó TLS, origen y proxy, sin volcar ajustes. Si el despliegue usa un `-p` explícito, mantenelo en los tres comandos; no crees otro proyecto ni toques PostgreSQL.
4. En esa ventana, el operador verifica con una cuenta y un buzón controlados y autorizados: respuesta genérica `202` sin token, un solo mensaje, remitente correcto, enlace al origen HTTPS esperado, fragmento retirado, restablecimiento y rechazo de un segundo uso. Comprueba que ni el token ni credenciales queden en respuestas, logs, almacenamiento del navegador o tráfico a terceros; no copies el enlace ni el token en la evidencia. Comprueba por separado los encabezados no sensibles y registra solo resultados. **No se ejecuta ese smoke de producción como parte de esta tarea.** Una prueba local o simulada no acredita una entrega por SES.

### Diagnóstico y vuelta atrás

La aplicación registra fallos de entrega por categoría, no códigos ni respuestas SMTP crudas, destinatarios, credenciales, cuerpo o tokens. Usa el estado del proveedor y comprobaciones controladas; no actives trazas SMTP ni registres ajustes completos.

| Señal | Qué revisar |
|---|---|
| `202` sin correo | Confirma que el envío está habilitado, que la cuenta de prueba es apta y que no se alcanzaron los límites. Revisa el capturador local o el estado del proveedor, no el token en el log. |
| `535` / `authentication` | Comprueba que el par SMTP activo sea de la misma región que el endpoint, esté completo y no haya sido revocado. No imprimas ni pegues los valores. |
| `554` / `rejected` | Comprueba el remitente en la región configurada, el estado del Sandbox y la verificación del destinatario cuando corresponda. Revisa también políticas y supresiones del proveedor. |
| `connection`, `timeout` o `tls` | Revisa DNS, ruta de salida al host y puerto, firewall y modo TLS; en modo seguro, valida confianza, nombre del certificado y reloj. No bajes a texto plano. Si el resultado fue ambiguo, evita reintentos a ciegas. |
| Aceptado por SES, pero no llega | Revisa rebotes, quejas, carpeta de spam y alineación DKIM/SPF con DMARC. La aceptación SMTP no acredita recepción. |

**Rotación:** en una ventana autorizada, aprovisiona un par nuevo, actualiza el almacén protegido, reinicia y prueba la entrega controlada antes de revocar el par anterior. Si sospechas una filtración, deshabilita el envío y revoca la credencial comprometida sin volver a usarla.

**Rollback:** ante fallos o dudas, cambia a `SMTP_ENABLED=false` en el entorno protegido y vuelve a recrear solo el backend con el mismo procedimiento; comprueba el arranque sin volcar ajustes. No se enviarán nuevos correos de recuperación; los enlaces ya emitidos pueden seguir vigentes hasta consumirse, vencer o ser invalidados por una emisión posterior. Si también debes revertir Nginx, restaura cada archivo editado desde el respaldo de esta ventana. Por ejemplo, para el virtual host, con `vhost` y `backup` de arriba:

```bash
sudo cp -a -- "$backup/nginx/${vhost#/etc/nginx/}" "$vhost" || exit 1
sudo nginx -t && sudo systemctl reload nginx
```

Restaura los demás archivos activos editados **antes** de validar/recargar; no basta restaurar el virtual host si cambió un include existente. Los includes nuevos no deben quedar referenciados por la configuración restaurada. Si la configuración anterior no asegura la frontera, mantén SMTP apagado y no expongas el backend. No reviertas TLS, DKIM ni DMARC como atajo para entregar correo.
