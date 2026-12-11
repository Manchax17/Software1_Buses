# TransPamplona — banco de voz local (sin integración web)

## Versiones e integridad

Python **3.12.13**, `faster-whisper==1.2.1`, `ctranslate2==4.9.2`, `av==17.0.1`, `piper-tts==1.9.0`, `onnxruntime==1.32.0`. El lock con hashes seleccionó ruedas Linux x86‑64; `uv pip check` pasó con 25 paquetes. PyAV 19.0.2 aparentaba ser compatible según los metadatos, pero la decodificación abortó con `TypeError: open() got an unexpected keyword argument 'metadata_errors'`. Se fijó 17.0.1 y se volvió a decodificar el mismo WAV, sin tocar el backend. Se conserva el lock fallido para el diagnóstico.

`.ai-lab/voice-runtime/models` contiene Faster-Whisper Base (`ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`) y Small (`536b0662742c02347bc0e980a01041f333bce120`), multilingües, licencia MIT en sus fichas. Piper: `es_MX-ald-medium` y `es_ES-davefx-medium` (`b955d4c0b44d917ff51af8cd5710545f874ccc54` de `rhasspy/piper-voices`). Fichas Unlicense y CC0 para **sus datos**, base `rdh` CC0; no se establece redistribución de pesos. Motor Piper GPL-3.0-or-later. `weights-plan.json` contiene hashes de origen comprobados antes de la descarga (LFS SHA-256 y Git blob SHA-1 según el archivo); `weights-verified.json` añade SHA-256 local. No hubo instalación global, CUDA, drivers, audio de usuarios ni APIs de inferencia externas.

## STT: 24 muestras iguales por brazo

12 textos nuevos, dos realizaciones acústicas por texto: WAV de eSpeak NG 1.52.0 `es-419` (150/170 palabras/min) y **el mismo WAV** con ruido sintético suavizado a 12 dB SNR activo. Total 141,8 s por brazo. No es una grabación de español colombiano natural ni ruido ambiente real. Gold y hashes en `recordings-synthetic/manifest.json`, congelados antes de inferir. Ambos modelos con CPU INT8, cuatro hilos, `es`, beam 5, sin VAD, serial y sin contexto previo. Procesos independientes sobre Ryzen 5 8645HS. WER/CER microagregados sin puntuación, mayúsculas o diacríticos; CER excluye espacios. Las diferencias entre escribir números y deletrearlos pueden contar como error léxico. Las inserciones permiten WER >100%.

| Métrica | Base | Small |
|---|---:|---:|
| WER total | 150,3% | 32,8% |
| CER total | 66,2% | 17,4% |
| WER limpio / ruido | 176,2% / 124,4% | 34,9% / 30,8% |
| CER limpio / ruido | 95,1% / 37,4% | 16,6% / 18,1% |
| Todas las señales esperadas reconocidas, limpio / ruido | 0/12 / 0/12 | 3/12 / 1/12 |
| p50 / p95 de transcripción | 601 / 2.631 ms | 1.433 / 1.628 ms |
| Tiempo total transcribiendo / CPU acumulada | 20,30 s / 40,92 s | 34,77 s / 77,48 s |
| Núcleos efectivos medios / RSS máximo del proceso | 2,02 / 336 MiB | 2,23 / 621 MiB |
| Carga del modelo (fuera de percentiles) | 416 ms | 634 ms |

Criterio conservador: comprobar cada rol de ciudad, fecha, hora, grupo, disponibilidad, precio o negación contra las expresiones y equivalencias predeclaradas. Es **presencia de las señales**, no garantía de que no se agregó otra ni de éxito en una búsqueda. No se invocaron Qwen, herramientas ni PostgreSQL. `reports/stt-*.json` identifica las 24 transcripciones, el resultado por campo, CPU y latencia, más los falsos negativos del criterio (p. ej. `29 mil` es equivalente a `veintinueve mil` aunque no estaba en esa regla original). La diferencia de WER con ruido no prueba que el ruido ayude: Base introduce repeticiones y sustituciones incluso en limpio.

| Señales | Base | Small |
|---|---:|---:|
| Ciudad de origen / destino | 2/22 y 2/22 | 10/22 y 9/22 |
| Fecha explícita / relativa | 0/4 y 2/8 | 3/4 y 6/8 |
| Grupo / mínimo de sillas | 3/8 y 0/4 | 5/8 y 1/4 |
| Presupuesto por pasaje / presupuesto total | 2/4 y 0/2 | 1/4 y 2/2 |
| Corrección de ciudad / regionalismo exacto | 0/2 y 0/6 | 0/2 y 0/6 |

Ejemplo: Small transcribió exactamente la fecha `15 de diciembre de 2026` y el trayecto Pamplona → Cúcuta en ambas versiones de R05. También confundió «mañana» con «maya» y perdió ciudades en varias consultas. **Small es el candidato para la siguiente prueba**, por los resultados, no por su tamaño; ninguno demuestra fidelidad suficiente para enviar automáticamente una transcripción. Una ronda futura debe usar hablantes colombianos voluntarios con consentimiento o voces sintéticas independientes y mejor pronunciadas, y evaluar filtros aplicados, no solo texto.

## TTS: cinco textos ficticios, dos voces

Archivo de entrada común: `answers-fictional.json`. Fecha, hora y precio se prepararon verbalizados; **no** corrió un normalizador integrado ni se modificó un dato operativo. Ambos con ONNX `CPUExecutionProvider`, intra-op 4, inter-op 1. Primera corrida preservada (`reports/tts-es*.json`): el ORT predeterminado usó más de cuatro núcleos efectivos pese a la afinidad inicial. La tabla usa la verificación controlada posterior, mismos textos y pesos. Todas las muestras finales son WAV PCM mono 22.050 Hz; cada voz tuvo 12 muestras individuales en el límite de escala en el conjunto, sin evaluación perceptual.

| Voz | p50 / p95 síntesis a WAV completo | CPU total / núcleos medios | RSS pico | Audio generado |
|---|---:|---:|---:|---:|
| `es_MX-ald-medium` | 235 / 309 ms | 4,47 s / 3,76 | 328 MiB | 46,59 s |
| `es_ES-davefx-medium` | 192 / 241 ms | 3,75 s / 3,84 | 259 MiB | 40,27 s |

Son cinco observaciones por voz (p95 es el máximo), sin tiempo hasta el primer audio audible ni latencia de navegador. No se verificó naturalidad/claridad por escucha ciega; no se elige voz por país ni solo por rapidez. Las dos pueden oírse desde el [índice de muestras](listen-controlled/README.md).

## Repetición, sin sobrescribir la evidencia

Desde el checkout principal, con el venv ya instalado, copiá el ejecutor a una carpeta persistente nueva del mismo laboratorio y enlazá las mismas entradas:

```bash
lab="$PWD/.ai-lab/voice-runtime"
run=$(mktemp -d "$lab/replay.XXXXXX")
cp "$lab/bench.py" "$run/"
for item in recordings-synthetic answers-fictional.json models; do
  ln -s "$lab/$item" "$run/$item"
done
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1
"$lab/.venv/bin/python" "$run/bench.py" stt base
"$lab/.venv/bin/python" "$run/bench.py" stt small
"$lab/.venv/bin/python" "$run/bench.py" tts es_MX-ald-medium
"$lab/.venv/bin/python" "$run/bench.py" tts es_ES-davefx-medium
```

Para escuchar sin integración: `python3 -m http.server 8765 --bind 127.0.0.1 --directory .ai-lab/voice-runtime/listen-controlled`; abrir `http://127.0.0.1:8765/`. Ctrl+C detiene ese servidor. No usar este servidor para tráfico real ni publicar audios o modelos. El lanzador web con voz, el micrófono y la prueba de extremo a extremo en Chrome siguen condicionados a la rama publicada del harness.
