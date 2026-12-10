# Antes del entrenamiento: pila candidata y criterios del smoke

**La pila aislada ejecutó un smoke LoRA en GPU; no hay entrenamiento prolongado ni mejora demostrada.** `uv pip compile` resolvió wheels para Python 3.12 y Linux x86-64, sin instalar nada: `torch==2.8.0+cu128`, `transformers==4.56.2`, `peft==0.17.1`, `trl==0.23.1`, `bitsandbytes==0.48.2`, `nvidia-cuda-runtime-cu12==12.8.90`. Es una pila candidata para un ambiente aislado, no una recomendación para cambiar el Python de CachyOS o CUDA Toolkit 13.5. Una resolución exitosa no demuestra que las bibliotecas importen ni que el entrenamiento funcione. En `python:3.12-slim`, lanzado sin red, con `--gpus all` y sin descargar imágenes, `cuInit` y `cuDeviceGetCount` confirmaron una GPU visible (Python 3.12.16, API del driver CUDA 13.5). Esta prueba no carga PyTorch, bitsandbytes ni pesos.

## Reproducir la resolución

En un directorio de prueba nuevo, guardá este `pyproject.toml` y corré `uv pip compile pyproject.toml --python-version 3.12 --python-platform x86_64-unknown-linux-gnu --no-build --output-file resolved.txt`.

```toml
[project]
name = "transpamplona-ai-training-probe"
version = "0.1.0"
requires-python = ">=3.12,<3.13"
dependencies = ["torch==2.8.0+cu128", "transformers==4.56.2", "peft==0.17.1", "trl==0.23.1", "bitsandbytes==0.48.2"]

[tool.uv.sources]
torch = { index = "pytorch-cu128" }

[[tool.uv.index]]
name = "pytorch-cu128"
url = "https://download.pytorch.org/whl/cu128"
explicit = true
```

Usar el índice CUDA como fuente general produjo un conflicto observable: su `requests==2.28.1` no cubre el requisito de `datasets` que necesita TRL. Se restringió ese índice a `torch` y quedó PyPI para las demás dependencias. Fuentes: [PyTorch](https://pytorch.org/get-started/locally/), [bitsandbytes](https://huggingface.co/docs/bitsandbytes/main/en/installation), [guía de entrenamiento de Qwen](https://qwen.readthedocs.io/en/latest/training/unsloth.html). No se probó compatibilidad bajo Python 3.14. El conjunto se instaló y probó en el contenedor Python 3.12.16, sin modificar el entorno global.

## Puerta de decisión

1. Revisar una muestra de cada familia del corpus y los errores de desarrollo. Distinguir errores de etiqueta, de extracción y de aritmética de fechas. La auditoría de v1 (sólo entrenamiento y desarrollo) detectó una única fecha de referencia, ningún ejemplo con `hasta`, aclaraciones etiquetadas sólo por falta de `origen` y apenas tres políticas por partición. No usaría v1 para una corrida prolongada: antes, versionar familias que cubran esos casos sin cambiar la evidencia v1 ni usar `test.jsonl` para el ajuste.
2. En un ambiente aislado fijado, probar imports, `torch.cuda.is_available()`, una operación CUDA y NF4 si se ensaya QLoRA. Registrar versiones realmente cargadas y memoria libre antes de iniciar; no inferir que el stack se ejecutó desde la versión de `nvcc`.
3. Con base Qwen3-0.6B y revisión exacta de los pesos, correr una prueba corta de LoRA; usar QLoRA si el perfil de memoria lo justifica y NF4 pasa. Medir pérdida, RAM/VRAM pico, checkpoint y reanudación. Para 1.7B, primero un smoke con microbatch 1 y contexto acotado: el tamaño de pesos cuantizados no incluye activaciones, estados, contexto ni memoria ocupada por el sistema. No asegurar que cabe en 6 GiB.
4. **Antes de la corrida prolongada:** revisar corpus, matriz de métricas, humo de GPU y presupuesto. Evaluar con el mismo conjunto de desarrollo/validación y settings tanto modelos base como adaptados. El holdout sólo se ejecuta una vez fijados candidato y protocolo.
5. **Antes de selección y despliegue:** demostrar una mejora frente a la línea base sin degradar rechazo de acciones ni datos anclados; luego caracterizar GGUF respecto al modelo especializado. Servicio autenticado, con límites y degradación. Producción y cualquier infraestructura pagada requieren autorización aparte.

## Evidencia posterior al preflight

`feat/ai-training-smoke` (`1c304a5`) contiene el script, las pruebas y el informe `ai/reports/lora-smoke.json`. En Qwen3-0.6B se hicieron dos pasos LoRA y se reanudó al tercero, con pérdidas finitas (0,9055; 1,0300; 0,9402) y un pico reservado por el asignador de PyTorch de 3836 MiB. El tamaño residente de Ollama no se usa para estimar un pico de entrenamiento. NF4 cuantizó y des-cuantizó un tensor bf16 en CUDA; **1.7B con QLoRA no se entrenó**. No se evaluaron los adaptadores con el benchmark y no se eligió un candidato final. No se aprovisionó nada en AWS ni Oracle Cloud.

La instalación necesitó almacenamiento en disco en lugar del `tmpfs` de `/tmp` y `LOGNAME` más una caché explícita de Torch para el UID no registrado del contenedor. La preparación descargó dependencias y el snapshot público; los pasos de entrenamiento se hicieron sin red, con datos y código en sólo lectura. No se incluyen pesos ni checkpoints en Git.
