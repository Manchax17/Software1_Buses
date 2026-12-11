# TransPamplona IA — corpus v2, piloto e integración local
Continuación aprobada de `odd/tasks/transpamplona-ai.md`. Versiones v1 conservadas como evidencia, sin merge, despliegue ni holdout evaluado.
Ramas y evidencias se registran por unidad; el laboratorio local no se versiona con Git.

## Specs

- **S1** «Corrige todas las deficiencias identificadas en la auditoría del corpus v1.» «Construye un corpus de entre 5.000 y 10.000 ejemplos supervisados, priorizando diversidad, calidad y consistencia semántica por encima de la cantidad.» «Horas mínimas y máximas de salida y llegada.» «Restricciones temporales simultáneas.» «Implementa auditorías de duplicados, diversidad de plantillas, cobertura de campos, distribución de categorías, consistencia de etiquetas y contaminación entre particiones.» «Mantén el conjunto de prueba final sin evaluar y separado de las decisiones de desarrollo.»
- **S2** «Repite el benchmark sobre el corpus de desarrollo v2» «Compara prompts básicos y especializados.» «Evalúa el impacto del razonamiento activado y desactivado.» «Realiza pruebas controladas de inferencia mediante CPU para estimar la viabilidad de un servidor sin GPU.» «Registra exactitud completa, exactitud por campo, F1, errores semánticos, errores de representación, latencia p50 y p95, tokens por segundo y consumo de memoria.»
- **S3** «Prepara y ejecuta un entrenamiento piloto de Qwen3-0.6B con un presupuesto limitado de pasos, tiempo y memoria.» «Compara LoRA y QLoRA cuando sea técnicamente viable.» «Realiza un smoke test de QLoRA con Qwen3-1.7B, verificando si es posible ejecutarlo dentro de los 6 GB de VRAM disponibles.» «Establece mecanismos de detención ante errores de memoria, pérdidas no finitas o problemas térmicos.»
- **S4** «Traslada o copia los artefactos relevantes a un directorio persistente dedicado al laboratorio de IA, fuera del control de versiones de Git.» «Implementa un manifiesto que registre» «No subas pesos ni checkpoints directamente a Git.»
- **S5** «Inspecciona y prueba el prototipo desarrollado en feat/ai-web-prototype.» «Prepara un procedimiento reproducible para que pueda ejecutarlo localmente y probarlo desde el navegador.» «Mantén la característica desactivada por defecto en producción.»
- **S6** «Diseña el contrato HTTP del futuro servicio de inferencia.» «Prepara una implementación local reproducible, compatible con modelos preentrenados y especializados.» «Incluye autenticación entre servicios, health checks, timeouts y límites de solicitudes.»
- **S7** «Detente antes del entrenamiento prolongado, la evaluación final, el merge o el despliegue en producción.» «No inventes resultados ni declares completadas funcionalidades que únicamente se hayan preparado o simulado.»

- **S8** «Espera la finalización de job-15.» «Verifica la integridad de los 2.592 intentos previstos.» «Identifica ejecuciones fallidas, incompletas o inválidas.» «Conserva los resultados originales.»
- **S9** «Presenta la distribución de los 6.200 ejemplos entre categorías y particiones.» «Selecciona una muestra estratificada de 160 ejemplos para revisión humana.» «Incluye entrada, contexto, respuesta esperada, categoría y familia de plantilla.» «No modifiques el corpus silenciosamente.»
- **S10** «Genera capturas de pantalla y proporciona los comandos exactos para que pueda probar personalmente la aplicación desde mi navegador.» «Utiliza una base de datos local o descartable. No modifiques producción.»
- **S11** «Ejecuta las pruebas con Docker y Ollama reales.» «Comprueba autenticación, health checks, timeouts, validación de respuestas, concurrencia y recuperación ante fallos.» «La revisión externa bloqueada por HTTP 402 puede sustituirse por una revisión local del código y pruebas adicionales. No contrates servicios externos ni reintentes operaciones que requieran saldo.»
- **S12** «Ejecuta los pilotos por separado, sin mantener Ollama u otros procesos innecesarios ocupando VRAM.» «Comprueba LoRA con Qwen3-0.6B y QLoRA con Qwen3-1.7B.» «No ejecutes el entrenamiento definitivo.»
- **S13** «No amplíes por ahora el alcance funcional del proyecto. Prioriza la ejecución y validación de los componentes existentes.» «Conserva todas las evidencias y artefactos.» «No hagas push, merge, despliegue ni contratación de infraestructura.» «Detente en el punto de revisión previo al entrenamiento definitivo.»

## Tasks

- T1 | S1, S7 | esquema, generación y auditoría v2 | `feat/ai-corpus-v2` | verificado: 6200 filas, 15 pruebas | `c02ba8f`, `79f0d94`
- T2 | S2, S7, S8 | benchmark controlado y resultados | `feat/ai-corpus-v2` | 2592 pares verificados; 14 exactos GPU y 2 CPU; 0 faltantes/duplicados | runner `48e9022`, informe `c49f05a`
- T3 | S3, S7, S12 | piloto y comparación con guarda de recursos | `feat/ai-training-smoke` | job-19 paró antes de entrenar por contexto; job-20 LoRA 8 pasos y job-21 QLoRA 2 pasos terminaron 0; ambos 0/16 exactos antes/después | `4b23e4e`, `0ab6368`, `16d7fda`
- T4 | S4 | manifiesto y artefactos locales persistentes | laboratorio local ignorado | tres checkpoints v1 y diez nuevos verificados, más lock, capturas, logs y originales | `b9deec2` y `.ai-lab/training-v2/verified.json`
- T5 | S5, S7, S10 | validación en navegador y guía | `feat/ai-web-prototype` | Chrome real 2/5 y caída controlada 1/1; fecha/cupo/aclaración fallaron; seis capturas guardadas | `8292e3b`, `06a5848`
- T6 | S6, S7, S11 | servicio de inferencia local aislado | `feat/ai-inference-local` | Docker real: auth/health OK, salida inválida real rechazada 503; fallas controladas OK; sin reintentar `review-a321db6c2c2b845b` | `957c897`, `51f40e5`
- T7 | S9, S13 | muestra estratificada y auditoría semántica sin modificar el corpus | `feat/ai-corpus-v2` | verificado: 160 filas únicas, 64/48/48, 0 holdout | unidad de auditoría
- T8 | S7, S8–S13 | informe de decisión y registro de evidencias | `feat/ai-corpus-v2` | revisión cerrada: no autorizar entrenamiento definitivo, selección final ni despliegue; web/servicio limitados por extracción provisional | unidad de decisión

## Log

**L1 — Encargo original**

# Continuación del desarrollo de IA — TransPamplona

Se aprueban los avances reportados en las tres ramas de desarrollo y los resultados del smoke test de LoRA.

Continúa con las siguientes actividades, manteniendo las restricciones anteriores.

## 1. Ampliación y auditoría del corpus v2

Corrige todas las deficiencias identificadas en la auditoría del corpus v1.

Construye un corpus de entre 5.000 y 10.000 ejemplos supervisados, priorizando diversidad, calidad y consistencia semántica por encima de la cantidad.

Amplía especialmente:

- Fechas de referencia distribuidas entre diferentes meses y años.
- Fechas relativas, fines de semana y cambios de mes y año.
- Horas mínimas y máximas de salida y llegada.
- Restricciones temporales simultáneas.
- Aclaraciones por ausencia de origen, destino, fecha, pasajeros y otros campos relevantes.
- Lenguaje coloquial colombiano y regionalismos.
- Errores ortográficos y transcripciones de voz imperfectas.
- Inferencia de cantidades de pasajeros.
- Negaciones, correcciones y cambios de preferencias.
- Conversaciones de múltiples turnos.
- Políticas reales de TransPamplona.
- Solicitudes fuera del dominio y operaciones no autorizadas.

Las políticas y funcionalidades deben corresponder al comportamiento real del backend.

Conserva el corpus v1 y genera una nueva versión reproducible. No sobrescribas la evidencia experimental anterior.

Implementa auditorías de duplicados, diversidad de plantillas, cobertura de campos, distribución de categorías, consistencia de etiquetas y contaminación entre particiones.

Mantén el conjunto de prueba final sin evaluar y separado de las decisiones de desarrollo.

## 2. Evaluación avanzada

Repite el benchmark sobre el corpus de desarrollo v2 utilizando:

- Qwen3-0.6B.
- Qwen3-1.7B.
- Qwen3-4B.

Compara prompts básicos y especializados.

Evalúa el impacto del razonamiento activado y desactivado.

Realiza pruebas controladas de inferencia mediante CPU para estimar la viabilidad de un servidor sin GPU.

Registra exactitud completa, exactitud por campo, F1, errores semánticos, errores de representación, latencia p50 y p95, tokens por segundo y consumo de memoria.

Presenta resultados desglosados por categoría.

## 3. Entrenamiento piloto

Conserva el smoke test anterior como evidencia.

Prepara y ejecuta un entrenamiento piloto de Qwen3-0.6B con un presupuesto limitado de pasos, tiempo y memoria.

Compara LoRA y QLoRA cuando sea técnicamente viable.

Realiza un smoke test de QLoRA con Qwen3-1.7B, verificando si es posible ejecutarlo dentro de los 6 GB de VRAM disponibles.

Registra:

- Pérdida de entrenamiento y validación.
- Parámetros entrenables.
- Memoria asignada y reservada por PyTorch.
- Consumo total de GPU.
- Tiempo por paso.
- Rendimiento del modelo antes y después del entrenamiento piloto.

No ejecutes todavía el entrenamiento prolongado definitivo.

Establece mecanismos de detención ante errores de memoria, pérdidas no finitas o problemas térmicos.

## 4. Persistencia de artefactos

Los checkpoints actuales están almacenados en /var/tmp.

Traslada o copia los artefactos relevantes a un directorio persistente dedicado al laboratorio de IA, fuera del control de versiones de Git.

Implementa un manifiesto que registre:

- Modelo base y revisión.
- Versión del dataset.
- Configuración del entrenamiento.
- Dependencias.
- Commit asociado.
- Ubicación y hash de los adaptadores.
- Resultados experimentales.

No subas pesos ni checkpoints directamente a Git.

## 5. Validación de la integración web

Inspecciona y prueba el prototipo desarrollado en feat/ai-web-prototype.

Prepara un procedimiento reproducible para que pueda ejecutarlo localmente y probarlo desde el navegador.

Utiliza Ollama y un modelo preentrenado provisional.

Comprueba:

- Búsqueda de viajes mediante lenguaje natural.
- Consultas de horarios, tarifas y disponibilidad.
- Solicitudes de aclaración.
- Gestión del contexto conversacional.
- Correspondencia entre los resultados del asistente y los datos reales de PostgreSQL.
- Manejo de errores cuando Ollama no está disponible.
- Conservación de las funcionalidades existentes.

Mantén la característica desactivada por defecto en producción.

Documenta los comandos exactos para levantar el prototipo localmente, incluyendo variables de entorno y configuración Docker.

## 6. Preparación del servicio independiente

Diseña el contrato HTTP del futuro servicio de inferencia.

Prepara una implementación local reproducible, compatible con modelos preentrenados y especializados.

Incluye autenticación entre servicios, health checks, timeouts y límites de solicitudes.

No contrates infraestructura ni crees recursos en Oracle Cloud o AWS.

## 7. Entrega y punto de revisión

Al finalizar, presenta:

- Informe de auditoría del corpus v2.
- Comparación experimental de los modelos.
- Resultados del entrenamiento piloto.
- Viabilidad de QLoRA con Qwen3-1.7B.
- Evidencia de funcionamiento del asistente web.
- Guía para ejecutar el prototipo localmente.
- Estimación del tiempo y recursos necesarios para el entrenamiento definitivo.
- Ramas, commits, archivos modificados y pruebas ejecutadas.

Detente antes del entrenamiento prolongado, la evaluación final, el merge o el despliegue en producción.

No inventes resultados ni declares completadas funcionalidades que únicamente se hayan preparado o simulado.

**L2 — Validación experimental**

# Continuación y validación experimental — TransPamplona AI

Se aprueban los avances reportados. No amplíes por ahora el alcance funcional del proyecto. Prioriza la ejecución y validación de los componentes existentes.

## 1. Finalización del benchmark

- Espera la finalización de job-15.
- Verifica la integridad de los 2.592 intentos previstos.
- Identifica ejecuciones fallidas, incompletas o inválidas.
- Presenta resultados comparativos por modelo, prompt, configuración de razonamiento y dispositivo.
- Desglosa la exactitud por categoría y campo.
- Presenta latencias p50 y p95, velocidad y consumo de memoria.
- Conserva los resultados originales.
- No evalúes el conjunto de prueba final.

## 2. Auditoría semántica del corpus

- Presenta la distribución de los 6.200 ejemplos entre categorías y particiones.
- Selecciona una muestra estratificada de 160 ejemplos para revisión humana.
- Incluye entrada, contexto, respuesta esperada, categoría y familia de plantilla.
- Identifica posibles errores semánticos, ambigüedades y etiquetas inconsistentes.
- No modifiques el corpus silenciosamente.

## 3. Validación web real

Una vez terminado el benchmark, ejecuta el prototipo con Chrome, PostgreSQL, FastAPI, React y Ollama reales.

Verifica búsquedas, aclaraciones, contexto conversacional, disponibilidad, tarifas y manejo de errores.

Genera capturas de pantalla y proporciona los comandos exactos para que pueda probar personalmente la aplicación desde mi navegador.

Utiliza una base de datos local o descartable. No modifiques producción.

## 4. Validación del servicio HTTP

Ejecuta las pruebas con Docker y Ollama reales.

Comprueba autenticación, health checks, timeouts, validación de respuestas, concurrencia y recuperación ante fallos.

La revisión externa bloqueada por HTTP 402 puede sustituirse por una revisión local del código y pruebas adicionales. No contrates servicios externos ni reintentes operaciones que requieran saldo.

## 5. Pilotos de entrenamiento

Ejecuta los pilotos por separado, sin mantener Ollama u otros procesos innecesarios ocupando VRAM.

Comprueba LoRA con Qwen3-0.6B y QLoRA con Qwen3-1.7B.

Registra:

- Parámetros entrenables.
- Configuración efectiva del batch.
- Longitud de secuencia.
- Tiempo por paso.
- Memoria asignada y reservada.
- Consumo total de GPU.
- Pérdidas de entrenamiento y validación.
- Resultados del modelo base frente al adaptador.
- Temperatura y estabilidad durante la ejecución.

Establece un presupuesto limitado de pasos y tiempo.

No ejecutes el entrenamiento definitivo.

## 6. Informe de decisión

Al finalizar, presenta una recomendación fundamentada sobre:

- Modelo candidato para especialización.
- Técnica de entrenamiento.
- Viabilidad con la RTX 4050.
- Tiempo estimado de entrenamiento.
- Rendimiento esperado en CPU, diferenciando mediciones de estimaciones.
- Estado real de la integración web.
- Deficiencias pendientes del dataset.
- Riesgos técnicos y posibles alternativas.

Conserva todas las evidencias y artefactos.

No hagas push, merge, despliegue ni contratación de infraestructura.

Detente en el punto de revisión previo al entrenamiento definitivo.
