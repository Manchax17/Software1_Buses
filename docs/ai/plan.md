# IA de TransPamplona: interpretar primero, responder con datos del sistema

El modelo sólo convierte lenguaje natural en una intención validable. FastAPI consulta los servicios existentes y construye la respuesta con sus resultados; ningún texto del modelo se usa como SQL, ruta HTTP, dato operativo ni autorización para actuar. El prototipo local y los experimentos no cambian producción.

## Alcance y evidencia inicial

- Base `develop` en `15cda2f`. `backend/src/despacho/router.py` expone la búsqueda de viajes por origen, destino y fecha; `despacho/repository.py` filtra viajes programados futuros con sillas, con fecha de servicio en `America/Bogota`. No existe una entidad de horario recurrente: informar las salidas registradas, no frecuencias inventadas. Un detalle público no implica que el viaje sea comercializable.
- `despacho/schemas.py` devuelve `tarifa_base` y `sillas_disponibles`. Filtrar en el servidor por hora local, plazas y presupuesto por tiquete sobre resultados autorizados; comparar dinero con `Decimal`. Disponibilidad instantánea, no reserva ni confirmación. No exponer conductor, documento, matrícula, transacciones o datos del viajero en la respuesta del asistente.
- Las políticas se renderizan desde reglas verificadas: duración de la reserva (`compartido/config.py`), tramos de cancelación (`cancelaciones/service.py`) y disponibilidad. No prometer un reembolso ni efectuarlo; validar el texto que se quiera publicar.
- React consume `/api` vía Vite. Docker Compose local ofrece PostgreSQL 18 y perfil `api`; el backend productivo usa Python 3.12 en contenedor. No cambiar AWS ni hacer que la aplicación principal dependa de Ollama para arrancar.
- Confirmado localmente: Python 3.14.10, CUDA Toolkit 13.5, RTX 4050 Laptop de 6141 MiB (5376 MiB libres en la medición), ~6,9 GiB de RAM disponibles y 83 GiB libres en disco. Ollama 0.30.10 ya tiene `qwen3:0.6b`, `qwen3:1.7b` y `qwen3:4b`. Tener CUDA Toolkit instalado no certifica compatibilidad con los wheels de entrenamiento.
- `~/transpamplona-ai/experimentos` es evidencia histórica de **6 consultas**, no benchmark final. Script (`sha256` `f8e6096d05c286405a6442388aab0599d4ecc841c7ac52198f159da46d1e79d0`) y resultados (`7dbd31e4c735764c32346720f81e1192fc7035293712f4008727ba33ce174d0d`) quedan sin cambios. Extraían tres campos, sin aislar familias, y medían el tiempo reportado por Ollama. No comparar sus porcentajes con el nuevo esquema como si fueran el mismo test.

## Contrato de comunicación

`backend/src/asistente/intent.schema.json` es el esquema para Ollama; `asistente.contrato.validate_intent` agrega reglas cruzadas. Al evaluar o servir, usar el mismo esquema y validador. Ejemplo de referencia con fecha local de entrada `2027-01-12`: «Mañana de Pamplona a Cúcuta, dos puestos, máximo 30 mil cada uno»:

```json
{
  "intencion": "buscar_viajes",
  "origen": "Pamplona",
  "destino": "Cúcuta",
  "fecha": "2027-01-13",
  "desde": null,
  "hasta": null,
  "pasajeros": 2,
  "tarifa_maxima_cop": 30000,
  "politica": null,
  "faltantes": []
}
```

| Intención | Respuesta del backend |
|---|---|
| Buscar, consultar horarios, tarifas o disponibilidad | Misma búsqueda autorizada por origen y destino, opcionalmente fecha; filtros adicionales de la tabla de campos. Vacío se reporta como tal. |
| `consultar_politicas` | Texto controlado por el servidor, para `reserva`, `cancelacion` o `disponibilidad`. |
| `aclaracion` | Plantilla del servidor para campos faltantes; no llama a servicios operativos. |
| `fuera_de_dominio` | Rechazo informativo, sin llamadas de negocio. Aplica también a solicitudes de compras, pago o cancelación efectiva. |

`fecha` es ISO de calendario; `desde`/`hasta` son horas locales inclusivas de un mismo día; `pasajeros` indica plazas requeridas; `tarifa_maxima_cop` es tope **unitario**, nunca total ni una tarifa calculada por el modelo. No suponer valores omitidos; si una restricción no puede representarse fielmente, pedir aclaración. Para fechas relativas, proporcionar `fecha_referencia` en Bogotá explícitamente. Limitar el historial al contexto observable de la conversación. Guardar por separado la salida parseada, su validez y si sus campos se justifican en la consulta: un JSON válido puede inventar ciudades o fechas.

## Fases y evidencia para pasar de una a otra

| Fase | Implementación y dependencias | Criterio de aceptación |
|---|---|---|
| 1. Mapa y contrato | Contrastar con los servicios de búsqueda; conservar piloto externo intacto. | Contrato ejecutable, ejemplos válidos, campos extra e intenciones de escritura rechazados. |
| 2. Datos | Generar operaciones ficticias y supervisión en corrientes de semillas independientes. Arrancar con 200 consultas de desarrollo y ≥5000 de entrenamiento; distribuir por intención y fenómenos lingüísticos. | Comando reproducible, manifiesto con semillas/huellas, consistencia operativa y cero familias o ejemplos duplicados entre conjuntos. Test final predefinido, sin usar para ajustar prompts. Calidad lingüística mediante muestreo humano, no sólo conteo. |
| 3. Benchmark | Tres tags y digests, mismo conjunto y configuración declarada, prompts básico/optimizado y razonamiento sí/no. Guardar cada observación, incluidas fallas. | Exactitud estricta y por campo/intención; precisión, recall y F1 con soporte y denominador; JSON sintáctico y semántico; errores e inferencias no respaldadas; promedio/p50/p95, velocidad, RAM/VRAM, CPU/GPU comprobados, frío/caliente y ventanas de medición. Corridas incompletas no se usan para elegir modelo. |
| 4. Especialización | Ambiente aislado, verificar versiones reales, disponibilidad CUDA y soporte de cuantización antes de elegir LoRA/QLoRA. Primero 0.6B, prueba acotada de 1.7B con 6 GB antes de una corrida larga. | Smoke con pérdidas finitas, pico de memoria y reanudación comprobada. Checkpoints sin reemplazar modelos base. Comparación con el mismo protocolo y sin abrir test final durante el ajuste. **Revisión antes del entrenamiento prolongado y de la selección definitiva.** |
| 5. Optimización e inferencia | Exportar adaptador/merged weights sólo si es compatible; validar GGUF con Ollama/llama.cpp. API interna con autenticación, health, límites y timeouts; Docker reproducible. | Comparar calidad/latencia/memoria de los artefactos; prueba de fallo del motor y autenticación. Plan Oracle sin aprovisionar ni generar costos. |
| 6. Prototipo web | Rama propia a partir del contrato, modelo base provisional local. Flag apagado por defecto. FastAPI invoca funciones públicas de lectura; UI no recibe secretos del servicio. | Respuestas ancladas a fuentes, interfaz y enlaces accesibles, 503 controlado si falla IA. Pruebas de flags y de rutas existentes. **No desplegar sin autorización.** |
| 7. Accesibilidad y voz | Primero teclado/lector/foco, luego STT Faster-Whisper y TTS Piper en español. Transcripción confirmable y salida de texto equivalente; no persistir audio por defecto. | Pruebas de teclado/lector y revisión con usuarios; medir transcripción de ciudades, horas y nombres propios con audio de prueba consentido o sintético. No afirmar validación con usuarios si no ocurrió. |

## Integración progresiva

```text
React /asistente  →  FastAPI /api/asistente/consulta
                            │
                            ├─ Intérprete: Ollama local en el prototipo
                            │               servicio de inferencia autenticado en fase 5
                            │
                            └─ Validación de intención → servicios de lectura de TransPamplona
                                                         → respuesta y enlaces renderizados por la aplicación
```

El servicio de inferencia futuro sólo recibe texto, contexto acotado y fecha de referencia; no recibe conexión a PostgreSQL, credenciales del portal ni herramientas para ejecutar acciones. FastAPI conserva el contrato aunque cambie el motor o la cuantización. Probar autenticación entre servicios y límites de tamaño, concurrencia y tiempo antes de exponerlo. La disponibilidad del motor no condiciona el arranque del portal ni el estado de salud de la base. El flag debe permitir apagar la ruta y el enlace; ante indisponibilidad, la búsqueda manual sigue accesible.

Para voz, STT entrega un borrador editable, nunca una acción automática. El texto renderizado sigue siendo la fuente de TTS y el respaldo accesible. Verificar pronunciación de rutas, tarifas y horas, uso completo con teclado y lector de pantalla, confirmación de transcripción y facilidad de corrección. No conservar audio de usuarios por defecto ni pedir micrófono si el modo de voz está desactivado.

## Riesgos a medir

- Fuga por plantillas: particionar por familia antes de variar superficie; comprobar también colisiones de texto y no seleccionar el modelo con el holdout final.
- Datos o acciones inventados: esquema estrecho, validación antes del despacho, filtros del negocio y respuesta determinista. Probar entradas ambiguas, correcciones e instrucciones incrustadas no autorizadas.
- RTX de 6 GB: medir memoria libre y pico real; el margen cambia con el sistema. Separar inferencia y entrenamiento y no reinstalar componentes globales. No prometer compatibilidad ni mejora hasta observarla.
- Disponibilidad de IA: no enrutar tareas críticas a un LLM; deadlines, degradación y navegación normal independiente de la IA.

## Comprobar el contrato

Desde la raíz, sin Ollama ni base de datos: `PYTHONPATH=backend/src python3 -m unittest discover -s ai/tests -v`.
Seguimiento: [`odd/tasks/transpamplona-ai.md`](../../odd/tasks/transpamplona-ai.md).
