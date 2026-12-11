# TransPamplona AI — diagnosis and architecture review
Continue from `odd/tasks/transpamplona-ai-v2.md`. Development evidence only; the frozen evaluator and datasets remain immutable.
All runtime changes are experimental and local; no change to the shipped application contract or feature flags.

## Specs

- S1 «Presenta exactitud estricta, exactitud semántica normalizada, exactitud por campo, exactitud de campos obligatorios y éxito funcional como métricas independientes.» «No relajes arbitrariamente los criterios para mejorar las cifras.»
- S2 «Selecciona al menos 60 fallos representativos del benchmark de desarrollo.» «Reproduce también las seis consultas exploratorias originales con el esquema inicial de tres campos para verificar la continuidad de los resultados.»
- S3 «Resuelve las ambigüedades identificadas entre cantidad de pasajeros, disponibilidad mínima de cupos y campos opcionales.» «Presenta la muestra estratificada de 160 casos para revisión humana.» «No modifiques las etiquetas originales sin documentar los cambios y justificar su necesidad.»
- S4 «Utiliza las mismas consultas de desarrollo para comparar las alternativas.» «Evalúa tanto la calidad de extracción como la correctitud funcional de las búsquedas.» «Registra también la latencia total y la cantidad de inferencias requeridas por solicitud.»
- S5 «Determina si hubo mejoras parciales por campo, aunque la exactitud completa no haya aumentado.» «Comprueba que los adaptadores se cargan correctamente y que el entrenamiento supervisa los tokens correspondientes a las respuestas.»
- S6 «Diferencia los errores del modelo de los errores del backend y de la gestión del estado conversacional.» «Prepara una guía breve con los comandos exactos para ejecutar personalmente el prototipo web desde mi navegador.»
- S7 «Conserva los resultados originales, checkpoints y datasets versionados.» «No realices push, merge, despliegue, contratación de infraestructura ni evaluación del conjunto de prueba final.» «Detente nuevamente en un punto de revisión antes de autorizar el entrenamiento definitivo.»

- S8 «Investiga las 400 respuestas vacías de Qwen3-4B con razonamiento activado.» «Analiza las 398 ventanas horarias invertidas y determina si existe un patrón sistemático. No corrijas automáticamente los intervalos intercambiando sus límites.»
- S9 «Después de finalizar los experimentos actuales, implementa una arquitectura D como grupo de control completamente determinista, sin LLM. Evalúala sobre las mismas consultas de desarrollo para cuantificar el valor añadido de los modelos neuronales.»
- S10 «Propón una definición revisada del contrato semántico que diferencie tamaño del grupo, disponibilidad mínima de cupos, restricciones explícitas y valores derivados por el backend.» «Presenta una recomendación fundamentada sobre qué arquitectura y modelo deberían utilizarse para el siguiente piloto de entrenamiento.»

## Tasks

- T1 | S1–S3, S7 | Offline metrics, 64 failure records and annotation decisions | inline | verified: `322c442`, 14 strict and 19 normalized on GPU, originals unchanged
- T2 | S1, S4, S7 | Controlled experimental A/B/C and shared functional oracle | inline | `b289b44`, `e9af736`; 600 verified pairs and 5/142/140 functional hits
- T3 | S2, S7 | Exact six-query legacy replay without changing archived results | inline | verified: job-22, all 18 predictions matched archived predictions; `322c442`
- T4 | S5, S7 | Pilot partial scores, sequence masks and offline adapter reload | inline | `e9af736`; both adapters matched saved tensors, affected logits and passed masked-loss check
- T5 | S6, S7 | Web failure attribution and manual guide | inline | `ce3101c`; three model-origin failures traced; stale-card smoke diagnosis fixed; native review not started
- T6 | S1–S8, S10 | Conclusions, proposed contract and review handoff | inline | final report; no extended training or production delivery
- T7 | S8 | Raw reasoning-channel probe and inverted-window attribution | inline | `e9af736`; 6/6 raw JSON in thinking, 398/398 unsolicited departure bounds
- T8 | S9 | Fully deterministic control, on the same frozen development set | inline | `04b3802`; 158/200 strict and functional, zero LLM calls

## Log

**L1 — Encargo original**

# Diagnóstico de causa raíz y revisión de arquitectura — TransPamplona AI

Se aceptan los resultados experimentales reportados, pero no se autoriza todavía el entrenamiento definitivo ni el despliegue en producción.

La exactitud agregada inferior al 1 % en GPU requiere una investigación específica antes de continuar.

## 1. Auditoría del sistema de evaluación

Investiga si los resultados están afectados por problemas en el evaluador, el esquema de salida, las etiquetas, las instrucciones o la configuración de inferencia.

Comprueba:

- Correspondencia entre respuestas esperadas y respuestas obtenidas.
- Diferencias entre null, cadenas vacías, campos omitidos y valores equivalentes.
- Normalización de ciudades, fechas, horas y cantidades.
- Validación sintáctica y semántica.
- Aplicación correcta de las plantillas de conversación de Qwen3.
- Diferencias entre Ollama y Transformers.
- Configuración del razonamiento.
- Truncamiento de entradas y respuestas.
- Correspondencia entre las instrucciones de entrenamiento y las de inferencia.
- Tratamiento de campos opcionales.
- Corrección de las métricas.

Presenta exactitud estricta, exactitud semántica normalizada, exactitud por campo, exactitud de campos obligatorios y éxito funcional como métricas independientes.

No relajes arbitrariamente los criterios para mejorar las cifras.

## 2. Análisis de errores

Selecciona al menos 60 fallos representativos del benchmark de desarrollo.

Presenta:

- Solicitud original.
- Respuesta esperada.
- Respuesta obtenida.
- Campos incorrectos.
- Categoría.
- Modelo y configuración.
- Causa probable del error.
- Evidencia que respalda el diagnóstico.

Identifica los errores más frecuentes y determina si existen fallos sistemáticos.

Reproduce también las seis consultas exploratorias originales con el esquema inicial de tres campos para verificar la continuidad de los resultados.

## 3. Revisión semántica del corpus

Resuelve las ambigüedades identificadas entre cantidad de pasajeros, disponibilidad mínima de cupos y campos opcionales.

Presenta la muestra estratificada de 160 casos para revisión humana.

No modifiques las etiquetas originales sin documentar los cambios y justificar su necesidad.

No utilices el conjunto de prueba final.

## 4. Evaluación de una arquitectura híbrida

Diseña y compara tres alternativas:

A. Extracción completa mediante el modelo neuronal, correspondiente al enfoque actual.

B. Extracción neuronal simplificada y procesamiento determinista posterior.

C. Extracción neuronal por etapas, separando clasificación de intenciones y extracción de entidades cuando resulte conveniente.

En las alternativas híbridas, delega al backend las operaciones deterministas, como resolución de fechas, validación de rangos horarios, normalización de ciudades, identificación de campos obligatorios y gestión del estado conversacional.

Utiliza las mismas consultas de desarrollo para comparar las alternativas.

Evalúa tanto la calidad de extracción como la correctitud funcional de las búsquedas.

Registra también la latencia total y la cantidad de inferencias requeridas por solicitud.

## 5. Revisión de los pilotos

Analiza las diferencias entre las predicciones de los modelos originales y los adaptadores entrenados.

Determina si hubo mejoras parciales por campo, aunque la exactitud completa no haya aumentado.

Comprueba que los adaptadores se cargan correctamente y que el entrenamiento supervisa los tokens correspondientes a las respuestas.

Verifica la distribución de longitudes de secuencia y la posible pérdida de información por truncamiento a 512 tokens.

No ejecutes todavía nuevos entrenamientos prolongados.

## 6. Validación web

Investiga las causas de los tres fallos observados en el navegador:

- Fecha solicitada.
- Filtro de cupos en conversaciones de seguimiento.
- Solicitud de aclaraciones.

Diferencia los errores del modelo de los errores del backend y de la gestión del estado conversacional.

Prepara una guía breve con los comandos exactos para ejecutar personalmente el prototipo web desde mi navegador.

Mantén el asistente desactivado en producción.

## 7. Entregables

Presenta un informe que incluya:

- Diagnóstico de causa raíz.
- Auditoría del evaluador.
- Distribución de errores por campo.
- Comparación de las tres arquitecturas.
- Resultados de la revisión semántica.
- Análisis de los pilotos.
- Recomendación técnica fundamentada.
- Correcciones implementadas y pruebas correspondientes.

Conserva los resultados originales, checkpoints y datasets versionados.

No realices push, merge, despliegue, contratación de infraestructura ni evaluación del conjunto de prueba final.

Detente nuevamente en un punto de revisión antes de autorizar el entrenamiento definitivo.

**L2 — Extensión diagnóstica ordenada**

Continúa con la investigación actual sin interrumpir job-23.

Una vez finalizada la comparación A/B/C:

1. Presenta los resultados desglosados por modelo, arquitectura, categoría y campo, incluyendo exactitud estricta, semántica, campos esenciales, cumplimiento del contrato, éxito funcional y latencias p50/p95.

2. Investiga las 400 respuestas vacías de Qwen3-4B con razonamiento activado. Inspecciona las respuestas crudas, el canal thinking, los límites de generación, done_reason, eval_count y la configuración de la plantilla conversacional.

3. Analiza las 398 ventanas horarias invertidas y determina si existe un patrón sistemático. No corrijas automáticamente los intervalos intercambiando sus límites.

4. Completa la verificación de carga efectiva de los adaptadores LoRA y QLoRA, incluyendo el análisis de mejoras parciales por campo.

5. Completa el smoke web con trazas de extremo a extremo para identificar si los fallos se originan en el modelo, la normalización, el estado conversacional o el backend.

6. Después de finalizar los experimentos actuales, implementa una arquitectura D como grupo de control completamente determinista, sin LLM. Evalúala sobre las mismas consultas de desarrollo para cuantificar el valor añadido de los modelos neuronales.

7. Propón una definición revisada del contrato semántico que diferencie tamaño del grupo, disponibilidad mínima de cupos, restricciones explícitas y valores derivados por el backend.

8. Presenta una recomendación fundamentada sobre qué arquitectura y modelo deberían utilizarse para el siguiente piloto de entrenamiento.

No modifiques los datasets congelados, no ejecutes entrenamiento prolongado, no utilices el conjunto de prueba final y no realices push, merge ni despliegue.

Conserva todas las evidencias originales y documenta las decisiones adoptadas.
