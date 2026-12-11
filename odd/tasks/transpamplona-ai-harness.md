# TransPamplona AI Harness — Phase 1
Based on the locally verified assistant at `84acb8f`. This branch documents the audit and design before changing the application runtime or obtaining new dependencies or weights.

## Specs

- S1 «Comprobar directamente si PostgreSQL contiene viajes para el 15 de diciembre de 2026.» «Verificar que los servicios de búsqueda aplican correctamente fechas, horarios, cantidades y presupuestos cuando reciben parámetros válidos.» «Conservar los experimentos, corpus, checkpoints y evidencias anteriores.»
- S2 «Investigar la disponibilidad actual de proveedores gratuitos y sus límites mediante documentación oficial.» «No realizar llamadas que puedan generar cargos.» «No imprimir, exportar a archivos de evidencia ni registrar los valores de las credenciales.»
- S3 «Seleccionar una variante pequeña de LFM que pueda ejecutarse en mi hardware. Presentar primero el procedimiento de instalación, tamaño y requisitos.» «No asumir que JEPA es un sustituto directo de un modelo generativo.»
- S4 «Diseñar una infraestructura modular con las siguientes responsabilidades.» «El sistema debe funcionar completamente en modo local aunque ningún proveedor externo esté disponible.» «Nunca ignorar silenciosamente una restricción explícita para devolver resultados aparentemente correctos.»
- S5 «Construir una primera evaluación de aproximadamente 30 a 50 consultas nuevas, redactadas independientemente de las plantillas del corpus v2.» «Mantener el conjunto de prueba final congelado y sin evaluar.»
- S6 «Crear una rama y un worktree persistente específicos para el AI Harness, sin alterar las ramas anteriores.» «Primera fase: auditoría, investigación y diseño de arquitectura. Presentar los resultados antes de introducir dependencias importantes o descargar modelos nuevos.» «No realizar push, merge, despliegue, cambios en producción, contratación de infraestructura ni entrenamiento definitivo sin mi autorización.»

## Tasks

- T1 | S1, S6 | audit existing worktrees, live sandbox rows and valid service filters | inline | verified in `f1e29c7`
- T2 | S2, S3, S6 | official provider and model evidence, secrets metadata, pinned LFM plan | inline after writer auth failure | verified in `f1e29c7`
- T3 | S4, S5, S6 | local-first architecture, trust boundaries and experimental protocol | inline | design verified in `f1e29c7`; evaluation protocol only, no new queries executed
- T4 | S1–S6 | verify artifacts, present Phase 1 and stop for review | inline | evidence and links verified for `f1e29c7`

## Log

**L1 — Encargo original**

# TransPamplona — Diseño e implementación de un AI Harness especializado

## 1. Contexto y cambio de estrategia

Las pruebas manuales y automatizadas realizadas hasta ahora demuestran que depender de un único modelo neuronal para interpretar completamente las solicitudes del usuario no está proporcionando resultados suficientemente fiables.

Incluso consultas sencillas sobre fechas explícitas, intervalos horarios y cantidades de pasajeros presentan errores.

Quiero evolucionar el asistente actual hacia una arquitectura de AI Harness modular, extensible y orientada a la orquestación de modelos neuronales, agentes especializados y herramientas deterministas.

El objetivo no es abandonar la especialización neuronal ni sustituir toda la inteligencia artificial por expresiones regulares. El objetivo es construir una infraestructura en la que podamos experimentar, comparar, entrenar y combinar diferentes modelos de forma controlada.

## 2. Restricciones económicas y computacionales

Actualmente dispongo de:

- NVIDIA RTX 4050 Laptop con 6 GB de VRAM.
- AMD Ryzen 5 8645HS.
- Aproximadamente 16 GB de RAM instalada.
- Ollama funcionando localmente.
- Modelos Qwen3 previamente utilizados en los experimentos.
- Una aplicación TransPamplona con React, FastAPI y PostgreSQL.
- Infraestructura AWS existente que no debe modificarse durante esta etapa.
- Un gestor de secretos BWS que podría contener credenciales de otros proveedores.

No dispongo actualmente de:

- Saldo disponible en la API de OpenAI.
- Una instalación local de LFM2.
- Una cuota gratuita de Gemini cuya disponibilidad esté confirmada.

Por tanto:

- No asumir que una API es gratuita por el simple hecho de disponer de una credencial.
- Investigar la disponibilidad actual de proveedores gratuitos y sus límites mediante documentación oficial.
- Priorizar modelos locales y servicios realmente gratuitos.
- No realizar llamadas que puedan generar cargos.
- No contratar infraestructura ni activar facturación.
- No descargar modelos de gran tamaño sin informar previamente de su almacenamiento y consumo estimado.

## 3. Auditoría inicial del sistema existente

Antes de implementar cambios:

1. Revisar las ramas y worktrees existentes relacionados con inteligencia artificial.
2. Inspeccionar el asistente web y el panel de diagnóstico local.
3. Comprobar directamente si PostgreSQL contiene viajes para el 15 de diciembre de 2026.
4. Verificar que los servicios de búsqueda aplican correctamente fechas, horarios, cantidades y presupuestos cuando reciben parámetros válidos.
5. Identificar el prompt, esquema, modelo y configuración de inferencia utilizados actualmente.
6. Determinar qué componentes existentes pueden reutilizarse.
7. Conservar los experimentos, corpus, checkpoints y evidencias anteriores.

No atribuir automáticamente al modelo neuronal un fallo que pueda pertenecer al backend, al resolver o al sistema de evaluación.

## 4. Diseño del AI Harness

Diseñar una infraestructura modular con las siguientes responsabilidades.

### 4.1. Orquestador central

Implementar un componente encargado de:

- Recibir las solicitudes del usuario.
- Administrar el estado de la conversación.
- Seleccionar modelos y herramientas.
- Determinar cuándo una solicitud requiere aclaraciones.
- Coordinar la ejecución de los componentes especializados.
- Establecer límites de tiempo, llamadas, memoria y consumo.
- Gestionar errores y mecanismos de fallback.
- Evitar ciclos de ejecución indefinidos.

El orquestador no tiene que ser necesariamente otro LLM. Evaluar cuándo conviene utilizar lógica determinista, clasificación neuronal o una combinación de ambas.

### 4.2. Registro de modelos y proveedores

Crear una interfaz común para incorporar diferentes proveedores de inferencia sin modificar el resto del sistema.

Contemplar:

- Ollama local.
- Modelos Qwen3 existentes.
- Modelos LFM de Liquid AI.
- Groq.
- OpenRouter.
- Hugging Face.
- Otros proveedores con cuotas gratuitas verificables.

OpenAI y Gemini pueden quedar como proveedores opcionales deshabilitados si no existe una cuota disponible.

Cada proveedor debe declarar sus capacidades, disponibilidad, compatibilidad con salidas estructuradas, límites, coste conocido y configuración.

El sistema debe funcionar completamente en modo local aunque ningún proveedor externo esté disponible.

### 4.3. Agentes o componentes especializados

Evaluar e implementar componentes con responsabilidades delimitadas:

**Agente de intención**

Identificar si el usuario quiere buscar viajes, consultar horarios, consultar tarifas, comprobar disponibilidad, conocer políticas o realizar una acción no autorizada.

**Agente de extracción semántica**

Reconocer ciudades, cantidades, negaciones, restricciones, preferencias y referencias conversacionales.

**Gestor de contexto**

Mantener la información relevante entre turnos, reconocer correcciones y evitar que restricciones antiguas se apliquen indebidamente a nuevas búsquedas.

**Componente temporal**

Reconocer y resolver fechas relativas, fechas explícitas, intervalos horarios y restricciones de llegada mediante herramientas verificables.

**Agente de verificación**

Comprobar que la interpretación conserva las restricciones expresadas por el usuario y que no contiene contradicciones ni información inventada.

**Componente de ejecución**

Invocar exclusivamente servicios autorizados del backend de TransPamplona.

**Componente de respuesta**

Presentar los resultados de forma natural, comprensible y coherente.

No crear una instancia independiente de un LLM para cada componente si no aporta una ventaja medible. Varios componentes pueden compartir un mismo modelo, utilizar modelos pequeños especializados o funcionar mediante código convencional.

## 5. Investigación de arquitecturas neuronales alternativas

Quiero ampliar la investigación más allá de los transformers generativos convencionales.

Investigar mediante documentación oficial y repositorios originales:

- Liquid Foundation Models, especialmente LFM2 y variantes posteriores disponibles.
- Arquitecturas JEPA y sus posibles aplicaciones en representación semántica y selección de acciones.
- Modelos encoder multilingües para clasificación de intenciones.
- Modelos especializados en extracción de entidades.
- Arquitecturas híbridas eficientes.
- Modelos de embeddings para selección semántica de herramientas.

Para cada alternativa, documentar:

- Arquitectura.
- Número de parámetros.
- Disponibilidad de pesos.
- Licencia.
- Compatibilidad con español.
- Requisitos de RAM y VRAM.
- Compatibilidad con Ollama, llama.cpp o Transformers.
- Posibilidad de entrenamiento o especialización.
- Aplicabilidad real dentro del harness.

No asumir que JEPA es un sustituto directo de un modelo generativo. Determinar si alguna implementación disponible resulta realmente apropiada para nuestras tareas.

Seleccionar una variante pequeña de LFM que pueda ejecutarse en mi hardware. Presentar primero el procedimiento de instalación, tamaño y requisitos.

## 6. Gestión de herramientas

Implementar un registro de herramientas internas que permita al harness acceder de forma controlada a funcionalidades como:

- Buscar viajes.
- Consultar horarios.
- Consultar tarifas.
- Consultar disponibilidad.
- Consultar políticas.
- Resolver fechas.
- Resolver intervalos horarios.
- Validar ciudades.
- Validar cantidades.
- Solicitar aclaraciones.

Cada herramienta debe disponer de un contrato de entrada y salida explícito.

Los modelos no deben generar ni ejecutar SQL directamente, acceder arbitrariamente al sistema operativo ni disponer de acceso a operaciones de compra, cancelación o cobro.

Reutilizar los servicios existentes del backend.

## 7. Verificación y recuperación ante errores

El harness debe detectar situaciones como:

- JSON inválido.
- Restricciones solicitadas pero omitidas.
- Fechas incorrectas.
- Intervalos horarios contradictorios.
- Ciudades inexistentes.
- Cantidades inventadas.
- Confusión entre tamaño del grupo y disponibilidad mínima.
- Intenciones incompatibles con la solicitud.
- Fallos de conexión o indisponibilidad de proveedores.

Cuando se detecte un problema, evaluar mecanismos de recuperación como:

1. Reparación determinista cuando el significado sea inequívoco.
2. Reintento controlado con instrucciones más específicas.
3. Selección de otro modelo disponible.
4. Verificación mediante otro componente especializado.
5. Solicitud de aclaración al usuario.
6. Fallback hacia la búsqueda convencional.

Nunca ignorar silenciosamente una restricción explícita para devolver resultados aparentemente correctos.

Establecer un presupuesto máximo de llamadas y evitar que una consulta sencilla desencadene innecesariamente múltiples inferencias.

## 8. Experiencia del usuario

El cliente de TransPamplona debe percibir un único asistente inteligente.

No debe tener que seleccionar modelos, agentes, proveedores, herramientas ni arquitecturas.

La complejidad interna debe permanecer abstraída detrás de la interfaz conversacional.

El asistente debe:

- Comprender solicitudes en lenguaje natural.
- Mantener conversaciones coherentes.
- Solicitar información faltante.
- Mostrar viajes mediante los componentes existentes.
- Explicar cuando no existen resultados.
- Diferenciar consultas no soportadas de errores técnicos.
- Permitir iniciar una nueva conversación.
- Preparar una futura integración de reconocimiento y síntesis de voz.

Mantener el panel de diagnóstico exclusivamente como herramienta de desarrollo local.

Ampliar dicho panel para mostrar, de forma segura:

- Modelo seleccionado.
- Componente ejecutado.
- Herramientas invocadas.
- Tiempo por etapa.
- Restricciones reconocidas.
- Validaciones realizadas.
- Reintentos y fallbacks.
- Resultado final.

No exponer credenciales, prompts internos sensibles ni información privada.

## 9. Gestión de secretos y proveedores externos

Investigar si BWS corresponde al gestor de secretos disponible en el entorno y si existe una integración previamente configurada.

No imprimir, exportar a archivos de evidencia ni registrar los valores de las credenciales.

Identificar únicamente los proveedores autorizados y disponibles mediante mecanismos seguros.

Si no existe una credencial utilizable o una cuota gratuita confirmada, dejar el proveedor deshabilitado.

Toda integración externa debe ser opcional y estar desactivada por defecto.

## 10. Metodología experimental

Evitar inicialmente experimentos masivos.

Construir una primera evaluación de aproximadamente 30 a 50 consultas nuevas, redactadas independientemente de las plantillas del corpus v2.

Incluir:

- Fechas explícitas y relativas.
- Intervalos horarios.
- Restricciones simultáneas.
- Regionalismos colombianos.
- Grupos familiares.
- Correcciones conversacionales.
- Consultas ambiguas.
- Consultas fuera del dominio.
- Acciones no autorizadas.
- Solicitudes que requieran varias herramientas.

Comparar:

A. Asistente actual con un único modelo.

B. Sistema determinista de referencia D.

C. Harness con un único modelo y herramientas.

D. Harness con componentes neuronales especializados.

E. Harness con selección dinámica de modelos, únicamente cuando existan varios modelos disponibles.

Medir:

- Éxito funcional.
- Exactitud semántica.
- Cumplimiento de restricciones.
- Calidad de las aclaraciones.
- Errores recuperados.
- Errores introducidos por la orquestación.
- Latencia p50 y p95.
- Número de inferencias por consulta.
- Consumo de RAM y VRAM.
- Coste efectivo, cuando corresponda.

Mantener el conjunto de prueba final congelado y sin evaluar.

## 11. Especialización neuronal futura

Conservar como objetivo el entrenamiento de modelos especializados.

La arquitectura debe permitir sustituir posteriormente un modelo preentrenado por:

- Un modelo con adaptador LoRA.
- Un modelo especializado mediante QLoRA.
- Un clasificador neuronal entrenado para intenciones.
- Un extractor de entidades especializado.
- Un modelo LFM especializado, si resulta técnicamente viable.

No iniciar todavía entrenamientos prolongados.

Primero determinar qué responsabilidades se benefician realmente del aprendizaje neuronal y qué arquitectura proporciona la mejor relación entre precisión y recursos.

## 12. Entregables

Crear una rama y un worktree persistente específicos para el AI Harness, sin alterar las ramas anteriores.

Entregar:

1. Auditoría del sistema actual.
2. Documento de arquitectura propuesta.
3. Investigación de modelos y proveedores disponibles.
4. Diagrama de componentes y flujo de ejecución.
5. Implementación inicial del harness.
6. Registro de herramientas y proveedores.
7. Orquestador funcional con límites de ejecución.
8. Integración con el asistente web existente.
9. Panel de diagnóstico ampliado.
10. Pruebas unitarias y funcionales.
11. Comparación experimental inicial.
12. Guía de instalación y ejecución.
13. Script de arranque reproducible que evite configurar manualmente todos los servicios cada vez.
14. Informe de limitaciones, decisiones técnicas y próximos pasos.

## 13. Límites de ejecución y puntos de revisión

Trabajar por fases.

Primera fase: auditoría, investigación y diseño de arquitectura. Presentar los resultados antes de introducir dependencias importantes o descargar modelos nuevos.

Segunda fase: implementar un harness mínimo utilizando los modelos locales existentes y las herramientas del backend.

Tercera fase: incorporar modelos alternativos y proveedores gratuitos previamente verificados.

Cuarta fase: comparar resultados y determinar qué componentes merece la pena especializar.

No realizar push, merge, despliegue, cambios en producción, contratación de infraestructura ni entrenamiento definitivo sin mi autorización.

Quiero comprender las decisiones arquitectónicas y poder probar personalmente cada avance desde el navegador.

El objetivo final no es simplemente construir un chatbot, sino desarrollar una infraestructura de inteligencia artificial modular, verificable, extensible y económicamente sostenible para TransPamplona.

**L2 — Evidencia de cierre**

- Aislamiento local: 20 viajes del 15/12/2026 en PostgreSQL de prueba, 10/10 casos con extractor sustituido y base en lectura; evidencia local y tres hashes comprobados. No es un nuevo resultado del modelo ni del navegador.
- Los proveedores externos siguen deshabilitados; no se verificó cuenta, cuota ni valor de secreto. El candidato LFM2.5 se fijó por revisión, tamaño y hash; no se descargó. El intento de delegar el documento de fuentes terminó por autenticación; se completó en línea.
- La auditoría, las fuentes y la propuesta de arquitectura y evaluación se entregan en `f1e29c7`. El primer chequeo de ignore reveló que la ruta de pesos solo está ignorada en el checkout principal; la guía exige ese checkout y el chequeo previo a la descarga. El diseño no cambia el runtime ni el holdout. Punto de revisión antes del MVP.
