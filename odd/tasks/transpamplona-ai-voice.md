# TransPamplona — voice in the existing assistant
Persistent worktree `.ai-lab/worktrees/ai-voice`, `feat/ai-voice`, based on remote-verified `05d70816b4002138a466763cacf187507c227189`. The owner manually published `feat/ai-harness` from a normal terminal; native Gentle Pi review was **not completed**. No approval/receipt is attributed to that publication.

## Specs

- S1 «Verifica que el SHA remoto de feat/ai-harness coincide con el commit local 05d7081.» «Registra que la publicación fue manual y que la revisión nativa no fue completada.» «Crea feat/ai-voice desde el commit remoto verificado, utilizando un worktree persistente en .ai-lab/worktrees/ai-voice.» «Conserva intacta feat/ai-harness.»
- S2 «No quiero que repitas las instalaciones, descargas ni investigaciones que ya realizaste.» «El entorno Python 3.12 existente.» «Faster-Whisper Base y Small.» «Piper y las dos voces en español.» «Los mecanismos de captura y reproducción del banco de micrófono.» «Las pruebas y diagnósticos existentes.» «Mantén disponible el laboratorio independiente para futuras comparaciones.»
- S3 «Integra provisionalmente Faster-Whisper Small en CPU INT8 dentro del asistente web.» «Mantén Base como alternativa experimental configurable.» «Permite grabar audio, detener y cancelar la grabación, escucharla, transcribirla, corregir el texto y enviarlo al harness.» «No ejecutar automáticamente la búsqueda sin confirmación del usuario.»
- S4 «Utiliza provisionalmente es_MX-ald-medium y permite seleccionar es_ES-davefx-medium mediante configuración.» «Las respuestas habladas deben corresponder a los resultados verificados del backend.» «Normaliza la pronunciación de ciudades, fechas, horarios, precios y cantidades de pasajeros sin modificar los datos originales.»
- S5 «Integra los controles de voz en la interfaz existente de TransPamplona, sin crear otro asistente independiente.» «Micrófono.» «Indicador de grabación.» «Transcripción editable.» «Reproducción de respuestas.» «Pausa y detención.» «Lectura automática opcional.» «Indicadores de procesamiento.» «Manejo de errores.» «Navegación mediante teclado.» «Compatibilidad con lectores de pantalla.» «Gestión del foco y controles accesibles.» «Mantén disponible la interacción textual.» «Evita la superposición de grabación y reproducción.»
- S6 «Mantén los motores STT y TTS independientes del modelo neuronal del harness.» «Reutiliza el orquestador, las herramientas, las validaciones y el contexto conversacional existentes.» «Conserva los mecanismos de privacidad, límites de audio, concurrencia, timeouts y descarte de grabaciones.» «No permitir acceso directo de los motores de voz a PostgreSQL.» «Mantener la voz desactivada por defecto fuera del laboratorio.»
- S7 «Amplía el panel de diagnóstico para distinguir errores y latencias de STT, harness, backend y TTS.» «Realiza pruebas de extremo a extremo con Chrome, Ollama, PostgreSQL descartable, Faster-Whisper y Piper.» «Comprueba que una consulta hablada puede convertirse en una búsqueda real y que los resultados pueden reproducirse mediante voz.» «Distingue claramente las pruebas sintéticas de las pruebas con voz humana.»
- S8 «Actualiza el lanzador del laboratorio para que pueda iniciar todos los componentes mediante un único comando.» «Detente cuando pueda probar personalmente el asistente completo desde Chrome.» «No descargues nuevos modelos, no utilices APIs de pago, no entrenes modelos, no modifiques producción y no realices merge ni push de feat/ai-voice sin autorización adicional.»

- S9 «Hola, si puedes arreglar lo del asistente para ver los viajes al darle al link y que aparezca como ahi en el menu de inicio como una forma de ir al asistente tambien»

## Tasks

- T1 | S2–S4,S6 | isolated Python 3.12 CPU worker and model transport tests | risk 2/4 | pending
- T2 | S3–S4,S6–S7 | FastAPI gates, signed spoken replies and backend tests | risk 2/3 | pending
- T3 | S3–S5,S7 | React controls, passive audio/recording separation and UI tests | risk 4 | pending
- T4 | S1,S7–S8 | single launcher, real synthetic Chrome against disposable PostgreSQL, reports | risk 5 | pending
- T5 | S9 | Home shortcut gated with existing assistant flag and real detail navigation | Chrome verified

## Log

**L1 — Encargo original**

He realizado personalmente el push de feat/ai-harness al repositorio remoto desde una terminal normal.

La revisión nativa de Gentle Pi quedó pendiente. No necesito que configures los revisores locales para realizar ese push, porque ya fue realizado por mí.

Autorizo continuar con la integración multimodal de voz en TransPamplona.

### 1. Preparación

Verifica que el SHA remoto de feat/ai-harness coincide con el commit local 05d7081.

Registra que la publicación fue manual y que la revisión nativa no fue completada.

Crea feat/ai-voice desde el commit remoto verificado, utilizando un worktree persistente en .ai-lab/worktrees/ai-voice.

Conserva intacta feat/ai-harness.

### 2. Reutilización del trabajo existente

Ya tenemos instalado y probado el laboratorio independiente de voz.

No quiero que repitas las instalaciones, descargas ni investigaciones que ya realizaste.

Reutiliza:

- El entorno Python 3.12 existente.
- Faster-Whisper Base y Small.
- Piper y las dos voces en español.
- Los mecanismos de captura y reproducción del banco de micrófono.
- Las pruebas y diagnósticos existentes.

Mantén disponible el laboratorio independiente para futuras comparaciones.

### 3. Integración STT

Integra provisionalmente Faster-Whisper Small en CPU INT8 dentro del asistente web.

Mantén Base como alternativa experimental configurable.

Permite grabar audio, detener y cancelar la grabación, escucharla, transcribirla, corregir el texto y enviarlo al harness.

No ejecutar automáticamente la búsqueda sin confirmación del usuario.

Reconozco que todavía no hemos evaluado suficientemente Whisper con voz humana colombiana. Esta integración debe considerarse experimental y permitir sustituir el modelo posteriormente.

### 4. Integración TTS

Integra Piper dentro del asistente web.

Utiliza provisionalmente es_MX-ald-medium y permite seleccionar es_ES-davefx-medium mediante configuración.

Las respuestas habladas deben corresponder a los resultados verificados del backend.

Normaliza la pronunciación de ciudades, fechas, horarios, precios y cantidades de pasajeros sin modificar los datos originales.

### 5. Frontend y accesibilidad

Integra los controles de voz en la interfaz existente de TransPamplona, sin crear otro asistente independiente.

Incorpora:

- Micrófono.
- Indicador de grabación.
- Transcripción editable.
- Reproducción de respuestas.
- Pausa y detención.
- Lectura automática opcional.
- Indicadores de procesamiento.
- Manejo de errores.
- Navegación mediante teclado.
- Compatibilidad con lectores de pantalla.
- Gestión del foco y controles accesibles.

Prioriza la utilización por adultos mayores y personas con dificultades visuales o motrices.

Mantén disponible la interacción textual.

Evita la superposición de grabación y reproducción.

### 6. Arquitectura

Mantén los motores STT y TTS independientes del modelo neuronal del harness.

Reutiliza el orquestador, las herramientas, las validaciones y el contexto conversacional existentes.

Conserva los mecanismos de privacidad, límites de audio, concurrencia, timeouts y descarte de grabaciones.

No permitir acceso directo de los motores de voz a PostgreSQL.

Mantener la voz desactivada por defecto fuera del laboratorio.

### 7. Diagnóstico y pruebas

Amplía el panel de diagnóstico para distinguir errores y latencias de STT, harness, backend y TTS.

Realiza pruebas de extremo a extremo con Chrome, Ollama, PostgreSQL descartable, Faster-Whisper y Piper.

Comprueba que una consulta hablada puede convertirse en una búsqueda real y que los resultados pueden reproducirse mediante voz.

Distingue claramente las pruebas sintéticas de las pruebas con voz humana.

No consideres la integración como una validación definitiva de la precisión de Whisper.

### 8. Ejecución y entrega

Actualiza el lanzador del laboratorio para que pueda iniciar todos los componentes mediante un único comando.

Quiero recibir:

- Rama y commit local.
- Implementación funcional.
- Resultados de pruebas.
- Evidencias de funcionamiento.
- Mediciones de rendimiento.
- Limitaciones pendientes.
- Comando exacto para levantar TransPamplona con voz.

Detente cuando pueda probar personalmente el asistente completo desde Chrome.

No descargues nuevos modelos, no utilices APIs de pago, no entrenes modelos, no modifiques producción y no realices merge ni push de feat/ai-voice sin autorización adicional.

Mantén LFM2.5 y la orquestación multimodelo como fases posteriores.

**L2 — Evidence and seam contracts**

- `job-30` verified `origin/feat/ai-harness` through `ls-remote` exactly matched clean local `05d70816b4002138a466763cacf187507c227189`. Worktree created at that SHA, no change to the existing branch or remote. Owner explicitly reports manual push and incomplete native review.
- In-process harness remains text. The separate Python 3.12 worker uses loopback, private per-launch Bearer token, one active job, frozen local selectable assets and no DB access. Worker GET `/health` returns `{stt,tts}`, POST `/stt` accepts WebM/Opus and returns `{texto,modelo,ms,carga_ms,duracion_s}`, POST `/tts` accepts `{texto}` and returns `audio/wav` with `X-Voice-Model`, `X-Voice-Ms`. No browser access to the worker's token. Reuse the sandbox's verified decode mechanism; no capture retention.
- Browser API on the existing backend: GET `/api/asistente/voz/estado` -> `{disponible,stt?,tts?}`, POST `/transcribir` under that prefix same STT DTO, POST `/sintetizar` with `{token}` -> WAV and stage headers. Voice only enabled in local, loopback, explicit backend/dev frontend flags; POST requires the exact configured UI Origin. Harness success (including policy/clarification) returns optional `voz_token`; technical fallback only a safe backend message. Only a short-lived signed capability can request synthesis of already projected spoken text. No new persistence or repair of model output. Browser's token and audio are ephemeral; explicitly submitting edited draft uses existing text endpoint once.

**L3 — Solicitud de navegación**

«Hola, si puedes arreglar lo del asistente para ver los viajes al darle al link y que aparezca como ahi en el menu de inicio como una forma de ir al asistente tambien»

«continua»

Confirmed missing Home CTA. No code mismatch in existing card link; job-31 clicked both links in real Chrome with local Ollama and PostgreSQL, `/api/viajes/281` 200 and visible seat selection. Evidence `.ai-lab/voice-nav/` from main checkout. Home retains manual search and local flag.
