# Piloto de entrenamiento v2

Usá la pila CUDA ya verificada en [el smoke v1](smoke-entrenamiento.md). No se modifica ni reanuda esa corrida. El piloto hace ocho pasos como máximo en 0.6B (LoRA BF16 y QLoRA NF4 con cómputo BF16) y dos en 1.7B (QLoRA). Usa lote 1, contexto 512, pérdida sólo en la respuesta, LoRA r=8 en `q_proj` y `v_proj` y semilla 42. No hay offload a CPU. Lee por SHA-256 `train.jsonl` y `validation.jsonl`; no abre la prueba final.

Cada corrida mide antes y después **las mismas 16 filas** de validación (una por categoría), con el mismo modelo base, motor, precisión, prompt y generación greedy sin gramática JSON. El primer arranque rechazó `train-00006` con el prompt largo del benchmark, antes de entrenar. El prompt propio del piloto es más corto; con los dos tokenizadores reales se verificaron 24 ejemplos sin truncamiento, de hasta 356 tokens. El contexto sigue limitado a 512 y no se recortan la consulta ni la etiqueta. Antes se desactiva el adaptador. Exactitud, pérdida y errores describen sólo esta muestra sintética. No se compara este protocolo con la inferencia Ollama cuantizada como si el motor, formato y precisión fueran iguales.

El piloto detiene el proceso ante pérdida o gradiente no finitos, error CUDA, 84 °C o 5900 MiB (o menos de 150 MiB de margen). Temperatura/uso total de GPU son lecturas entre pasos y ejemplos, no picos continuos. PyTorch reporta picos asignado y reservado; el tiempo por paso excluye guardar el checkpoint. Guarda adaptadores y estado en un directorio nuevo fuera de Git, junto con manifiesto y resultados crudos. No lanza el entrenamiento definitivo.

## Ejecución con el entorno aislado existente

Ejecutá desde la raíz de `feat/ai-training-smoke`. Confirmá que la matriz Ollama no esté ejecutándose y que `curl -fsS http://127.0.0.1:11434/api/ps` devuelva una lista vacía. `MAIN` es el checkout principal con `.ai-lab/corpus-v2` ya generado. Se usa el contenedor del smoke, que exporta `LOGNAME` para la identidad numérica y monta sólo los dos conjuntos necesarios:

```bash
MAIN=/home/manchax/SOFTWARE_BUSES/RepositorioGitHub
STACK=/var/tmp/transpamplona-ai-smoke-env.lQJC7c
LAB="$MAIN/.ai-lab/training-v2"
mkdir -p "$LAB"
cp -n "$STACK/uv.lock" "$LAB/dependencies.lock"
cmp "$STACK/uv.lock" "$LAB/dependencies.lock"

run_profile() {
  local profile=$1 steps=$2 snapshot=$3 revision=$4
  timeout --kill-after=15s 11m docker run --rm --pull never --network none --gpus all --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$STACK,dst=/work" \
    --mount "type=bind,src=$PWD,dst=/src,readonly" \
    --mount "type=bind,src=$MAIN/.ai-lab/corpus-v2/train.jsonl,dst=/data/train.jsonl,readonly" \
    --mount "type=bind,src=$MAIN/.ai-lab/corpus-v2/validation.jsonl,dst=/data/validation.jsonl,readonly" \
    --mount "type=bind,src=$LAB,dst=/lab" --workdir /src \
    -e HOME=/work -e LOGNAME=transpamplona -e TORCHINDUCTOR_CACHE_DIR=/work/inductor \
    -e HF_HOME=/work/hf -e HF_HUB_OFFLINE=1 -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/src/backend/src \
    python:3.12-slim /work/.venv/bin/python -m ai.training.pilot --profile "$profile" --steps "$steps" \
    --data /data --model-dir "$snapshot" --revision "$revision" --commit "$(git rev-parse HEAD)" --output "/lab/$profile"
}
run_profile lora-06 8 /work/model "$(< "$STACK/model-revision.txt")"
run_profile qlora-06 8 /work/model "$(< "$STACK/model-revision.txt")"
```

Para el caso 1.7B, obtené primero el SHA público y descargá por ese SHA en una operación separada del entrenamiento. El contenedor de inferencia no necesita red:

```bash
docker run --rm --pull never --user "$(id -u):$(id -g)" --mount "type=bind,src=$STACK,dst=/work" \
  --workdir /work -e HOME=/work -e HF_HOME=/work/hf -e HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
  -e HF_HUB_DISABLE_XET=1 -i python:3.12-slim /work/.venv/bin/python - <<'PY'
from pathlib import Path
from huggingface_hub import HfApi, snapshot_download
repo = 'Qwen/Qwen3-1.7B'
revision = HfApi().model_info(repo, token=False).sha
assert len(revision) == 40
snapshot_download(repo, revision=revision, local_dir='/work/model-17', token=False,
                  allow_patterns=['*.json', '*.safetensors', '*.txt', 'LICENSE'])
Path('/work/model-17-revision.txt').write_text(revision + '\n')
PY
run_profile qlora-17 2 /work/model-17 "$(< "$STACK/model-17-revision.txt")"
```

Pruebas sin pesos ni Docker: `PYTHONPATH=backend/src python3 -m unittest discover -s ai/tests -v`.
