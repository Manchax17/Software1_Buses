# Checkpoints locales, sin pesos en Git

El laboratorio persistente es `.ai-lab/` en el checkout principal. Está ignorado por Git. Se copia el checkpoint junto con su configuración y estado de reanudación; no se elimina el original en `/var/tmp`. Copiar sólo corridas propias: el proceso no carga archivos de PyTorch ni ejecuta los pesos.

```bash
ENV=/var/tmp/transpamplona-ai-smoke-env.lQJC7c
python3 -m ai.artifacts --source "$ENV/lora-smoke" \
  --report /tmp/transpamplona-ai-train.VAv5rZ/ai/reports/lora-smoke.json \
  --lock "$ENV/uv.lock" --dataset v1 --name lora-smoke-v1 \
  --commit "$(git rev-parse 1c304a5)"
git check-ignore .ai-lab/lora-smoke-v1/manifest.json
```

La corrida `lora-smoke-v1` ya se copió y verificó. El comando rechaza sobrescribir un nombre de corrida; sólo publica el directorio después de verificar las huellas contra la evidencia y comprobar la copia. `manifest.json` registra modelo base, revisión y huellas de snapshot, versión/huella de datos, hiperparámetros, commit, lock de dependencias, rutas relativas de adaptadores y resultados con pérdidas y mediciones. El lock y los tres estados de reanudación están junto al manifiesto; no se añaden a Git.
