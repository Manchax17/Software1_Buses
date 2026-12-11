# Comparación experimental A/B/C

No importa el backend de producción, no abre PostgreSQL, no ejecuta acciones y no cambia el contrato v2. Usá Ollama local sin otros modelos residentes; el runner acepta sólo el SHA-256 congelado de `development.jsonl`.

```bash
PYTHONPATH=backend/src python3 -m ai.diagnostics.compare \
  --dataset .ai-lab/corpus-v2/development.jsonl --output .ai-lab/diagnosis-abc
```

| Diseño | Qué resuelve el modelo | Qué resuelve código | Inferencias previstas |
|---|---|---|---:|
| A | Los 12 campos v2, prompt especializado original | Validación y consulta en fixture | 1 |
| B | Intención, origen, destino y tema en un objeto compacto | Fechas, cotas, cupos, tarifa, ciudades permitidas, referencias explícitas y validación | 1 |
| C | Primero intención; segundo origen, destino y tema cuando no hay rechazo | Mismo backend experimental de B | 1–2 |

B/C reciben sólo fecha de referencia, historial y última consulta; no leen ID, categoría ni respuesta esperada durante la inferencia. Usan proyección con catálogo cerrado y vacío explícito para datos no propuestos; esto no significa que `""` sea equivalente a `null` en el contrato público. Las propuestas de ciudad necesitan evidencia de mención en la conversación, y una corrección explícita en historial puede cambiar el destino al retomar la ruta. El parser sólo resuelve formas que reconoce; la prueba no demuestra comprensión de lenguaje abierto, entidades desconocidas, horas nocturnas ni diálogo arbitrario. Ninguna alternativa almacena estado de producción.

El diseño se fijó antes de la corrida y no se ajusta a sus resultados. Mismo Qwen3 4B, calentamiento excluido y orden rotado por consulta. Semilla 42, temperatura cero, razonamiento explícitamente desactivado, contexto 2.048 y salida hasta 512 tokens en todas las fases. Se comprueba GPU en cada observación; se registran conteos `prompt_eval_count` y `eval_count`, razón de cierre, tamaño del canal de razonamiento, tiempos de cada llamada y tiempo hasta el objeto validado/rechazado. C puede usar una sola llamada al clasificar rechazo. La latencia no incluye PostgreSQL, red de producción ni render del navegador.

El éxito funcional usa el mismo fixture de 36 días desde la referencia para cada caso: debe devolver la misma acción y ruta/fecha visible, y los mismos primeros ocho viajes en orden. En aclaraciones, políticas y rechazos se compara la acción observable, no se inventa una búsqueda. Se aplican filtros de disponibilidad, presupuesto y ventanas; las respuestas inválidas no se ejecutan. El fixture reproducible no mide concordancia con datos reales; algunas restricciones distintas podrían producir el mismo resultado en una consulta particular. La [auditoría](auditoria-evaluador-v2.md) separa métricas estrictas, normalizadas, por campo, esenciales y funcionales. No se usa `test.jsonl`.

## Resultado A/B/C emparejado (Qwen3-4B)

`job-23` salió 0 en 15 min 58 s. Los 600 pares previstos se verificaron contra las mismas 200 consultas, sin duplicados. El máximo observado fue 438 tokens de entrada y 171 de salida; todas las llamadas terminaron con `stop`. No hay señal de truncamiento por 2.048/512 en esta corrida con razonamiento desactivado. No se probaron B/C con otros modelos; los resultados históricos de los tres tamaños pertenecen a A.

| Diseño | Estricta | Normalizada | Esenciales | Contrato | Funcional | p50/p95 | Llamadas totales |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 2/200 | 2/200 | 147/200 | 139/200 | 5/200 | 2.699/2.883 ms | 200 |
| B | 112/200 | 112/200 | 112/200 | 200/200 | 142/200 | 927/1.067 ms | 200 |
| C | 131/200 | 131/200 | 144/200 | 200/200 | 140/200 | 1.167/1.286 ms | 388 |

C recupera 19 objetos exactos respecto de B, pero pierde dos casos funcionales y no recupera ningún fallo funcional de B. B y C fallan funcionalmente en las 13 ventanas simultáneas, las 12 políticas, los 12 casos fuera de dominio y los 12 con ruido de voz. Que un objeto pase el contrato no significa que preserve todas las restricciones: en `development-00006`, el resolver devuelve cuatro cotas nulas para «abordar de 07:45 a 09:45 y llegar de 11:30 a 13:15». No se cambió el resolver después de observarlo. En `development-00005`, ambos conservan el filtro de llegada, pero dicen `buscar_viajes` en vez de `consultar_horarios`; en el fixture ejecutan la misma búsqueda. Estas dos clases de discrepancia no deben confundirse.

A obtiene más campos esenciales que B porque esta métrica sólo mide intención y ruta (o el elemento esencial pertinente), incluso si otros campos invalidan el objeto. B convierte faltas de datos en aclaración; eso puede cambiar el acierto esencial sin inventar una búsqueda. El oráculo funcional no acepta objetos inválidos de A.

Evidencia: `.ai-lab/diagnosis-abc/{manifest.json,samples.jsonl,verified.json,job-23.log}`. `verified.json` incluye desglose por categoría y campo y transiciones funcionales emparejadas. Los datos restantes de auditoría no se usaron para elegir reglas durante la corrida.

## D: control completamente determinista

Se implementó después de las corridas A/B/C, sondas, recargas y smoke. D usa decisiones léxicas para intención/acción y menciones direccionales de ciudad con contexto; recibe sólo los mismos textos/fecha de referencia y usa **exactamente** el resolver y fixture de B/C. No se ampliaron sus parsers de ventanas o ruido para esta comparación. Los tres modelos del historial no se imputan como modelos de D.

```bash
PYTHONPATH=backend/src python3 -m ai.diagnostics.deterministic \
  --dataset .ai-lab/corpus-v2/development.jsonl --abc .ai-lab/diagnosis-abc --output .ai-lab/diagnosis-d
PYTHONPATH=backend/src python3 -m ai.diagnostics.export_metrics --output .ai-lab/diagnosis-tables
```

D obtuvo **158/200 estrictos, 158/200 normalizados, 171/200 esenciales, 200/200 por contrato y 158/200 funcionales**. Latencia p50/p95 del intérprete local: **0,076/0,131 ms**, sin HTTP o fixture, **0 llamadas LLM**. No extrapolar esa latencia a la API o navegador.

Comparación emparejada frente a D: B rescata 13 fallos pero pierde 29 aciertos (saldo **−16**); C rescata los mismos 13 y pierde 31 (**−18**); A rescata dos y pierde 155. El rescate B/C coincide con las 13 consultas de fin de semana. En `development-00003`, D clasifica fuera de dominio «Voy de Cúcuta a Silos el sábado siguiente … ¿Qué opciones salen ese día?»; falta cobertura léxica en esa redacción, no capacidad de resolver la fecha relativa en las reglas compartidas. D recupera políticas y fuera de dominio; ninguna alternativa resuelve ruido de voz y B/C/D fallan todas las ventanas simultáneas del desarrollo. No se arregló D a posteriori. El control se agregó después y las categorías siguen siendo sintéticas; su ventaja en estos 200 no establece superioridad en tráfico real.

Los TSV `.ai-lab/diagnosis-tables/categories.tsv` (476 grupos) y `fields.tsv` (5.712 filas) cruzan modelo, arquitectura, categoría, prompt, razonamiento y dispositivo; distinguen matriz histórica de la comparación emparejada. Se reportan conteos y denominadores, campos crudos/normalizados (incluido soporte no nulo), cinco métricas de calidad, p50/p95 por grupo de solicitudes e inferencias por consulta. No hay latencia por campo dentro de un único objeto. Los resultados D y huellas están en `.ai-lab/diagnosis-d/{summary.json,samples.jsonl}`.
