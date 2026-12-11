# TransPamplona AI — decisión experimental v2

**No iniciar el entrenamiento definitivo ni habilitar el asistente en producción.** Ambos pilotos entrenaron en la RTX 4050, pero ninguno produjo una intención válida en las 16 consultas de validación. Para una próxima prueba acotada, Qwen3‑0.6B + LoRA BF16 es el candidato de trabajo por costo y margen de memoria; no es un ganador en calidad. Conservá Qwen3‑1.7B + QLoRA NF4 como alternativa técnicamente viable y Qwen3‑4B como referencia de clasificación, no como modelo listo para usar.

## Pilotos medidos en la RTX 4050 de 6141 MiB

Corridas secuenciales, red deshabilitada, sin modelos residentes en Ollama. Lote efectivo 1, contexto máximo 512, r=8, alfa 16, `q_proj`/`v_proj`, LR `2e-4`, semilla 42. Los dos tokenizadores pasaron el preflight de 24 ejemplos (máximo 356 tokens) sin truncar consultas ni etiquetas. El mismo modelo y precisión se usan antes/después de cada piloto; no se comparan estas pérdidas directamente con salidas cuantizadas de Ollama.

| Métrica | Qwen3‑0.6B LoRA BF16 | Qwen3‑1.7B QLoRA NF4, cómputo BF16 |
|---|---:|---:|
| Pasos completados / presupuesto | 8/8 | 2/2 |
| Parámetros entrenables | 1.146.880 | 1.605.632 |
| Tokens de entrenamiento observados | 311–353 | 311 |
| Tiempo por paso, mediana (mín.–máx.) | 0,106 s (0,096–0,261) | 0,471 s (0,376–0,566) |
| Tiempo de corrida con base y adaptador | 1 min 41 s | 3 min 30 s |
| PyTorch al último paso, asignada / reservada | 1171 / 2866 MiB | 1928 / 3572 MiB |
| PyTorch picos, asignada / reservada | 2389 / 2882 MiB | 2528 / 3614 MiB |
| GPU total y temperatura máximas muestreadas | 3451 MiB / 72,46 °C | 4183 MiB / 75,02 °C |
| Pérdida de validación, base → adaptador | 1,934 → 0,882 | 2,278 → 1,833 |
| JSON contractualmente válido, base → adaptador | 0/16 → 0/16 | 0/16 → 0/16 |
| Intención completa exacta, base → adaptador | 0/16 → 0/16 | 0/16 → 0/16 |

Pérdidas en pasos LoRA: `1,8418; 1,7259; 1,4878; 1,1609; 1,0245; 0,9185; 1,0225; 1,1129`. QLoRA: `2,0166; 2,1145`. Los pasos no procesan todos la misma consulta, así que la secuencia no mide una mejora puntual sobre un ejemplo fijo. La pérdida de validación se mide sobre las mismas respuestas de referencia antes/después; su descenso no demuestra generación correcta. Sin gramática de salida, ambos adaptadores aumentaron los JSON parseables (LoRA 0→5, QLoRA 6→9), pero siguieron fuera del esquema.

Ninguna corrida tuvo OOM ni pérdida no finita. La mayor lectura total QLoRA dejó **1958 MiB de margen** frente a 6141 MiB. Es margen en los instantes muestreados, no garantía para otros tamaños de lote, contextos o corridas largas. El primer arranque LoRA se detuvo antes de entrenar al superar el límite de tokens; se acortó sólo el prompt y se mantuvieron los 512 tokens y las etiquetas. Se conservaron ese fallo y las advertencias de generación, máscara de atención y checkpointing de Transformers/PyTorch. Conviene comprobar la máscara explícita y volver a fijar el protocolo antes de una comparación de calidad; no se cambiaron los resultados medidos.

**Estimación de entrenamiento, no ejecución:** con lote efectivo 1, 5.600 ejemplos y un paso por ejemplo, una época tendría aproximadamente **10 min LoRA** o **44 min QLoRA** de tiempo de pasos (`5600 × mediana`). No incluye carga, tokenización, guardado, validación ni cambios térmicos o de longitud. Ocho y dos pasos no forman una estimación fiable de duración total; una corrida larga requiere medir un bloque sostenido con configuración congelada antes de comprometer tiempo.

## CPU y calidad del benchmark

Los 2.592 pares configuración–consulta están completos, sin faltantes ni duplicados. Hubo **14/2400 exactos en GPU y 2/192 en CPU**. En las mismas 16 consultas con prompt especializado y razonamiento desactivado, CPU midió p50/p95 de **2,73/3,42 s** (0.6B), **5,42/7,70 s** (1.7B), y **10,96/15,03 s** (4B). Memoria residente reportada por Ollama: **745, 1569 y 2746 MiB**; VRAM cero. Esto es una medición local sin concurrencia de servicio. En CPU, 0.6B podría tener latencia útil para una prueba interactiva, pero no calidad demostrada; 4B es más apropiado como referencia fuera del flujo interactivo. No se proyecta un SLO de servidor desde esta muestra.

- [Matriz completa, calidad por campo y evidencias](resultados-benchmark-v2.md).
- [Distribución y auditoría semántica](auditoria-semantica-v2.md). Muestra humana: `.ai-lab/auditoria-semantica-v2/muestra-160.tsv`. Antes de etiquetar más, resolvé «¿quedan N cupos?» frente a «somos N», cuándo preguntar por cotas o datos opcionales, y la distinción entre una operación prohibida y una consulta ajena. Las particiones son disjuntas por plantilla, pero siguen siendo sintéticas y de la misma autoría. Para una nueva versión, usá ejemplos redactados independientemente y dejá intactas las particiones congeladas.

## Integración y alternativas

- **Prototipo web:** Chrome + PostgreSQL 18 + FastAPI + React + Ollama reales. Pasaron búsqueda (8 tarjetas concordantes) y tarifa; fallaron la fecha pedida, el filtro de disponibilidad en un seguimiento y la aclaración. La caída controlada pasó y conservó la consulta y el enlace manual. Guía exacta en `docs/ai/prototipo.md` de `feat/ai-web-prototype`; seis capturas y resultados en `.ai-lab/browser-v2/`.
- **Servicio HTTP:** la imagen Docker real arrancó y pasaron autenticación y health checks. Un `503` real rechazó la salida incompatible del 1.7B. Pruebas de fallas HTTP aisladas: salida inválida `503`, exceso de concurrencia `429`, deadline en 10,01 s y recuperación verificadas. No se sirvió un adaptador especializado; no se reintentó la revisión externa. Guía en `docs/ai/servicio-inferencia.md` de `feat/ai-inference-local` y evidencia en `.ai-lab/service-v2/`.
- **Próxima decisión, sin implementar ahora:** primero separar errores de formato, semántica y aplicación de filtros; comparar salida restringida con normalización determinista de fechas/horas y un flujo que pida aclaración ante datos ambiguos. No flexibilizar el validador para aceptar ventanas invertidas o campos inventados. Fijar criterios por categoría y exigir mejora consistente de extracción sobre base antes de elegir modelo, hacer una corrida más larga o abrir el holdout. Mantener flags apagados y fallback a búsqueda manual.

## Evidencia y versiones

| Rama | Commits de la validación |
|---|---|
| `feat/ai-corpus-v2` | `79f0d94` corpus, `48e9022` runner, `063413c` auditoría, `c49f05a` resultados |
| `feat/ai-web-prototype` | `93766da` prototipo, `8292e3b` smoke real y guía, `06a5848` sonda de aclaración |
| `feat/ai-inference-local` | `957c897` servicio, `51f40e5` verificaciones Docker |
| `feat/ai-training-smoke` | `4b23e4e` piloto, `0ab6368` instrumentación, `16d7fda` corrección de contexto; 21 pruebas offline |

`.ai-lab/training-v2/verified.json` registra la verificación de los 10 adaptadores/checkpoints, resultados, rutas, pesos base por SHA-256, commit, datos y lock. Revisiones base: 0.6B `c1899de289a04d12100db370d81485cdf75e47ca`, 1.7B `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`. Logs de los jobs 15–21 en `.ai-lab/evidencia-v2/jobs/`. El smoke original se conserva aparte en `.ai-lab/lora-smoke-v1/`, sin mover los originales. No se versionaron pesos; no hubo push, merge, despliegue, contratación de infraestructura, entrenamiento definitivo ni evaluación final.
