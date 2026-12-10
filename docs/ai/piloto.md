# Piloto Ollama: se verificó la medición, no la calidad del modelo

Se completó una cuadrícula de **48 intentos sobre la misma consulta** de desarrollo, `development-00001` de [datasets v1](datasets.md). No hubo exactitudes completas (0/48): el caso exige resolver una fecha relativa a diez días y un límite inferior de hora. Hubo 40/48 respuestas JSON parseables y 20/48 intenciones válidas; cuatro de éstas presentaron una fecha no respaldada por la etiqueta de referencia. No tratar valores ausentes como respuestas correctas ni este piloto como generalización.

| Ubicación observada | Inicio | Intentos | Media / p50 / p95 de latencia, ms | Media tokens/s |
|---|---|---:|---:|---:|
| CPU | frío | 12 | 8093 / 6101 / 15154 | 32,8 |
| CPU | caliente | 12 | 6388 / 4357 / 12362 | 32,6 |
| GPU | frío | 12 | 4717 / 3516 / 10033 | 116,0 |
| GPU | caliente | 12 | 1471 / 1155 / 2589 | 115,6 |

Cada grupo mezcla tres modelos, dos prompts y dos estados de razonamiento; no equivale a una comparación de un único modelo sobre 12 preguntas. `/api/ps` confirmó 24 CPU y 24 GPU, con 661–2741 MiB de residencia en GPU, no pico de uso. El registro incluye RAM global antes/después, no RAM exclusiva de cada inferencia. El primer intento de matriz dejó 21 arranques fríos sin confirmar porque la descarga fue asíncrona; la corrida archivada corresponde únicamente a la corrección `3e38496` y esperó confirmación antes de medir.

| Modelo | JSON | Intención válida | Exactitud estricta |
|---|---:|---:|---:|
| `qwen3:0.6b` | 16/16 | 8/16 | 0/16 |
| `qwen3:1.7b` | 16/16 | 8/16 | 0/16 |
| `qwen3:4b` | 8/16 | 4/16 | 0/16 |

Hay 20 errores de contrato y 8 de JSON inválido. Se usó límite de 256 tokens para acotar el piloto, dos presupuestos de ubicación, semilla 42, temperatura cero y contexto 2048. Evidencia: [manifiesto](../../ai/reports/pilot-manifest.json), [48 muestras](../../ai/reports/pilot-samples.jsonl), [comando](benchmark.md). Las seis consultas históricas siguen intactas y no son comparables bajo este protocolo. No se utilizó el holdout.
