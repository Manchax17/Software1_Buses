# Medir Qwen3 sin tocar el holdout final

Usá el JSONL de desarrollo generado según [datasets v1](datasets.md). El piloto cubre todas las combinaciones en **una consulta por celda**; comprueba el recorrido técnico, no la calidad del modelo.

```bash
# En la raíz, con Ollama local sin otras sesiones usando los mismos modelos:
# DATA y OUTPUT son rutas locales, OUTPUT debe ser nuevo o tener exactamente el mismo manifiesto.
PYTHONPATH=backend/src python3 -m ai.benchmark \
  --dataset "$DATA/development.jsonl" --output "$OUTPUT/piloto" \
  --limit 1 --max-tokens 256 --timeout 45

# Ejemplo de corrida de 200 casos por modelo para una configuración fija:
PYTHONPATH=backend/src python3 -m ai.benchmark \
  --dataset "$DATA/development.jsonl" --output "$OUTPUT/desarrollo" \
  --prompt optimized --think off --device auto --startup warm
```

Sin selectores, la cuadrícula completa son 48 celdas: tres modelos × dos prompts × dos estados de razonamiento × dos pedidos de ubicación × dos arranques. Con 200 casos son **9600 generaciones**, más carga/descarga; presupuestar el tiempo antes de correr, sobre todo en CPU. Los selectores son repetibles. No asumir que `auto` equivale a GPU: el reporte muestra `gpu`, `mixed`, `cpu` o `unknown` por residencia observada en `/api/ps`. CPU pide `num_gpu=0`; si el servidor no lo respeta, la ubicación observada sigue siendo la que se reporta. El benchmark descarga los modelos de prueba al cambiar la configuración y antes de cada muestra fría. No ejecutarlo sobre modelos que otras personas estén usando. No descarga pesos ni realiza compras; se conecta sólo a loopback.

- `manifest.json` fija digests de modelos, versión Ollama, huellas de datos/esquema/script, cuadrícula y presupuesto. Mismo comando y manifiesto permite reanudar: los intentos ya registrados —también errores— no se repiten.
- `samples.jsonl` registra cada intento inmediatamente: salida del modelo, causa de fallo, latencia de extremo a extremo, duración/carga reportadas por Ollama, velocidad de generación, RAM global antes/después y tamaño residente del modelo en VRAM. Son snapshots, no picos ni memoria exclusiva del proceso; no se comparan como tal. `summary.json` resume por celda al terminar.
- Exactitud de caso/campos e intenciones, validez sintáctica/semántica y errores usan **todos** los intentos: errores de transporte y JSON inválido no se omiten. Para intención, exactitud por clase equivale a recall sobre casos de esa clase; precisión y F1 incluyen el soporte. Latencias y memoria usan sólo observaciones con medida, con su `count`; percentiles por rango más próximo. Los campos no nulos que contradicen la referencia son **señales a auditar**, no una etiqueta infalible de alucinación.
- Frío = sin modelo residente antes de la llamada (no significa caché de disco fría). Caliente = modelo precargado y residente. Si no se confirma el estado previo, se registra un error, no se reclasifica silenciosamente. Fallos y truncamientos deben aparecer en el informe.

No usar los porcentajes de un piloto ni de plantillas sintéticas para declarar superioridad o elegir el modelo definitivo. No se abren los 200 casos finales mientras se ajusta el sistema.
