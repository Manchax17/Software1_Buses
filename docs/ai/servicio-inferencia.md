# Servicio local de inferencia

Este proceso sólo valida y devuelve una intención v1. No importa el backend de negocio, no abre PostgreSQL y no modifica el prototipo web ni sus flags. Una aplicación que lo consuma debe validar de nuevo la intención y ejecutar únicamente sus propios servicios autorizados de lectura. Las cotas de llegada pertenecen al contrato experimental v2, no a este endpoint v1.

| Endpoint | Autenticación | Respuesta |
|---|---|---|
| `GET /health/live` | No | `200 {"status":"ok"}` si el proceso responde |
| `GET /health/ready` | Bearer | `200 {"status":"ready"}` si Ollama enumera todos los tags configurados, `503` si no |
| `POST /v1/infer` | Bearer | `200 {"intencion":{…}}` con el objeto v1 validado |

El POST exige `perfil` (`base` o `specialized`), `fecha_referencia` (fecha real ISO en Bogotá), `historial` (0–3 turnos previos de usuario) y `consulta` (texto); cada turno tiene como máximo 500 caracteres. Rechaza campos extra, rutas, URLs y tags elegidos por cliente. Errores: `401` sin token válido, `413` si el cuerpo excede 16 KiB, `422` por forma/valores/perfil inválidos, `429` si otra inferencia ocupa el único cupo por proceso, `503` por timeout, Ollama no disponible o salida inválida. El deadline de inferencia incluye recibir el cuerpo y es de 10 s; disponibilidad tiene 2 s. No hay reintento, cola ni degradación que ejecute otro modelo. El límite de concurrencia supone **un solo proceso**; no es una cuota distribuida. El cuerpo y token no se loguean ni se envían como credencial a Ollama.

## Ejecución local

Desde la raíz de esta rama, con el entorno del backend preparado según el README y Ollama activo en `127.0.0.1:11434` con `qwen3:1.7b` instalado:

```bash
export AI_INFERENCE_BASE_MODEL=qwen3:1.7b
export AI_INFERENCE_TOKEN="$(openssl rand -hex 32)"
# Opcional: export AI_INFERENCE_SPECIALIZED_MODEL con el tag local exacto ya instalado.
PYTHONPATH=backend/src backend/.venv/bin/python -m uvicorn ai.inference.server:create_app \
  --factory --host 127.0.0.1 --port 8091 --no-access-log
```

Para probar en la misma consola (o antes de iniciar el proceso en segundo plano), mantené el token sólo en el entorno de los procesos autorizados:

```bash
curl -fsS http://127.0.0.1:8091/health/live
printf 'Authorization: Bearer %s\n' "$AI_INFERENCE_TOKEN" | \
  curl -fsS -H @- http://127.0.0.1:8091/health/ready
printf 'Authorization: Bearer %s\n' "$AI_INFERENCE_TOKEN" | \
  curl -fsS -H @- -H 'Content-Type: application/json' \
  --data '{"perfil":"base","fecha_referencia":"2028-01-01","historial":[],"consulta":"Horarios de Pamplona a Cúcuta mañana"}' \
  http://127.0.0.1:8091/v1/infer
```

En Linux, Docker local comparte la red del host para alcanzar Ollama; tanto el servicio como Ollama deben seguir en loopback. No se publica un puerto:

```bash
docker build -f ai/inference/Dockerfile -t transpamplona-inference:local .
docker run --rm --network host -e AI_INFERENCE_TOKEN -e AI_INFERENCE_BASE_MODEL \
  -e AI_INFERENCE_SPECIALIZED_MODEL transpamplona-inference:local
```

Tests del contrato HTTP con transporte Ollama simulado (no requieren GPU ni publican puertos):

```bash
PYTHONPATH=backend/src backend/.venv/bin/python -m unittest discover -s ai/tests -v
```
