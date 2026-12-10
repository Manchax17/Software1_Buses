# Datasets v1: regenerar sin tocar la base

Desde la raíz, con Python 3.14.10 (la versión con la que se verificaron las huellas):

```bash
root=$(mktemp -d)
PYTHONPATH=backend/src python3 -m ai.datasets.generate --seed 42 --output "$root/v1"
cmp ai/datasets/v1.json "$root/v1/manifest.json"
PYTHONPATH=backend/src python3 -m unittest discover -s ai/tests -v
```

`ai/datasets/v1.json` versiona el contenido por semilla, generador y SHA-256 de cada archivo. No se duplican miles de líneas derivadas en Git ni se sobrescribe un directorio existente. Al cambiar plantillas o etiquetas, registrar una versión nueva y conservar la receta anterior.

| Conjunto | Filas | Uso |
|---|---:|---|
| `train.jsonl` | 5000 | Entrenamiento; nunca medir selección sobre este conjunto. |
| `development.jsonl` | 200 | Depurar prompts y medir el pipeline. |
| `validation.jsonl` | 200 | Comparar candidatos antes de congelar la elección. |
| `test.jsonl` | 200 | Holdout sintético final; no usar para entrenar, ajustar prompts ni elegir configuración. |
| `operations.json` | 56 rutas, 24 buses, 336 viajes | Fixtures independientes con salida y llegada Bogotá, tarifa y disponibilidad dentro de capacidad. No representan operación real. |

Cada fila supervisada tiene `id`, `family`, `category`, `fecha_referencia`, `historial` (mensajes de usuario previos), `consulta` y `esperado`. Éste se comprueba contra `asistente.contrato`. La separación se hace por familias de plantillas, antes de generar variantes, y se verifica que no se repitan los textos y contextos normalizados. Los fenómenos lingüísticos son comunes a todas las particiones, no los textos de sus familias. Operaciones y supervisión usan flujos aleatorios independientes; la supervisión nunca aprende un precio o una disponibilidad operativa.

**Límite:** son variaciones de plantillas, no 5000 conversaciones humanas independientes. `politica` empieza con tres formulaciones por partición, una por regla; no interpretar sus métricas aisladas como una estimación robusta. Hace falta muestreo humano de naturalidad y una evaluación independiente con texto de nuevas familias antes de inferir generalización. El holdout es reproducible y se mantiene separado por procedimiento; no es confidencial.
