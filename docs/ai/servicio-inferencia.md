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

## Revisión local del límite de confianza

El token se compara en tiempo constante, se rechaza si no hay exactamente una cabecera y no se incluye en las llamadas salientes. El cliente saliente apunta sólo al loopback y no usa la configuración de proxy del entorno. La respuesta debe pasar la validación v1 antes de volver al cliente. El deadline libera la admisión local, pero no demuestra que Ollama haya cancelado su trabajo; readiness sólo comprueba los tags, no que el modelo esté caliente. No uses este servicio fuera del loopback ni lo escales a más workers suponiendo que el cupo seguirá siendo global. Esta revisión local no es una aprobación nativa ni un permiso de despliegue.

## Verificación real y fallas controladas

Con el contenedor normal corriendo en modo host y `qwen3:1.7b` instalado, desde otra consola ejecutá `docker exec -i <id-del-contenedor> python - real < ai/inference/live_check.py`. La prueba hace llamadas HTTP a Uvicorn y un POST de inferencia que usa el Ollama real. No reenvía el token al motor ni prueba un adaptador que no esté instalado.

Para provocar errores reproducibles, usá la misma imagen con red aislada. En este caso el upstream es un servidor HTTP de prueba, no Ollama: responde con un JSON fuera del contrato, mantiene una solicitud abierta para disparar `429` y el deadline, y se apaga/reinicia para comprobar recuperación. Conservá ambos resultados como evidencias distintas.

```bash
docker run --rm -i --network none -e AI_INFERENCE_TOKEN -e AI_INFERENCE_BASE_MODEL \
  --entrypoint python transpamplona-inference:local - faults < ai/inference/live_check.py
```

### Resultado observado

La imagen se construyó y el contenedor alcanzó Ollama real. Pasaron liveness, readiness con el modelo instalado, los `401` sin token y el `422` para un perfil no habilitado. **La consulta de viajes con el Qwen3-1.7B provisional devolvió 503, no una intención válida.** Una sonda directa posterior con el mismo payload obtuvo `20:00` como hora mínima y `05:00` como máxima, ventana inválida que no se envía al cliente. Esto prueba el rechazo seguro de una salida incompatible, no que la extracción del modelo ya funcione.

En el contenedor aislado pasaron la respuesta inválida (`503`), saturación (`429`), deadline (`503` en 10,01 s), liberación de capacidad tras timeout (`200`), caída y recuperación de readiness (`503→200`) y liveness durante la falla (`200`). `real=1`, `faults=0`, sin adaptador especializado servido. Los logs de construcción, Docker, ambas sondas y el diagnóstico están en `.ai-lab/service-v2/`; la revisión externa no se reintentó.

Tests del contrato HTTP con transporte Ollama simulado (no requieren GPU ni publican puertos):

```bash
PYTHONPATH=backend/src backend/.venv/bin/python -m unittest discover -s ai/tests -v
```
