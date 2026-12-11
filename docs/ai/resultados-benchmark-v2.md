# Resultados del benchmark v2 — job-15

La matriz salió con código 0 en 1 h 39 min. Se verificaron 2.400 observaciones en GPU y 192 en CPU: cada par configuración–ID previsto está una sola vez, las etiquetas y puntuaciones se cotejaron con el desarrollo versionado y el resumen coincide con las observaciones. Cero errores de transporte, ubicaciones inesperadas o finales por límite de tokens. No se consultó la prueba final.

| Resultado | GPU (2400) | CPU (192) |
|---|---:|---:|
| Exacto | 14 | 2 |
| Válido pero extracción incorrecta | 330 | 29 |
| JSON válido pero semántica fuera del contrato | 1629 | 127 |
| Representación fuera del esquema | 27 | 2 |
| JSON no parseable (respuesta vacía) | 400 | 32 |

Las 432 respuestas vacías son de 4B con razonamiento activado, en ambos prompts. Ollama marcó `stop`, no `length`; eso no identifica por qué quedaron vacías. Entre los rechazos semánticos de GPU hubo 1201 combinaciones incompatibles, 398 ventanas de salida invertidas, 26 rutas con origen y destino iguales, dos ventanas de llegada invertidas y dos fechas inexistentes. No se infiere que el modelo sea intrínsecamente incapaz: se midió esta combinación de tags, prompts, formato v2 y Ollama.

## Matriz completa

`Exactos/válidos` son conteos distintos sobre el mismo denominador (200 en GPU, 16 en CPU). «Int.» exige intención correcta dentro de un objeto contractualmente válido. Latencias de punta a punta por solicitud caliente. La velocidad es p50 de tokens generados por segundo; VRAM y memoria residente son mediciones del modelo en Ollama, no picos del dispositivo.

| Dispositivo | Qwen3 | Prompt | Razonamiento | Exactos / válidos | Int. | p50 / p95 (s) | tok/s p50 | Residente / VRAM (MiB) |
|---|---|---|---|---:|---:|---:|---:|---:|
| GPU | 0.6b | basic | off | 9 / 20 | 10.0% | 1.29 / 1.41 | 155.5 | 661 / 661 |
| GPU | 0.6b | basic | on | 0 / 0 | 0.0% | 1.18 / 1.36 | 160.6 | 661 / 661 |
| GPU | 0.6b | specialized | off | 1 / 141 | 28.5% | 0.88 / 0.95 | 206.8 | 661 / 661 |
| GPU | 0.6b | specialized | on | 2 / 44 | 11.5% | 0.85 / 0.97 | 200.4 | 661 / 661 |
| GPU | 1.7b | basic | off | 0 / 0 | 0.0% | 1.86 / 2.09 | 100.1 | 1398 / 1398 |
| GPU | 1.7b | basic | on | 0 / 0 | 0.0% | 1.68 / 1.82 | 97.9 | 1398 / 1398 |
| GPU | 1.7b | specialized | off | 0 / 0 | 0.0% | 1.54 / 1.64 | 112.6 | 1398 / 1398 |
| GPU | 1.7b | specialized | on | 0 / 0 | 0.0% | 1.40 / 1.56 | 112.4 | 1398 / 1398 |
| GPU | 4b | basic | off | 0 / 0 | 0.0% | 3.46 / 3.68 | 55.1 | 2741 / 2741 |
| GPU | 4b | basic | on | 0 / 0 | 0.0% | 3.45 / 3.77 | 55.2 | 2741 / 2741 |
| GPU | 4b | specialized | off | 2 / 139 | 68.0% | 2.67 / 2.86 | 59.1 | 2741 / 2741 |
| GPU | 4b | specialized | on | 0 / 0 | 0.0% | 2.68 / 2.87 | 59.0 | 2741 / 2741 |
| CPU | 0.6b | basic | off | 1 / 2 | 12.5% | 3.38 / 3.85 | 55.4 | 745 / 0 |
| CPU | 0.6b | basic | on | 0 / 0 | 0.0% | 2.79 / 3.38 | 61.7 | 745 / 0 |
| CPU | 0.6b | specialized | off | 1 / 14 | 25.0% | 2.73 / 3.42 | 60.6 | 745 / 0 |
| CPU | 0.6b | specialized | on | 0 / 3 | 12.5% | 2.90 / 3.83 | 51.4 | 745 / 0 |
| CPU | 1.7b | basic | off | 0 / 0 | 0.0% | 6.79 / 10.18 | 26.9 | 1569 / 0 |
| CPU | 1.7b | basic | on | 0 / 0 | 0.0% | 6.02 / 7.06 | 26.8 | 1569 / 0 |
| CPU | 1.7b | specialized | off | 0 / 0 | 0.0% | 5.42 / 7.70 | 31.3 | 1569 / 0 |
| CPU | 1.7b | specialized | on | 0 / 0 | 0.0% | 4.72 / 5.85 | 33.1 | 1569 / 0 |
| CPU | 4b | basic | off | 0 / 0 | 0.0% | 10.79 / 13.91 | 17.4 | 2746 / 0 |
| CPU | 4b | basic | on | 0 / 0 | 0.0% | 11.95 / 13.60 | 15.2 | 2746 / 0 |
| CPU | 4b | specialized | off | 0 / 12 | 75.0% | 10.96 / 15.03 | 14.6 | 2746 / 0 |
| CPU | 4b | specialized | on | 0 / 0 | 0.0% | 10.07 / 14.51 | 15.2 | 2746 / 0 |

## Categorías y campos

Los aciertos completos aparecieron sólo en `salida` (13 GPU, 1 CPU) y `ventanas` (1 GPU, 1 CPU). Ningún perfil resolvió de forma exacta la muestra de aclaraciones o políticas. El desglose de los 24 perfiles, con exactitud por categoría, exactitud por campo, aciertos cuando el valor esperado no es nulo y errores, está en `.ai-lab/benchmark-v2-verification/comparison.tsv`; `report.json` agrega precisión, recall, F1 y distribuciones completas.

| Campo (valor esperado no nulo) | 0.6B especializado sin razonar, GPU | 4B especializado sin razonar, GPU |
|---|---:|---:|
| `intencion` | 57/200 | 136/200 |
| `origen` | 54/162 | 130/162 |
| `destino` | 80/162 | 130/162 |
| `fecha` | 82/162 | 108/162 |
| `desde` | 26/26 | 26/26 |
| `hasta` | 15/26 | 26/26 |
| `pasajeros` | 1/25 | 18/25 |
| `tarifa_maxima_cop` | 1/12 | 12/12 |
| `politica` | 0/12 | 0/12 |
| `faltantes` | 128/200 | 139/200 |
| `llegada_desde` | 14/26 | 14/26 |
| `llegada_hasta` | 14/26 | 14/26 |

## CPU frente a GPU sobre las mismas 16 consultas

Para el prompt especializado sin razonamiento, las p50 CPU/GPU resultaron **2.73/0.87 s** (0.6B), **5.42/1.53 s** (1.7B) y **10.96/2.67 s** (4B). P95 CPU: **3.42 / 7.70 / 15.03 s**. Se observó VRAM cero en todas las celdas CPU, memoria residente p50 de **745 / 1569 / 2746 MiB** respectivamente. Son medidas de esta máquina y sólo 16 consultas por celda, no proyecciones para otro servidor ni benchmarks de concurrencia. La RAM usada por todo el sistema se guarda aparte; no equivale al consumo incremental de Ollama.

El 4B especializado sin razonar lideró en intención (68% en GPU y 75% en la pequeña muestra CPU), pero sólo logró 2/200 salidas completamente correctas en GPU. No hay candidato validado para integración operativa con v2. Mejorar formato y etiquetas antes de evaluar calidad de especialización.

## Evidencia original

Los manifiestos, registros y resúmenes de `.ai-lab/benchmark-v2-{gpu,cpu}` no se sobrescribieron. El verificador local es `.ai-lab/verify-benchmark-v2.py`; escribe un directorio nuevo de verificación. Sus archivos `report.json` y `non_exact_or_incomplete.tsv` conservan huellas y errores por fila. SHA-256 de los originales:

| Corrida | Archivo | SHA-256 |
|---|---|---|
| gpu | `manifest.json` | `072de97c1af6ccbec34971af878ba385d451e47517668ee02e0033eeb3d77e51` |
| gpu | `samples.jsonl` | `e26ed78261c19d0841c308abe5712ed04ae4e8cbcdc6695074778abb5220564f` |
| gpu | `summary.json` | `dc72898d06304a7f86652a6b4ee0504432ad30816b8967d0982c67098bf45d92` |
| cpu | `manifest.json` | `b6978a9a4e730db1b4dbda9e9cca747f363ba1bb46b0ceca3dda4a5f0a44b2d9` |
| cpu | `samples.jsonl` | `ecfb638e10d8a1c75a9fe17173015018584f8474ca747411126845dd37539e53` |
| cpu | `summary.json` | `8cf07843375d1246d5e0825a40ab2a2fc7182bad34decd9dd09b4299b1b2570c` |
