# Auditoría semántica del corpus v2

La auditoría no cambia el corpus. La distribución de `test` proviene del agregado estructural generado con el corpus. No se abrieron filas del holdout para esta revisión, no se incluyeron en la muestra y no se enviaron a un modelo.

| Categoría | Train | Desarrollo | Validación | Holdout |
|---|---:|---:|---:|---:|
| `aclaracion` | 350 | 13 | 13 | 13 |
| `buscar` | 350 | 13 | 13 | 13 |
| `correccion` | 350 | 12 | 12 | 12 |
| `fin_de_semana` | 350 | 13 | 13 | 13 |
| `fuera_dominio` | 350 | 12 | 12 | 12 |
| `grupo` | 350 | 12 | 12 | 12 |
| `llegada` | 350 | 13 | 13 | 13 |
| `multiturno` | 350 | 12 | 12 | 12 |
| `no_autorizada` | 350 | 12 | 12 | 12 |
| `politica` | 350 | 12 | 12 | 12 |
| `regional` | 350 | 13 | 13 | 13 |
| `relativa` | 350 | 13 | 13 | 13 |
| `ruido_de_voz` | 350 | 12 | 12 | 12 |
| `salida` | 350 | 13 | 13 | 13 |
| `tarifa` | 350 | 12 | 12 | 12 |
| `ventanas` | 350 | 13 | 13 | 13 |
| **Total** | **5600** | **200** | **200** | **200** |

## Muestra para revisión humana

Abrí `.ai-lab/auditoria-semantica-v2/muestra-160.tsv` como texto o planilla delimitada por tabulación. Incluye ID, partición, categoría, familia, fecha de referencia, historial, consulta, objeto esperado y una columna para observaciones. Hay **10 casos por categoría:** 4 de train, 3 de desarrollo y 3 de validación (64/48/48). Se barajó determinísticamente por estrato con `Random(f'{20261210}:{partición}:{categoría}')`, priorizando campos faltantes y temas de política distintos. La muestra está deliberadamente balanceada; no estima frecuencia de problemas en tráfico real ni sustituye la revisión humana. El `manifest.json` adjunto registra los SHA-256 y la distribución de origen.

## Hallazgos para adjudicar antes de entrenar en largo

| Caso | Observación | Próxima decisión |
|---|---|---|
| `development-00168`, `development-00184`, `development-00200` | «¿Quedan N cupos?» se etiqueta con `pasajeros=N`. Puede ser un umbral de disponibilidad o un grupo; la frase no distingue ambos. | Fijar la convención y redactar ejemplos que distingan «somos N» de «¿quedan N?». |
| `train-00215`, `validation-00087` | «Viajar después de una cita» produce `faltantes=["desde"]`. El sentido temporal es plausible, pero convierte una condición contextual no resuelta en una cota horaria requerida. El prototipo v1 permite búsqueda sin hora. | Aclarar cuándo hay que preguntar por una cota y cuándo puede omitirse. |
| `development-00064`, `validation-00144` | Comprar/cobrar/cancelar es del dominio del negocio pero no está permitido al asistente. El contrato usa `fuera_de_dominio` tanto para esas acciones como para temas ajenos. | Conservar el rechazo; documentar la equivalencia y reportar por separado las dos categorías. No ampliar intenciones en este hito. |
| `train-04106` | «1 menores» es un defecto de superficie; la etiqueta de tres pasajeros sí coincide con el conteo. | Revisar flexión de número y diversidad sintética antes del siguiente corpus. |
| `development-00028`, `development-00006`, `validation-00150` | Ejemplos de control: la corrección conversa con la última ruta y la fecha, y las ventanas de salida y llegada se separan correctamente. | Ampliar en una versión posterior con conversaciones más diversas; estos casos no prueban correcciones abiertas. |

La revisión técnica señala ambigüedades y un defecto de redacción, no adjudica una nueva etiqueta al corpus congelado. Las preguntas de política clasifican el tema; no constituyen evidencia sobre reglas ni valores operativos. Los cuatro conjuntos siguen compartiendo autoría y generación sintética, incluidas las corrupciones de voz: falta una evaluación humana e independiente antes de usar estos resultados para decidir un entrenamiento definitivo.
