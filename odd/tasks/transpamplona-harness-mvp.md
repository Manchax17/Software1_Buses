# TransPamplona AI Harness — MVP local
Base `f18fb9a` en `feat/ai-harness`; diseño aprobado. La entrega incluye implementación, Chrome real y comparación, no solo pruebas aisladas.

## Specs

- S1 «Orquestador central.» «Registro extensible de modelos y proveedores.» «Registro de herramientas autorizadas.» «Gestor del estado conversacional.» «Componente de interpretación neuronal.» «Resolución determinista de fechas, horarios y cantidades.» «Verificación de restricciones explícitas.» «Ejecución controlada de los servicios del backend.» «Generación de respuestas y aclaraciones.» «Gestión de errores y fallback.» «Mantener una sola inferencia por turno como configuración inicial del MVP.»
- S2 «Una condición que el usuario no solicitó.» «Una condición que solicitó y fue reconocida.» «Una condición que solicitó pero no pudo interpretarse.» «Una condición que fue reconocida pero que el backend todavía no puede aplicar.» «No convertir silenciosamente las tres últimas situaciones en campos nulos que permitan ejecutar una búsqueda más amplia.» «Conservar evidencia suficiente para verificar las restricciones, sin asumir que una afirmación del propio modelo demuestra su corrección.» «No inventar fechas, horarios, tarifas, ciudades ni disponibilidad.»
- S3 «Nueva búsqueda.» «Continuación de una búsqueda.» «Modificación de una restricción.» «Corrección de información anterior.» «Eliminación explícita de una restricción.» «Cambio de intención.» «Inicio de una nueva conversación.» «Evitar que un presupuesto, horario o cantidad de pasajeros de una búsqueda anterior contamine una solicitud independiente.»
- S4 «Mantener la experiencia de un único asistente conversacional.» «El cliente no debe seleccionar modelos ni agentes, ni conocer la existencia del harness.» «Conservar el botón Nueva conversación y ampliar el panel de diagnóstico local para mostrar:» «Modelo utilizado.» «Intención propuesta.» «Componentes ejecutados.» «Herramientas seleccionadas.» «Restricciones reconocidas.» «Restricciones pendientes.» «Estado conversacional.» «Validaciones.» «Filtros aplicados.» «Tiempo por etapa.» «Motivos de aclaración o fallback.» «Mantener el diagnóstico deshabilitado fuera del entorno local.»
- S5 «Ejecutar el protocolo de 40 consultas nuevas preparado durante la fase 1.» «Asistente original.» «Control determinista D.» «Harness con Qwen3.» «Si resulta viable dentro del presupuesto experimental, comparar también Qwen3-0.6B, 1.7B y 4B bajo el mismo harness.» «Separar los resultados correspondientes al modelo neuronal de los resultados obtenidos mediante herramientas y validadores.» «Medir éxito funcional, cumplimiento de restricciones, aclaraciones correctas, latencia, consumo de memoria y número de inferencias.» «Registrar también las búsquedas incorrectamente bloqueadas por el verificador.» «No considerar una aclaración innecesaria como un éxito funcional ni asumir que rechazar todas las solicitudes mejora la calidad del sistema.»
- S6 «Viajes de Pamplona a Cúcuta el 15 de diciembre de 2026.» «Viajes de Pamplona a Cúcuta entre las 08:00 y las 15:00 del 15 de diciembre.» «Viajes de Pamplona a Cúcuta mañana.» «Mi esposa, mis dos hijos y yo queremos viajar de Pamplona a Cúcuta.» «Parce, necesito ir pa' Cúcuta desde Pamplona.» «Necesito viajar a Cúcuta.» «Consultas de presupuesto y disponibilidad simultáneas.» «Modificaciones de fecha y horario entre turnos.» «Consultas fuera del dominio.» «Solicitudes de compra no autorizadas.» «Utilizar PostgreSQL real en el entorno descartable y verificar que los resultados correspondan a los filtros solicitados.»
- S7 «Implementar un script de arranque reproducible, preferiblemente `start_ai_lab.sh`, que permita:» «Comprobar las dependencias.» «Verificar Ollama.» «Crear o reutilizar exclusivamente PostgreSQL de pruebas.» «Ejecutar las migraciones necesarias.» «Generar datos sintéticos cuando corresponda.» «Levantar el backend.» «Levantar el frontend.» «Activar el diagnóstico local.» «Detectar conflictos de puertos.» «Mostrar la URL del asistente.» «Detener únicamente los procesos pertenecientes al laboratorio.» «Evitar modificar o detener otros contenedores de mi computador.»
- S8 «Mantener LFM2.5-1.2B-Instruct como siguiente candidato experimental.» «Preparar la interfaz de integración con llama.cpp y documentar cómo se incorporaría al registro de modelos.» «No descargarlo ni instalar nuevas dependencias importantes todavía.» «No utilizar APIs externas ni realizar llamadas de pago.»
- S9 «Harness funcional integrado en la aplicación.» «Pruebas automatizadas.» «Resultados comparativos.» «Evidencias reales del navegador.» «Documentación de los componentes implementados.» «Script de arranque.» «Comandos exactos para probarlo personalmente.» «Limitaciones y errores pendientes.» «Detenerte al finalizar esta fase para que pueda probar el asistente y revisar los resultados contigo.» «No modificar los datasets congelados, no evaluar el holdout, no iniciar entrenamiento definitivo, no realizar push, merge ni despliegue.» «No modificar las ramas anteriores ni la infraestructura de producción.»

## Tasks

- T1 | S1–S3, S8 | local backend, contract tests and legacy control | risk 2 (untrusted proposals), 4 (inference admission) | `c8ab3e3`, functional checks passed
- T2 | S3–S4 | web integration and reset/diagnostic tests | risk 4 (stale turn) | `15fabce`, tests/build and Chrome passed
- T3 | S7, S9 | disposable laboratory startup and checks | risk 5 (local environment/process lifetime) | `023bfa1`, startup, conflict and owned cleanup checked
- T4 | S5–S6, S9 | independent 40-query fixture, comparison, real Chrome and evidence | risk 3 (shared smoke CLI parser) | `7732ce5`, primary comparison and Chrome 10/10; optional sizes unmeasured
- T5 | S8–S9 | documentation, independent checks, applicable reviews and handoff | docs in `023bfa1` and `7732ce5`; local handoff ready, independent assurance incomplete (quota), native reviews not started

## Log

**L1 — Encargo original**

# Autorización de la fase 2 — Implementación del MVP del AI Harness

Apruebo la auditoría y el diseño de la fase 1. Continúa con la implementación del MVP local desde el worktree persistente `.ai-lab/worktrees/ai-harness`, rama `feat/ai-harness`.

## Objetivo principal

Quiero disponer de una primera implementación funcional del harness, integrada con el asistente web de TransPamplona, que pueda probar personalmente desde Chrome.

No quiero que esta fase termine únicamente en documentación, pruebas unitarias o experimentos aislados.

## 1. Implementación

Implementar los siguientes componentes:

- Orquestador central.
- Registro extensible de modelos y proveedores.
- Registro de herramientas autorizadas.
- Gestor del estado conversacional.
- Componente de interpretación neuronal.
- Resolución determinista de fechas, horarios y cantidades.
- Verificación de restricciones explícitas.
- Ejecución controlada de los servicios del backend.
- Generación de respuestas y aclaraciones.
- Gestión de errores y fallback.

Utilizar inicialmente los modelos Qwen3 disponibles mediante Ollama.

Mantener una sola inferencia por turno como configuración inicial del MVP. No introducir llamadas adicionales sin una justificación experimental.

Diseñar interfaces que permitan incorporar posteriormente LFM, clasificadores neuronales y otros proveedores sin reescribir el orquestador.

## 2. Comportamiento obligatorio

El sistema debe distinguir entre:

- Una condición que el usuario no solicitó.
- Una condición que solicitó y fue reconocida.
- Una condición que solicitó pero no pudo interpretarse.
- Una condición que fue reconocida pero que el backend todavía no puede aplicar.

No convertir silenciosamente las tres últimas situaciones en campos nulos que permitan ejecutar una búsqueda más amplia.

Conservar evidencia suficiente para verificar las restricciones, sin asumir que una afirmación del propio modelo demuestra su corrección.

Si una condición no puede interpretarse o aplicarse, solicitar una aclaración o explicar la limitación.

No inventar fechas, horarios, tarifas, ciudades ni disponibilidad.

## 3. Estado conversacional

Implementar un estado estructurado que permita distinguir:

- Nueva búsqueda.
- Continuación de una búsqueda.
- Modificación de una restricción.
- Corrección de información anterior.
- Eliminación explícita de una restricción.
- Cambio de intención.
- Inicio de una nueva conversación.

Evitar que un presupuesto, horario o cantidad de pasajeros de una búsqueda anterior contamine una solicitud independiente.

## 4. Integración web

Mantener la experiencia de un único asistente conversacional.

El cliente no debe seleccionar modelos ni agentes, ni conocer la existencia del harness.

Conservar el botón Nueva conversación y ampliar el panel de diagnóstico local para mostrar:

- Modelo utilizado.
- Intención propuesta.
- Componentes ejecutados.
- Herramientas seleccionadas.
- Restricciones reconocidas.
- Restricciones pendientes.
- Estado conversacional.
- Validaciones.
- Filtros aplicados.
- Tiempo por etapa.
- Motivos de aclaración o fallback.

Mantener el diagnóstico deshabilitado fuera del entorno local.

## 5. Evaluación experimental

Ejecutar el protocolo de 40 consultas nuevas preparado durante la fase 1.

Comparar:

- Asistente original.
- Control determinista D.
- Harness con Qwen3.

Si resulta viable dentro del presupuesto experimental, comparar también Qwen3-0.6B, 1.7B y 4B bajo el mismo harness.

Separar los resultados correspondientes al modelo neuronal de los resultados obtenidos mediante herramientas y validadores.

Medir éxito funcional, cumplimiento de restricciones, aclaraciones correctas, latencia, consumo de memoria y número de inferencias.

Registrar también las búsquedas incorrectamente bloqueadas por el verificador.

No considerar una aclaración innecesaria como un éxito funcional ni asumir que rechazar todas las solicitudes mejora la calidad del sistema.

## 6. Pruebas reales en Chrome

Verificar como mínimo:

1. Viajes de Pamplona a Cúcuta el 15 de diciembre de 2026.
2. Viajes de Pamplona a Cúcuta entre las 08:00 y las 15:00 del 15 de diciembre.
3. Viajes de Pamplona a Cúcuta mañana.
4. Mi esposa, mis dos hijos y yo queremos viajar de Pamplona a Cúcuta.
5. Parce, necesito ir pa' Cúcuta desde Pamplona.
6. Necesito viajar a Cúcuta.
7. Consultas de presupuesto y disponibilidad simultáneas.
8. Modificaciones de fecha y horario entre turnos.
9. Consultas fuera del dominio.
10. Solicitudes de compra no autorizadas.

Utilizar PostgreSQL real en el entorno descartable y verificar que los resultados correspondan a los filtros solicitados.

No utilizar datos de producción.

## 7. Lanzador del laboratorio

Implementar un script de arranque reproducible, preferiblemente `start_ai_lab.sh`, que permita:

- Comprobar las dependencias.
- Verificar Ollama.
- Crear o reutilizar exclusivamente PostgreSQL de pruebas.
- Ejecutar las migraciones necesarias.
- Generar datos sintéticos cuando corresponda.
- Levantar el backend.
- Levantar el frontend.
- Activar el diagnóstico local.
- Detectar conflictos de puertos.
- Mostrar la URL del asistente.
- Detener únicamente los procesos pertenecientes al laboratorio.

Evitar modificar o detener otros contenedores de mi computador.

El objetivo es que pueda probar cada nueva versión sin configurar manualmente todas las variables de entorno.

## 8. Preparación para LFM

Mantener LFM2.5-1.2B-Instruct como siguiente candidato experimental.

Preparar la interfaz de integración con llama.cpp y documentar cómo se incorporaría al registro de modelos.

No descargarlo ni instalar nuevas dependencias importantes todavía.

No utilizar APIs externas ni realizar llamadas de pago.

## 9. Entrega y punto de revisión

Entregar:

- Harness funcional integrado en la aplicación.
- Pruebas automatizadas.
- Resultados comparativos.
- Evidencias reales del navegador.
- Documentación de los componentes implementados.
- Script de arranque.
- Comandos exactos para probarlo personalmente.
- Limitaciones y errores pendientes.

Detenerte al finalizar esta fase para que pueda probar el asistente y revisar los resultados contigo.

No modificar los datasets congelados, no evaluar el holdout, no iniciar entrenamiento definitivo, no realizar push, merge ni despliegue.

No modificar las ramas anteriores ni la infraestructura de producción.

**L2 — Routing**

- Leave `/api/asistente/consulta` v1 intact for control A. The local-only harness is mounted under the same prefix at `/harness/consulta` and selected by the existing dev assistant client without presenting mode controls; default off independently on backend. The launcher opts in/out via environment only. Use the existing public DTO and read-only service; no new infrastructure.
- Single local Ollama call, no automatic model pulls. Provider selection operator-only; use `qwen3:1.7b` initially. A truncated output or invalid proposal is not an empty successful extraction.
- Freeze the 40-query protocol/oracle before observing the new model results. Use deterministic D from `b6bfd00` as-is with clearly documented adapter and unavailable behaviors. Treat Chrome as separate live evidence, not one of the benchmark arms.

**L3 — Continuación y evidencia de entrega local**

- Usuario: «continua».
- Workers mxim7rtq-7-ff6p and mxim7rtz-8-ygmq stopped with `assistant reported an error (auth)`. Parent implemented and ran all checks. Independent verifier mximuta2-9-fct9 could not run (`assistant reported an error (quota)`). Native RDD assessed and inspected committed T1–T4 separately; no START, external inference, or delivery authorization.
- Job-17: 32 focused, 390 backend non-integration, 184 frontend, types/build passed; 215 backend integration tests not run. Job-18: Chrome exit 0, 10/10 with disposable PostgreSQL and Ollama, owned stack shut down. See checkout-root `.ai-lab/harness-mvp`, 24 evidence hashes. Existing containers remain intact.
- Initial 40 scenes: 6/16/24 successful original/D/harness, 10 valid harness searches erroneously clarified. After fixing the Chrome context bug, exploratory replay: 6/16/27, 8 valid harness searches erroneously clarified. Same scene hash; 05:30 departure aged out between separate snapshots. No held-out or model-size comparison claimed. Guide and report linked under `docs/ai/`.
- Scope stops here for the user's browser review. No training, model download, API spending, production modification or publication.
