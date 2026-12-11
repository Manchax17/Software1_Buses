# Auditoría del evaluador y de la extracción v2

## Diagnóstico comprobado

Se reabrieron los registros originales sólo para lectura, se verificaron sus huellas y se recalcularon las 2.592 etiquetas por ID sin leer la prueba final. Coincidió el resultado histórico de cada fila. La exactitud baja no desaparece al normalizar: en GPU se rescatan únicamente cinco pares, todos por representación de ciudades. Los fallos principales son combinaciones no válidas y datos inventados, no equivalencias ortográficas.

| Métrica | GPU (2.400) | CPU (192) |
|---|---:|---:|
| Exactitud estricta | 14 (0,58 %) | 2 (1,04 %) |
| Exactitud semántica normalizada | 19 (0,79 %) | 2 (1,04 %) |
| Todos los campos esenciales correctos | 907 (37,79 %) | 69 (35,94 %) |
| Éxito funcional en fixture compartido | 24 (1,00 %) | 2 (1,04 %) |
| Objeto válido por contrato | 344 (14,33 %) | 31 (16,15 %) |

**Método fijado.** Estricta: mismo objeto tipado, incluido `null` y todos los campos; el auditor también rechaza llaves JSON duplicadas, sin cambiar el histórico. Normalizada: ciudad conocida con mayúsculas, espacios o diacríticos equivalentes; fecha ISO con mes/día rellenados, hora `H:MM` con hora rellenada y entero como cadena decimal inequívoca; lista `faltantes` sin dependencia de orden, sin deduplicar. Finalmente se exige el contrato completo. No se imputa un campo omitido, no se convierte `""` o `false` a `null` o a un entero y no se reinterpretan fechas relativas en el evaluador. Esenciales: intención y ruta en búsquedas, tema en políticas, campos faltantes en aclaraciones e intención de rechazo en solicitudes ajenas/prohibidas. Se miden incluso en objetos inválidos; **no** autorizan ejecutar. Funcional: se compara la acción visible y hasta ocho IDs ordenados en un fixture determinista independiente de la predicción, preservando fecha, horarios, tarifa y cupos. No ejecuta contra PostgreSQL ni convierte un inválido en éxito. Mismo fixture para A/B/C.

## Errores en GPU

| Evidencia del validador | Cantidad |
|---|---:|
| Combinaciones incompatibles con la intención | 1.201 |
| Ventana de salida invertida | 398 |
| Ventana de llegada invertida | 2 |
| Origen y destino iguales | 26 |
| Fecha de salida inexistente | 2 |
| Elemento repetido en `faltantes` | 27 |
| Respuesta vacía | 400 |
| Objeto válido con extracción incorrecta | 330 |

En los 2.000 objetos parseables no se observaron llaves esperadas omitidas ni strings vacíos. Las 400 respuestas vacías provienen del 4B con razonamiento activado; Ollama devolvió `stop`. En 1.765 objetos que clasificaron como consulta de viajes, 1.146 llenaron `politica` y 575 dejaron `faltantes` no vacío (pueden solaparse). El esquema exige presencia y tipos, no codifica todas las relaciones entre campos. Un `null` correcto es distinto de inventar un horario, lugar, cantidad o tema de política. Que la misma gramática haya producido cientos de `null` demuestra que no era imposible representarlos; no demuestra que su complejidad sea irrelevante.

| Campo | Coincidencia cruda GPU, sobre 2.400 | Cruda cuando el valor esperado no es nulo |
|---|---:|---:|
| intención | 1071 | 1071/2400 |
| origen | 1256 | 1252/1944 |
| destino | 1286 | 1280/1944 |
| fecha | 1244 | 1238/1944 |
| salida desde | 321 | 260/312 |
| salida hasta | 276 | 210/312 |
| pasajeros | 700 | 205/300 |
| tarifa máxima | 645 | 109/144 |
| política | 654 | 41/144 |
| faltantes | 1276 | 1276/2400 |
| llegada desde | 364 | 219/312 |
| llegada hasta | 371 | 224/312 |

Las coincidencias crudas no se anulan por el error de otro campo: por eso pueden ser superiores a las métricas históricas condicionadas a la validez del objeto. El desglose por dispositivo, configuración y categoría está en `.ai-lab/diagnosis-audit/aggregate.json`. `.ai-lab/diagnosis-audit/failures-64.jsonl` conserva cuatro fallos de cada categoría, con solicitud, historial, etiqueta, salida cruda, campos incorrectos, configuración y evidencia del diagnóstico. Un caso puede aparecer bajo dos configuraciones. La capa observada no siempre identifica una causa interna del modelo.

## Regla semántica de cupos y campos opcionales

«Somos N» o «necesito N puestos» fija tamaño del grupo; «¿quedan N cupos?» consulta un umbral de plazas libres sin declarar el tamaño del grupo. Se conservan como conceptos distintos en la evidencia híbrida; en el contrato v2 vigente ambos se proyectan a `pasajeros` **sólo como mínimo operativo de sillas**, y si coexisten se usa el máximo. Origen/destino son necesarios para buscar; fecha, cupos, rangos y presupuesto son opcionales salvo restricción solicitada o un dato imprescindible expresamente no resuelto. Consultar reglas requiere tema; solicitar una transacción no equivale a consultar una política. El contrato y las etiquetas congeladas no se modificaron. [Muestra humana de 160, distribución y ambigüedades](auditoria-semantica-v2.md); TSV original en `.ai-lab/auditoria-semantica-v2/muestra-160.tsv`; la copia `.ai-lab/diagnosis-audit/revision-160.tsv` añade `regla_recomendada` sin reemplazar ninguna etiqueta.

## Replay de las seis consultas históricas

Se ejecutó el script original con su esquema de `origen`, `destino`, `pasajeros`, el mismo calentamiento, prompt, semilla, temperatura y `think=false`, desde un directorio de salida nuevo. Las huellas de los dos archivos históricos no cambiaron. Coincidieron las **18 respuestas** originales: 0.6B **4/6**, 1.7B **5/6**, 4B **6/6**. No es una ablación sobre desarrollo v2: son distintas consultas y diferente contrato; además, los resultados antiguos no registran el digest original de cada tag. Replay y huellas: `.ai-lab/diagnosis-legacy`.

```bash
PYTHONPATH=backend/src python3 -m ai.diagnostics.audit --output .ai-lab/diagnosis-audit-repeat
PYTHONPATH=backend/src python3 -m unittest discover -s ai/tests -v
```
