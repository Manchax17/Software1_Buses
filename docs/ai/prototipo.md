# Probar el asistente local de solo lectura

La rama `feat/ai-web-prototype` agrega `/asistente`, apagado por defecto. Usa el Qwen3-1.7B **preentrenado** local; no es una selección final y no se activa en entornos productivos. El portal normal no consulta Ollama al arrancar, y un fallo del asistente no bloquea `/viajes`.

## Arranque

1. Prepará el entorno del backend, PostgreSQL **descartable** y las migraciones como indica el [README](../../README.md#backend). Para tener viajes, seguí «Semilla operativa» sobre una base local `_dev` o `_test`. El lanzador `scripts/demo_seed.py` no propaga el flag del asistente, así que para esta prueba arrancá Uvicorn por separado.
2. Verificá `ollama list` con `qwen3:1.7b` y el servicio escuchando en `127.0.0.1:11434`. No expongas Ollama a la red ni uses este prototipo en producción.
3. Con el virtualenv y la URL de la base **local** activa, desde `backend/` ejecutá:
   ```bash
   ENVIRONMENT=local ASISTENTE_IA_LOCAL=1 uvicorn main:app --app-dir src --port 8003
   ```
4. En `frontend/` ejecutá `npm ci` y `VITE_ASISTENTE_IA_LOCAL=1 npm run dev`. Abrí el enlace «Asistente» de la navegación. Para desactivar, quitá los flags y reiniciá API y Vite.

La operación `POST /api/asistente/consulta` admite `consulta` de hasta 500 caracteres y un `historial` de hasta tres mensajes previos del usuario. El servidor valida la intención antes del despacho; muestra hasta ocho viajes del servicio de negocio y no usa del modelo nada como tarifa, fecha de salida o disponibilidad confirmada. `503` significa que el intérprete no respondió o generó una salida incompatible; usá búsqueda directa o reintentá. El cliente conserva el texto cuando falla la consulta. No se guarda la conversación en el backend; el motor local recibe las consultas, así que no ingreses datos sensibles.

Las pruebas cubren el filtro de hora Bogotá, presupuesto, cantidad de sillas, proyección sin datos internos, desactivación por defecto y el fallback al fallar inferencia. Quedan fuera autenticación entre servicios y límites de despliegue, el servicio separado, voz y validación de accesibilidad con usuarios. El tiempo máximo del socket local no equivale a un deadline de producción ni garantiza cancelación en Ollama.
