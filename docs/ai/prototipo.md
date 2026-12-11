# Probar el asistente local de solo lectura

La rama `feat/ai-web-prototype` agrega `/asistente`, apagado por defecto. Usa el Qwen3-1.7B **preentrenado** local; no es una selección final y no se activa en entornos productivos. El portal normal no consulta Ollama al arrancar, y un fallo del asistente no bloquea `/viajes`.

Para observar validación, filtros y reinicio de conversación, habilitá el [diagnóstico local opcional](diagnostico-web-local.md).

## Arranque

1. Prepará el entorno del backend, PostgreSQL **descartable** y las migraciones como indica el [README](../../README.md#backend). Para tener viajes, seguí «Semilla operativa» sobre una base local `_dev` o `_test`. El lanzador `scripts/demo_seed.py` no propaga el flag del asistente, así que para esta prueba arrancá Uvicorn por separado.
2. Verificá `ollama list` con `qwen3:1.7b` y el servicio escuchando en `127.0.0.1:11434`. No expongas Ollama a la red ni uses este prototipo en producción.
3. Con el virtualenv y la URL de la base **local** activa, desde `backend/` ejecutá:
   ```bash
   ENVIRONMENT=local ASISTENTE_IA_LOCAL=1 uvicorn main:app --app-dir src --port 8003
   ```
4. En `frontend/` ejecutá `npm ci` y `VITE_ASISTENTE_IA_LOCAL=1 npm run dev`. Abrí el enlace «Asistente» de la navegación. Para desactivar, quitá los flags y reiniciá API y Vite.

La operación `POST /api/asistente/consulta` admite `consulta` de hasta 500 caracteres y un `historial` de hasta tres mensajes previos del usuario. El servidor valida la intención antes del despacho; muestra hasta ocho viajes del servicio de negocio y no usa del modelo nada como tarifa, fecha de salida o disponibilidad confirmada. `503` significa que el intérprete no respondió o generó una salida incompatible; usá búsqueda directa o reintentá. El cliente conserva el texto cuando falla la consulta. No se guarda la conversación en el backend; el motor local recibe las consultas, así que no ingreses datos sensibles.

## Smoke reproducible en navegador

Necesitás Docker con `postgres:18-alpine`, Chrome, Node 22 y las dependencias del README instaladas. Desde la raíz, con el tag provisional disponible y sin otro cliente de Ollama, ejecutá:

```bash
bash ai/web_smoke/run.sh "$PWD/../transpamplona-browser-evidence"
```

La ruta de evidencia debe ser absoluta y nueva. `PYTHON_BIN` permite indicar el intérprete del virtualenv ya preparado, `CHROME_BIN` el ejecutable de Chrome (por defecto `google-chrome-stable`) y `API_PORT`/`UI_PORT` los puertos de loopback si 58003 o 55173 están ocupados. El script arranca PostgreSQL descartable, ejecuta Alembic y la semilla del proyecto para diciembre de 2026, levanta Uvicorn y Vite con el asistente local habilitado y usa Chrome sin sesión personal. La semilla tiene que ofrecer viajes futuros para Pamplona–Cúcuta en la fecha de ejecución. No levanta servicios en la red ni modifica la base local existente. Mirá los comandos exactos de Docker y los flags en `ai/web_smoke/run.sh`.

El informe `live.json` compara las tarjetas visibles (ID, horario, tarifa y sillas) con la búsqueda pública contra la misma base descartable. Cada caso guarda un PNG del navegador, incluso si falla la comparación. Un segundo proceso de API desvía exclusivamente su cliente Ollama hacia un puerto cerrado para provocar una negativa de conexión real sin detener el Ollama del host; `unavailable.json` comprueba mensaje, texto conservado y enlace de regreso. El script registra ambos resultados y devuelve un código no cero si alguna comprobación falla.

### Resultado con Chrome, PostgreSQL 18 y Ollama real

En la corrida `browser-v2` se usó Qwen3-1.7B preentrenado, la semilla descartable y la configuración local. La búsqueda mostró los primeros 8 viajes de la API pública con ID, hora, tarifa y sillas coincidentes. El límite de COP 30.000 por pasaje incluyó viajes y COP 29.999 no mostró salidas. No pasaron tres comprobaciones:

- La consulta de horarios para un día devolvió 8 viajes donde PostgreSQL sólo tenía 4 para ese día; incluyó salidas de otro día.
- El smoke inicial contó tarjetas visibles del turno anterior al evaluar el seguimiento. La repetición trazada separó los turnos: FastAPI recibió el historial y Ollama extrajo la ruta y 40 pasajeros, pero clasificó `consultar_politicas`; el validador devolvió `503` antes de buscar. No hubo tarjetas nuevas para evaluar contra el mínimo de sillas.
- Ante un destino faltante apareció el aviso «El asistente no está disponible», no una aclaración. En una sonda separada con el mismo texto y cliente Ollama, el modelo produjo `consultar_horarios` con `destino=null` y `faltantes=["destino"]`, incompatible con v1: debía ser `aclaracion`. La sonda confirma ese modo de fallo, no captura la respuesta cruda de la sesión Chrome.

En el proceso separado con negativa de conexión inyectada pasaron el aviso visible, la conservación del borrador y el enlace de búsqueda manual. El smoke terminó `live=1`, `unavailable=0`; no se modificó la aplicación para hacer pasar las pruebas. `live.json`, `unavailable.json`, seis PNG y los logs originales están en `.ai-lab/browser-v2/` del checkout principal. No es evidencia para habilitar la función en producción.

### Diagnóstico con trazas de extremo a extremo

Con la base descartable y la configuración real, la selección de tres casos fallidos quedó así:

| Solicitud | En el límite del modelo y el backend | HTTP y efecto en Chrome |
|---|---|---|
| Horarios del `2026-12-11` | Consulta completa recibida; Qwen devolvió `fecha=null` con ruta correcta | `200`; el servicio buscó sin fecha y mostró 8 en vez de los 4 del día. |
| «Para ese mismo trayecto, ¿hay cupo para 40 pasajeros?» | El turno anterior llegó en `historial`; ruta y `pasajeros=40` correctos, `consultar_politicas` incompatible | `503` antes de buscar; no se agregó ninguna tarjeta. |
| Salidas de Pamplona sin saber destino | `consultar_horarios` con `destino=null` y `faltantes=["destino"]`; debía ser `aclaracion` | `503` antes de buscar, aviso y borrador conservado. |

El origen observado es extracción o clasificación del modelo; no se observó pérdida de historial, normalización incorrecta posterior ni un fallo del filtro con una intención válida. Las seis pruebas de `tests/test_asistente.py` pasaron. La primera corrida trazada agotó la espera de `Page.loadEventFired` sin enviar el primer POST. La comprobación del navegador se corrigió para esperar el control de React de la navegación nueva y no contar tarjetas previas cuando falla un turno. El smoke sigue saliendo `live=1` (2/5) y `unavailable=0` (1/1), correctamente. Hay logs, capturas y comparaciones en `.ai-lab/diagnosis-post/browser-turn-isolated/`. Para repetir la captura, usá `AI_WEB_SMOKE_TRACE=1 bash ai/web_smoke/run.sh /ruta/nueva/absoluta`; sólo debe usarse con las consultas sintéticas de esta prueba, no con tráfico real. No se cambió el comportamiento del router ni el flag de producción.

### Probar en tu propio navegador

En una consola, desde la raíz de la rama y con `backend/.venv`, `frontend/node_modules` y Ollama preparados según el README:

```bash
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
docker run -d --rm --name transpamplona-navegador \
  -e POSTGRES_PASSWORD -e POSTGRES_DB=ai_browser_test \
  -p 127.0.0.1:55432:5432 postgres:18-alpine
docker exec transpamplona-navegador pg_isready -h 127.0.0.1 -U postgres -d ai_browser_test
export DATABASE_URL="postgresql+asyncpg://postgres:${POSTGRES_PASSWORD}@127.0.0.1:55432/ai_browser_test"
unset POSTGRES_PASSWORD
cd backend
.venv/bin/python -m alembic upgrade head
.venv/bin/python scripts/seed_dev.py --diciembre-2026 --confirmar-base ai_browser_test
ENVIRONMENT=local ASISTENTE_IA_LOCAL=1 SCHEDULER_ENABLED=0 SMTP_ENABLED=0 WOMPI_ENABLED=0 \
  .venv/bin/python -m uvicorn main:app --app-dir src --host 127.0.0.1 --port 8003
```

Ejecutá la migración sólo cuando `pg_isready` indique que acepta conexiones. En otra consola, desde la raíz de la misma rama:

```bash
cd frontend
VITE_ASISTENTE_IA_LOCAL=1 VITE_PROXY_TARGET=http://127.0.0.1:8003 \
  npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Abrí [http://127.0.0.1:5173/asistente](http://127.0.0.1:5173/asistente). Probá «Mostrame viajes de Pamplona a Cúcuta» y luego «¿Hay lugar para dos en ese mismo trayecto?». Al terminar, cerrá Uvicorn y Vite con Ctrl+C y detené el contenedor descartable con `docker stop transpamplona-navegador`. No uses un contenedor o base de producción.

Las pruebas cubren el filtro de hora Bogotá, presupuesto, cantidad de sillas, proyección sin datos internos, desactivación por defecto y el fallback al fallar inferencia. Quedan fuera autenticación entre servicios y límites de despliegue, el servicio separado, voz y validación de accesibilidad con usuarios. El tiempo máximo del socket local no equivale a un deadline de producción ni garantiza cancelación en Ollama.
