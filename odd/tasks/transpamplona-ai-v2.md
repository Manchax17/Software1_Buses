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

## Tasks

- T1 | S1, S7 | esquema, generación y auditoría v2 | `feat/ai-corpus-v2` | verificado: 6200 filas, 15 pruebas | `c02ba8f` y unidad de corpus
- T2 | S2, S7 | benchmark controlado y resultados | `feat/ai-corpus-v2` | en curso | commit pendiente
- T3 | S3, S7 | piloto y comparación con guarda de recursos | rama de piloto | pendiente | commit pendiente
- T4 | S4 | manifiesto y artefactos locales persistentes | laboratorio local ignorado | tres checkpoints v1 verificados; pilotos pendientes de archivar | `b9deec2`
- T5 | S5, S7 | validación en navegador y guía | rama web del prototipo | pendiente | commit pendiente
- T6 | S6, S7 | servicio de inferencia local aislado | rama de inferencia | pendiente | commit pendiente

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
