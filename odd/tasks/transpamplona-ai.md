# Infraestructura de IA para TransPamplona
Base: `develop` en `15cda2f`. Ramas experimentales independientes, sin merge ni despliegue.
El plan técnico, los contratos y la evidencia de ejecución se enlazan desde cada unidad.

## Specs

- **S1** «Inspeccionar el repositorio existente de TransPamplona, sus módulos, endpoints, modelos de datos, servicios, reglas de negocio y arquitectura de despliegue.» «Inspeccionar también la carpeta local `~/transpamplona-ai/experimentos`.» «Conservar los resultados experimentales existentes.» «Elaborar un plan de implementación detallado, identificar dependencias y riesgos, y definir criterios de aceptación para cada fase.»
- **S2** «Datos operativos sintéticos para simular rutas, viajes, tarifas, horarios, buses y disponibilidad.» «Datos supervisados de lenguaje natural para especializar los modelos.» «Implementar generadores reproducibles mediante semillas aleatorias.» «Proponer inicialmente 200 consultas de desarrollo experimental y al menos 5.000 ejemplos supervisados para el entrenamiento, ajustando las cantidades según la calidad y diversidad obtenidas.» «Separar entrenamiento, validación y prueba por familias de plantillas para prevenir contaminación entre conjuntos.» «Mantener un conjunto de prueba final independiente.»
- **S3** «Definir un esquema JSON de salida compatible con las capacidades reales del backend.» «El modelo no debe ejecutar SQL directamente ni inventar datos operativos.» «FastAPI debe validar las solicitudes estructuradas y utilizar los servicios de negocio existentes.»
- **S4** «Implementar un benchmark automatizado para los tres modelos Qwen3.» «Implementar almacenamiento progresivo de resultados, manejo de excepciones y verificación previa de modelos disponibles.» «Comparar instrucciones básicas, instrucciones optimizadas y razonamiento activado o desactivado.»
- **S5** «Verificar la compatibilidad entre Python, PyTorch, CUDA, Transformers, PEFT, TRL y las bibliotecas de cuantización.» «Implementar entrenamiento supervisado mediante LoRA o QLoRA, comenzando con Qwen3-0.6B.» «Evaluar la viabilidad de entrenar Qwen3-1.7B con 6 GB de VRAM.» «Establecer puntos de revisión antes del entrenamiento prolongado, la selección definitiva del modelo y el despliegue en producción.»
- **S6** «Implementar el procedimiento de exportación del modelo especializado y cuantización GGUF cuando sea compatible.» «Construir un servicio de inferencia independiente, compatible con Ollama o llama.cpp.» «Incluir API documentada, autenticación entre servicios, health checks, límites de solicitudes, timeouts y manejo de errores.»
- **S7** «Implementar una interfaz conversacional en React que conserve el diseño visual de TransPamplona.» «Permitir activar o desactivar la funcionalidad mediante una variable de entorno o feature flag.» «La aplicación principal debe continuar funcionando cuando el servicio de IA no esté disponible.» «Utilizar provisionalmente un modelo preentrenado para permitir el desarrollo web en paralelo con el entrenamiento.»
- **S8** «Speech-to-Text mediante Faster-Whisper.» «Text-to-Speech mediante Piper.» «Entrada y salida de voz en español.» «Navegación por teclado.» «Compatibilidad con lectores de pantalla.» «Etiquetas accesibles y gestión del foco.»
- **S9** «Trabajar en ramas independientes.» «No realizar merge automático.» «No modificar infraestructura de producción sin autorización.» «No utilizar credenciales reales en datasets o código.» «No generar costos en AWS, Oracle Cloud ni otros proveedores.» «No implementar compras, cancelaciones ni modificaciones administrativas autónomas mediante IA.» «No inventar resultados experimentales.»

## Tasks

- T1 | S1, S3, S9 | mapa, [plan](../../docs/ai/plan.md) y contrato compartido | `feat/ai-experimentation` | verificado | `0b04627`
- T2 | S2, S3, S9 | generadores y [conjuntos v1](../../docs/ai/datasets.md) | `feat/ai-experimentation` | verificado | `63c8293`
- T3 | S3, S4, S9 | [benchmark](../../docs/ai/benchmark.md), [piloto](../../docs/ai/piloto.md) y [línea base](../../docs/ai/linea-base.md) | `feat/ai-experimentation` | verificado: 200 consultas por modelo | `b51ab57`, `3e38496`
- T4 | S3, S7, S9 | [prototipo de solo lectura](../../docs/ai/verificacion-prototipo.md) con modelo base | `feat/ai-web-prototype` | verificado localmente | `93766da`
- T5 | S5, S9 | [compatibilidad y entrenamiento](../../docs/ai/especializacion.md), con revisión previa a la corrida prolongada | `feat/ai-training-smoke` | LoRA 0.6B y reanudación verificados; corpus, 1.7B y entrenamiento prolongado pendientes | `1c304a5`
- T6 | S6, S9 | inferencia y exportación, sin despliegue | rama de inferencia | pendiente | commit pendiente
- T7 | S7–S9 | accesibilidad y voz, con evaluación explícita | rama web | pendiente | commit pendiente

## Log

**L1 — Encargo original**

# Proyecto: Infraestructura de inteligencia artificial para TransPamplona

## Rol

Actúa como ingeniero senior de inteligencia artificial, Machine Learning Engineer, arquitecto de software y desarrollador full-stack.

## Objetivo general

Diseñar e implementar una infraestructura modular de inteligencia artificial especializada en el dominio del transporte intermunicipal, integrada progresivamente con la aplicación TransPamplona.

El objetivo no es simplemente incorporar un chatbot, sino desarrollar un proceso completo de ingeniería de datos, evaluación, especialización neuronal, optimización, inferencia e integración funcional.

## Contexto tecnológico

Infraestructura existente:

- Frontend React y Vite.
- Backend FastAPI.
- PostgreSQL.
- Docker y Docker Compose.
- Aplicación desplegada en AWS EC2.
- Ollama disponible localmente.

Entorno local de experimentación:

- Linux CachyOS.
- AMD Ryzen 5 8645HS.
- NVIDIA RTX 4050 Mobile con 6 GB de VRAM.
- 14 GiB de RAM.
- CUDA Toolkit 13.5.
- Python 3.14.10.
- Aproximadamente 85 GiB de almacenamiento disponible.
- Docker y NVIDIA Container Toolkit instalados.

Modelos disponibles:

- Qwen3-0.6B.
- Qwen3-1.7B.
- Qwen3-4B.

Resultados exploratorios sobre seis consultas:

| Modelo | Exactitud | Latencia | Tokens/s |
|---|---:|---:|---:|
| Qwen3-0.6B | 66,67 % | 267 ms | 258 |
| Qwen3-1.7B | 83,33 % | 405 ms | 129,76 |
| Qwen3-4B | 100 % | 693 ms | 62,76 |

Estos resultados son preliminares y no deben interpretarse como evidencia suficiente de generalización.

## Fase 1. Análisis y planificación

Inspeccionar el repositorio existente de TransPamplona, sus módulos, endpoints, modelos de datos, servicios, reglas de negocio y arquitectura de despliegue.

Inspeccionar también la carpeta local `~/transpamplona-ai/experimentos`.

Conservar los resultados experimentales existentes.

Elaborar un plan de implementación detallado, identificar dependencias y riesgos, y definir criterios de aceptación para cada fase.

## Fase 2. Ingeniería de datos

Construir dos conjuntos de datos independientes:

1. Datos operativos sintéticos para simular rutas, viajes, tarifas, horarios, buses y disponibilidad.
2. Datos supervisados de lenguaje natural para especializar los modelos.

Implementar generadores reproducibles mediante semillas aleatorias.

Proponer inicialmente 200 consultas de desarrollo experimental y al menos 5.000 ejemplos supervisados para el entrenamiento, ajustando las cantidades según la calidad y diversidad obtenidas.

Incluir:

- Lenguaje formal y coloquial colombiano.
- Errores ortográficos.
- Regionalismos.
- Inferencia numérica.
- Fechas y horas relativas.
- Negaciones y correcciones.
- Restricciones económicas.
- Información incompleta.
- Contexto conversacional.
- Solicitudes fuera del dominio.
- Casos adversariales.

Definir un esquema JSON de salida compatible con las capacidades reales del backend.

Separar entrenamiento, validación y prueba por familias de plantillas para prevenir contaminación entre conjuntos.

Mantener un conjunto de prueba final independiente.

No introducir datos personales reales ni modificar la base de datos de producción.

## Fase 3. Infraestructura experimental

Implementar un benchmark automatizado para los tres modelos Qwen3.

Registrar:

- Exactitud de consultas completas.
- Exactitud por campo.
- Precision, recall y F1 cuando corresponda.
- Exactitud por intención.
- Validez sintáctica y semántica del JSON.
- Errores por categoría.
- Alucinaciones.
- Latencias promedio, p50 y p95.
- Tokens por segundo.
- Consumo de RAM y VRAM.
- Rendimiento en CPU y GPU.
- Diferencias entre arranque frío y caliente.

Implementar almacenamiento progresivo de resultados, manejo de excepciones y verificación previa de modelos disponibles.

Comparar instrucciones básicas, instrucciones optimizadas y razonamiento activado o desactivado.

## Fase 4. Entrenamiento y especialización

Verificar la compatibilidad entre Python, PyTorch, CUDA, Transformers, PEFT, TRL y las bibliotecas de cuantización.

Utilizar un entorno virtual o contenedor independiente. No modificar innecesariamente las dependencias globales del sistema.

Implementar entrenamiento supervisado mediante LoRA o QLoRA, comenzando con Qwen3-0.6B.

Evaluar la viabilidad de entrenar Qwen3-1.7B con 6 GB de VRAM.

Incluir configuración de hiperparámetros, checkpoints, registro de pérdidas, control de memoria y recuperación de entrenamientos interrumpidos.

Comparar los modelos originales y especializados utilizando el mismo protocolo experimental.

No asumir que el entrenamiento mejorará los resultados: demostrarlo mediante evidencia.

## Fase 5. Optimización e inferencia

Implementar el procedimiento de exportación del modelo especializado y cuantización GGUF cuando sea compatible.

Evaluar diferencias de calidad, velocidad y consumo de recursos.

Construir un servicio de inferencia independiente, compatible con Ollama o llama.cpp.

Incluir API documentada, autenticación entre servicios, health checks, límites de solicitudes, timeouts y manejo de errores.

Preparar Dockerfiles y configuraciones reproducibles para ejecución local y eventual despliegue en Oracle Cloud.

No contratar infraestructura ni generar costos sin autorización.

## Fase 6. Integración con TransPamplona

Crear un módulo de asistente en el backend respetando la arquitectura existente.

Implementar inicialmente funcionalidades de solo lectura:

- Buscar viajes.
- Consultar horarios.
- Consultar tarifas.
- Consultar disponibilidad.
- Solicitar aclaraciones.
- Explicar políticas del servicio.

El modelo no debe ejecutar SQL directamente ni inventar datos operativos.

FastAPI debe validar las solicitudes estructuradas y utilizar los servicios de negocio existentes.

Implementar una interfaz conversacional en React que conserve el diseño visual de TransPamplona.

Permitir activar o desactivar la funcionalidad mediante una variable de entorno o feature flag.

La aplicación principal debe continuar funcionando cuando el servicio de IA no esté disponible.

Utilizar provisionalmente un modelo preentrenado para permitir el desarrollo web en paralelo con el entrenamiento.

## Fase 7. Accesibilidad multimodal

Implementar progresivamente:

- Speech-to-Text mediante Faster-Whisper.
- Text-to-Speech mediante Piper.
- Entrada y salida de voz en español.
- Navegación por teclado.
- Compatibilidad con lectores de pantalla.
- Etiquetas accesibles y gestión del foco.

Evaluar las necesidades de personas mayores, personas con discapacidad visual y personas con dificultades motrices.

## Restricciones generales

- Trabajar en ramas independientes.
- No realizar merge automático.
- No modificar infraestructura de producción sin autorización.
- No utilizar credenciales reales en datasets o código.
- No generar costos en AWS, Oracle Cloud ni otros proveedores.
- No implementar compras, cancelaciones ni modificaciones administrativas autónomas mediante IA.
- No introducir regresiones en funcionalidades existentes.
- Mantener documentación reproducible.
- No inventar resultados experimentales.
- Informar de incompatibilidades y bloqueos técnicos.

## Entregables

- Plan técnico de implementación.
- Arquitectura documentada.
- Generadores de datos sintéticos.
- Datasets versionados.
- Esquemas JSON.
- Benchmark automatizado.
- Informes experimentales.
- Scripts de entrenamiento.
- Procedimiento de cuantización.
- Servicio de inferencia.
- Integración frontend y backend.
- Pruebas unitarias y de integración.
- Documentación de instalación y despliegue.
- README actualizado.

## Modalidad de ejecución

Comenzar inspeccionando los repositorios y el entorno disponible.

Implementar primero la ingeniería de datos y la infraestructura experimental. En paralelo, preparar el contrato de comunicación y el prototipo web utilizando el modelo preentrenado.

Establecer puntos de revisión antes del entrenamiento prolongado, la selección definitiva del modelo y el despliegue en producción.

Presentar evidencia verificable de cada fase completada y explicar las decisiones técnicas adoptadas.

**L2 — T1:** Piloto externo inspeccionado y huellas registradas en `docs/ai/plan.md`. Mapa de servicios delegado a un explorador; writer no disponible por autenticación. Contrato implementado inline, RED con importación inexistente y GREEN 3 pruebas. RDD clasificó esta unidad aislada como no debida para revisión nativa.

**L3 — T2/T3:** La semilla 42 regeneró 5000/200/200/200 registros supervisados y 336 viajes operativos, conservando las huellas y separando familias. Se verificó el benchmark con Ollama simulado y una cuadrícula real de 48 mediciones; el primer piloto detectó descarga asíncrona y la prueba de arranque frío reprodujo el problema antes de `3e38496`. Corregido: 24 CPU, 24 GPU; 20 intenciones válidas, 0 exactas en una sola pregunta. Holdout no usado para modelos.

**L4 — T4:** `93766da` mantiene el asistente fuera del portal por defecto. 181 pruebas frontend, typecheck y build; 364 pruebas backend sin integración. El smoke ASGI con el modelo local y PostgreSQL 18 descartable contrastó las ocho filas del asistente con la búsqueda pública. Revisión nativa cerrada y verificación independiente de límites sin bloqueadores; alcances, avisos y pruebas no ejecutadas en `docs/ai/verificacion-prototipo.md`.

**L5 — T5:** Resolución estática para Python 3.12/Linux x86-64 con Torch cu128 comprobada, sin instalar la pila ni entrenar. Se usa índice explícito sólo para Torch para no resolver otras dependencias contra versiones antiguas del repositorio CUDA.

**L6 — T3:** Línea base de desarrollo `d35cae4`: 600 inferencias GPU caliente con `optimized` y razonamiento apagado; 33/200 (0.6B), 0/200 (1.7B) y 77/200 (4B) exactas. 1.7B omitió `fecha` en 157/162 salidas semánticamente válidas. Los tres fallaron todas las aclaraciones, las consultas de política y la familia formal. Evidencia cruda y desglose archivados; el holdout no se evaluó y no se eligió un modelo.

**L7 — T5:** `1c304a5` verifica un smoke LoRA de Qwen3-0.6B: pasos 1–2 y reanudación en 3, pérdidas finitas, pico reservado por PyTorch 3836 MiB, tres adaptadores distintos y 10 pruebas offline. Contenedor Python 3.12.16 con CUDA 12.8, sin red durante entrenamiento. Bitsandbytes NF4 pasó un microchequeo CUDA; no se probó 1.7B, no se midió mejora y no se inició entrenamiento prolongado. Próximo punto de revisión: corpus, protocolo y presupuesto antes de la corrida larga.
