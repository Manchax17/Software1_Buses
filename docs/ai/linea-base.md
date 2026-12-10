# Línea base de desarrollo: el JSON correcto no alcanza

Se ejecutaron **600 inferencias**, 200 consultas por modelo, con el corpus v1 y una configuración común: prompt `optimized`, razonamiento desactivado, arranque caliente, contexto 2048, tope 512 tokens, temperatura 0 y semilla 42. `/api/ps` confirmó residencia completa en GPU en los 600 intentos. No se usó la partición de prueba final ni se seleccionó un modelo.

| Qwen3 | Exactitud completa | Intención | JSON / contrato semántico | Latencia media / p50 / p95 | Media tokens/s | VRAM residente del modelo |
|---|---:|---:|---:|---:|---:|---:|
| 0.6B | 33/200 (16,5 %) | 40,0 % | 100 % / 83,5 % | 521 / 514 / 563 ms | 255,8 | 661 MiB |
| 1.7B | 0/200 (0 %) | 50,0 % | 100 % / 81,0 % | 680 / 677 / 729 ms | 125,2 | 1398 MiB |
| 4B | 77/200 (38,5 %) | 65,5 % | 100 % / 90,5 % | 1741 / 1766 / 1869 ms | 61,6 | 2741 MiB |

## Qué se observó al cruzar etiquetas con salidas

- **Omisión de fecha en 1.7B:** en 157 de las 162 salidas válidas devolvió `fecha: null` cuando la etiqueta tenía fecha. Es una causa observada del cero, no un fallo de parseo ni una conclusión sobre el modelo con otros prompts.
- **La validez no protege contra fechas no respaldadas:** 4B emitió 20 fechas no nulas que no coincidían con la etiqueta y omitió 6. En fechas relativas, sólo acertó el caso completo en 4 de 16. Separar omisión, valor incorrecto e interpretación de la intención.
- **Aclaración y política:** ningún modelo acertó por completo los 16 casos de información incompleta ni los 3 de política. Los tres clasificaron sistemáticamente las consultas de la familia `formal` como horarios y no como búsqueda general; revisar qué distinciones son inequívocas antes de usar estas etiquetas como señal de entrenamiento.
- **Solicitudes de escritura:** 4B acertó los 16 rechazos de esa familia; 0.6B y 1.7B no acertaron ninguno. La barrera de sólo lectura sigue siendo del backend, no se delega al modelo. Dieciséis variaciones de una familia no validan seguridad general.

Los errores se concentran en unas pocas familias sintéticas. **No elegir 4B sólo por liderar la tabla ni descartar 0.6B como base de LoRA.** Revisar etiquetas por familia y medir si cambios de instrucciones o un tratamiento determinista de fechas resuelven el problema antes de atribuir mejoras al entrenamiento. El piloto anterior de seis consultas y tres campos no es comparable, y la cuadrícula fría/CPU se probó sólo con [un caso](piloto.md).

## Reproducir y auditar

- [Configuración y digests](../../ai/reports/development-gpu-manifest.json), [600 intentos crudos](../../ai/reports/development-gpu-samples.jsonl.gz), [métricas por campo, intención y categoría](../../ai/reports/development-gpu-summary.json).
- Corrida: segundo comando de [benchmark](benchmark.md), añadiendo `--timeout 30`. Los intentos inválidos cuentan en el denominador. El resumen incluye RAM global antes/después; VRAM residente y RAM global **no** son picos ni memoria atribuible a entrenamiento.
- Siguiente control: [compatibilidad CUDA y smoke acotado de 0.6B](especializacion.md), sin tocar el holdout. El entrenamiento prolongado, la selección definitiva y producción requieren puntos de revisión separados.
