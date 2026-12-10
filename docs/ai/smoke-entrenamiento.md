# Smoke de LoRA: máximo ocho pasos en Qwen3-0.6B

Este comando verifica el camino de entrenamiento; **no mide calidad**. No abre Ollama, PostgreSQL, validación ni el holdout. Usa un snapshot local de Qwen3-0.6B en `safetensors`, sin ejecutar código remoto, y sólo el `train.jsonl` v1 que coincide con la huella versionada. La corrida queda acotada a un microbatch de una consulta, contexto 512, semilla 42 y LoRA `r=8` en `q_proj`/`v_proj`.

## Verificar sin pesos ni dependencias de ML

```bash
PYTHONPATH=backend/src python3 -m ai.training.smoke --train "$DATA/train.jsonl" --plan
PYTHONPATH=backend/src python3 -m unittest discover -s ai/tests -v
```

`DATA` es el directorio de [datasets v1](datasets.md). El smoke toma las primeras 16 filas del set de entrenamiento ya barajado; hasta ocho se consumen en orden. El prompt y el contexto no contribuyen a la pérdida; sólo los tokens de la respuesta JSON y su terminador se supervisan. Si supera el contexto, se detiene en vez de truncar el objetivo.

## Dos pasos y reanudación

Activá el ambiente Python 3.12 aislado de [especialización](especializacion.md). Cache, pesos, virtualenv y checkpoints deben estar sobre disco: en esta máquina `/tmp` es `tmpfs` de 7,5 GiB y la instalación de wheels CUDA se queda sin espacio allí. Usá un directorio dedicado en disco y no el virtualenv del backend. Si Docker ejecuta con un UID sin entrada en `/etc/passwd`, pasá `-e LOGNAME=transpamplona` y `-e TORCHINDUCTOR_CACHE_DIR=/work/inductor` apuntando a un volumen escribible. En PyTorch 2.8 no basta con configurar la caché: Inductor también calcula rutas por defecto consultando `getpass.getuser()`. No hace falta ejecutar como root. Confirmá CUDA con bfloat16. Descargá previamente el snapshot **público** `Qwen/Qwen3-0.6B` desde Hugging Face fijando una revisión exacta, en un directorio local `MODEL`. `RUN` debe ser una ruta nueva fuera de `MODEL`.

```bash
export PYTHONPATH=backend/src
python -m ai.training.smoke --train "$DATA/train.jsonl" --model-dir "$MODEL" --output "$RUN" --steps 2
python -m ai.training.smoke --train "$DATA/train.jsonl" --model-dir "$MODEL" --output "$RUN" --steps 3 --resume
```

Se guarda el adaptador, el estado del optimizador y del RNG y un `metrics.json` por checkpoint. El manifiesto fija huellas de datos, código y snapshot, versiones e hiperparámetros; una reanudación incompatible se rechaza. La memoria es el máximo de asignación y reserva de **PyTorch**, no el pico de uso total del equipo. Los checkpoints se publican como directorio completo para no confundir una escritura parcial con un paso reanudable. No reanudes desde checkpoints recibidos de terceros.

## Resultado observado

Qwen/Qwen3-0.6B `c1899de289a04d12100db370d81485cdf75e47ca`, Python 3.12.16, Torch 2.8.0+cu128, Transformers 4.56.2, PEFT 0.17.1, TRL 0.23.1 y bitsandbytes 0.48.2. CUDA 12.8 y bf16 funcionaron dentro del contenedor. Después de descargar el snapshot público, los dos comandos de entrenamiento corrieron con `--network none` y el repositorio y el dataset montados en sólo lectura.

| Paso | Pérdida | Tokens | Pico asignado / reservado (MiB) |
|---|---:|---:|---:|
| 1 | 0,9055 | 474 | 2807 / 2994 |
| 2 | 1,0300 | 478 | 2835 / 3836 |
| 3 (reanudado) | 0,9402 | 462 | 2761 / 2954 |

Los tres checkpoints tienen adaptadores con huellas distintas y estado del optimizador; el paso 3 se ejecutó en un proceso nuevo a partir del paso 2. El pico de PyTorch se reinicia por proceso. [Evidencia](../../ai/reports/lora-smoke.json), sin incluir pesos. Los checkpoints y el `uv.lock` de esta corrida permanecen en `/var/tmp/transpamplona-ai-smoke-env.lQJC7c` (`lora-smoke/` contiene los checkpoints). Un microchequeo separado cuantizó y des-cuantizó 256 valores bf16 con NF4 en CUDA (error absoluto medio 0,039125); eso verifica el kernel, no un entrenamiento QLoRA ni la viabilidad del 1.7B.

La rama no entrena 1.7B ni habilita QLoRA. Tres pasos no demuestran mejora ni generalización. Para atribuir una mejora al adaptador, compará base y adaptado con el mismo backend, precisión, prompt y conjunto congelado. Comparar directamente esta base BF16 con un tag Ollama cuantizado mezclaría entrenamiento y cuantización; evaluá GGUF por separado. El entrenamiento prolongado, la selección definitiva y cualquier despliegue quedan fuera del smoke y requieren sus puntos de revisión.
