# Antes del entrenamiento: pila candidata y criterios del smoke

**Resolución e inicialización del driver comprobadas; entrenamiento con PyTorch no comprobado.** `uv pip compile` resolvió wheels para Python 3.12 y Linux x86-64, sin instalar nada: `torch==2.8.0+cu128`, `transformers==4.56.2`, `peft==0.17.1`, `trl==0.23.1`, `bitsandbytes==0.48.2`, `nvidia-cuda-runtime-cu12==12.8.90`. Es una pila candidata para un ambiente aislado, no una recomendación para cambiar el Python de CachyOS o CUDA Toolkit 13.5. Una resolución exitosa no demuestra que las bibliotecas importen ni que el entrenamiento funcione. En `python:3.12-slim`, lanzado sin red, con `--gpus all` y sin descargar imágenes, `cuInit` y `cuDeviceGetCount` confirmaron una GPU visible (Python 3.12.16, API del driver CUDA 13.5). Esta prueba no carga PyTorch, bitsandbytes ni pesos.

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

Usar el índice CUDA como fuente general produjo un conflicto observable: su `requests==2.28.1` no cubre el requisito de `datasets` que necesita TRL. Se restringió ese índice a `torch` y quedó PyPI para las demás dependencias. Fuentes: [PyTorch](https://pytorch.org/get-started/locally/), [bitsandbytes](https://huggingface.co/docs/bitsandbytes/main/en/installation), [guía de entrenamiento de Qwen](https://qwen.readthedocs.io/en/latest/training/unsloth.html). Todavía no hay prueba de compatibilidad bajo Python 3.14 ni instalación de este conjunto.

## Puerta de decisión

1. Revisar una muestra de cada familia del corpus y los errores de desarrollo. Distinguir errores de etiqueta, de extracción y de aritmética de fechas. No usar `test.jsonl` para ese ajuste.
2. En un ambiente aislado fijado, probar imports, `torch.cuda.is_available()`, una operación CUDA y NF4 si se ensaya QLoRA. Registrar versiones realmente cargadas y memoria libre antes de iniciar; no inferir que el stack se ejecutó desde la versión de `nvcc`.
3. Con base Qwen3-0.6B y revisión exacta de los pesos, correr una prueba corta de LoRA; usar QLoRA si el perfil de memoria lo justifica y NF4 pasa. Medir pérdida, RAM/VRAM pico, checkpoint y reanudación. Para 1.7B, primero un smoke con microbatch 1 y contexto acotado: el tamaño de pesos cuantizados no incluye activaciones, estados, contexto ni memoria ocupada por el sistema. No asegurar que cabe en 6 GiB.
4. **Antes de la corrida prolongada:** revisar corpus, matriz de métricas, humo de GPU y presupuesto. Evaluar con el mismo conjunto de desarrollo/validación y settings tanto modelos base como adaptados. El holdout sólo se ejecuta una vez fijados candidato y protocolo.
5. **Antes de selección y despliegue:** demostrar una mejora frente a la línea base sin degradar rechazo de acciones ni datos anclados; luego caracterizar GGUF respecto al modelo especializado. Servicio autenticado, con límites y degradación. Producción y cualquier infraestructura pagada requieren autorización aparte.

No se entrenaron pesos, no se generaron checkpoints y no se aprovisionó nada en AWS ni Oracle Cloud durante esta etapa.
