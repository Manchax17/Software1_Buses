# Benchmark controlado del desarrollo v2

Usá Ollama local y sin otros clientes durante la medición. El comando verifica el SHA-256 de `development.jsonl` antes de contactar Ollama; no admite entrenamiento, validación ni prueba final. Conserva las corridas del benchmark v1.

```bash
PYTHONPATH=backend/src python3 -m ai.benchmark_v2 --dataset .ai-lab/corpus-v2/development.jsonl \
  --output .ai-lab/benchmark-v2-gpu --device auto
PYTHONPATH=backend/src python3 -m ai.benchmark_v2 --dataset .ai-lab/corpus-v2/development.jsonl \
  --output .ai-lab/benchmark-v2-cpu --device cpu --limit 16
```

Cada corrida compara Qwen3 0.6B, 1.7B y 4B × prompt básico y especializado × razonamiento desactivado/activado. GPU mide las 200 consultas (2.400 intentos); CPU las primeras 16, una por categoría (192 intentos). Compará CPU y GPU por ID en las 16 consultas compartidas, no por los agregados de tamaños distintos. El presupuesto de generación de 512 tokens incluye razonamiento. El calentamiento se excluye y se confirma la descarga entre celdas. `auto` exige modelo íntegro en GPU, `cpu` exige VRAM cero observada por Ollama; una ubicación inesperada cuenta como error.

El resumen global y por categoría incluye exactitud del objeto entero, por campo (incluidos errores de contrato como fallos) y condicionada a etiqueta no nula, F1 por intención, tasas de JSON y contrato, y errores de representación, semántica y transporte. `wall_ms` incluye HTTP; tokens/s usa contadores de generación de Ollama. Memoria residente/VRAM informada por Ollama y RAM usada del sistema son muestras tras la inferencia, no picos ni RAM exclusiva de Ollama. El manifiesto registra el hash de datos, esquema, runner y modelos; no se reanuda con un manifiesto distinto.
