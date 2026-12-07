# Correo de recuperación: prueba local y preparación de SES

El envío SMTP está apagado por defecto (`SMTP_ENABLED=false`). La prueba automatizada captura el correo en un servidor SMTP local y usa su enlace para verificar el restablecimiento por API. **El `202` no prueba que se haya enviado correo.** El recorrido manual de esta guía y la activación en AWS son comprobaciones separadas.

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

Para una solicitud válida, la API responde igual si la cuenta no existe, está inactiva, solo usa Google, o no se puede enviar. Si la cuenta es apta, PostgreSQL confirma el hash del token antes del envío y deja inválidos los enlaces anteriores. El enlace vence a los 30 minutos, es de un solo uso y solo lleva el token en el fragmento (`/recuperar#token=…`), no el correo ni la contraseña. El frontend retira el fragmento y mantiene el token en memoria mientras se completa el formulario.

### Capacidad y proxy

- **Entrega:** tras el `202`, una tarea en memoria usa un hilo para SMTP, sin sesión de base de datos. Hay hasta **4 cupos por proceso**; si no hay cupo, no se prepara otro envío. No hay cola durable ni reintento automático. Una caída o reinicio puede perder el correo aun si el token quedó confirmado; un timeout tampoco demuestra que el servidor no lo aceptara.
- **Abuso:** en ventanas de 15 minutos desde el primer uso se admiten hasta **3 solicitudes por correo normalizado** y **20 por IP**, con hasta 4096 correos y 2048 IP en memoria por proceso. Sin IP, al exceder un límite o si no hay espacio para una clave nueva, se mantiene el `202` genérico sin emitir token. Los contadores se pierden al reiniciar y no se comparten.
- **Despliegue:** usa **un solo worker y una sola instancia** si dependes de estos límites; antes de escalar hace falta un limitador compartido o en el perímetro. Sin proxy, desactiva cabeceras reenviadas (`--no-proxy-headers`). Detrás de un proxy, impide el acceso directo al backend, haz que el proxy descarte las cabeceras reenviadas del cliente y genere la IP confiable, y configura Uvicorn con `--proxy-headers` y `--forwarded-allow-ips` para las IP reales del proxy, nunca `*`. La aplicación usa la IP que Uvicorn entrega como cliente.

## Amazon SES en Ohio: preparar, no ejecutar

No cambies AWS, IAM, SES, DNS, EC2 ni bases operativas en esta fase. Para una ventana futura autorizada, prepara este esquema **sin secretos** para el entorno protegido del backend (no es una configuración para el Compose local):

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

1. En **US East (Ohio), `us-east-2`**, comprueba el remitente verificado y reutiliza el par SMTP de SES que ya fue probado, si sigue vigente y autorizado. No generes otro salvo que sea necesario rotarlo. Guarda `SMTP_USER`/`SMTP_PASSWORD` en el almacén autorizado e inyéctalo al proceso; no uses una clave genérica de API de AWS ni lleves el par a la configuración del frontend.
2. Mientras SES esté en **Sandbox** en esa región, usa un remitente verificado y un destinatario verificado o el simulador de buzón de SES. El Sandbox limita a 200 mensajes por 24 horas y 1 por segundo; solicita salida del Sandbox por separado antes de enviar a destinatarios no verificados. El remitente debe seguir verificado después.
3. Sustituye `https://portal.example.com` por el origen HTTPS real y confiable. Comprueba que `/recuperar` sirva la aplicación y que `/api` alcance el backend. Configura y verifica `Referrer-Policy: no-referrer` en la respuesta del portal, y excluye esta página de analítica, grabaciones de sesión y registro de cuerpos. Para la entregabilidad, prepara DKIM del dominio, comprueba la alineación DMARC (por DKIM o SPF con MAIL FROM alineado) y revisa rebotes y quejas sin exponer datos del mensaje.
4. Solo con aprobación y los controles anteriores listos, activa `SMTP_ENABLED=true` en el entorno protegido, reinicia un único worker y prueba con buzones controlados. Verifica el remitente, la recepción y el enlace real; una prueba local o simulada no acredita una entrega por SES.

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

**Rollback:** ante fallos o dudas, vuelve a `SMTP_ENABLED=false` y reinicia. No se enviarán nuevos correos de recuperación; los enlaces ya emitidos pueden seguir vigentes hasta consumirse, vencer o ser invalidados por una emisión posterior. Conserva la última configuración segura verificada para una futura reactivación; no reviertas TLS, DKIM ni DMARC como atajo para entregar correo.
