# Probar el AI Harness local en Chrome

Trabajá en `feat/ai-harness`, worktree `.ai-lab/worktrees/ai-harness`. No se activa en producción: el asistente requiere sus flags locales en backend y Vite dev. No hay selector de modelo en la web.

```sh
# Desde el checkout principal:
cd .ai-lab/worktrees/ai-harness
bash start_ai_lab.sh
# Abrí http://127.0.0.1:5173/asistente en Chrome.
```

Necesitás los entornos backend y frontend ya preparados según el [README del proyecto](../../README.md), Node, Ollama local (`127.0.0.1:11434`) con `qwen3:1.7b` instalado, y la imagen `postgres:18-alpine` en Docker **local**. Si no están en el worktree, el lanzador puede usar la `.venv` y enlazar `node_modules` del checkout principal. No ejecuta `pip install`, `npm install`, `ollama pull` ni `docker pull`.

Para no ocupar los puertos habituales, o probar otro Qwen3 **ya instalado** desde el laboratorio, usá:

```sh
bash start_ai_lab.sh --help
bash start_ai_lab.sh --api-port 8013 --ui-port 5187 --model qwen3:1.7b
# http://127.0.0.1:5187/asistente
```

El script valida puertos e instalación del modelo antes de crear un contenedor. Crea un PostgreSQL nuevo con puerto loopback aleatorio, contraseña efímera y base `transpamplona_harness_test`, aplica Alembic y ejecuta la semilla de diciembre de 2026. No acepta una URL de base del entorno ni carga `.env` para el backend. `Ctrl+C` o `SIGTERM` limpia los dos grupos de procesos y el ID del contenedor que abrió esa invocación. No detiene Ollama, no reutiliza contenedores existentes ni modifica otra base. Las conversaciones y datos de este laboratorio son descartables.

### Qué probar

1. Activá **Mostrar diagnóstico local**. Pedí «Viajes de Pamplona a Cúcuta entre las 08:00 y las 15:00 del 15 de diciembre». Mirá qué filtros llegan a la búsqueda y las tarjetas que corresponden.
2. Sin borrar el turno, probá «Mejor el 16 de diciembre de 2026 entre las 13:55 y 14:10». El panel debería indicar modificación. Luego **Nueva conversación**; una búsqueda sin esos filtros no debe heredarlos.
3. Probá «Necesito viajar a Cúcuta» (aclaración), «Necesito llegar antes de las 11:00 a Cúcuta desde Pamplona» (límite del servicio), y «Quisiera comprar un pasaje de Pamplona a Cúcuta» (rechazo). **Buscar viajes sin el asistente** sigue disponible.

Los resultados del 15/12 o de «mañana» dependen de que la semilla contenga viajes **futuros** respecto al reloj Bogotá. Después del período sembrado, cero tarjetas puede ser correcto. No cambies el reloj del host ni apuntes el laboratorio a una base real para revivir ese ejemplo. El panel muestra nombres/estados de campos y métricas, no valores de filtros ni textos enviados al modelo; si querés validar lo aplicado, compará las tarjetas con la búsqueda manual.

## Componentes implementados

| Componente | Código y responsabilidad |
|---|---|
| Entrada y orquestación | `backend/src/asistente/harness/router.py`, `POST /api/asistente/harness/consulta`. Deadline total 12 s; admite como máximo una generación por turno. `/api/asistente/consulta` sigue siendo el control original. |
| Proveedor y perfiles | `providers.py`: perfiles de los Qwen3 locales, esquema JSON, respuesta visible, límite 64 KiB, contexto 4.096 y salida 384; sin reintento. Una llamada a Ollama ocupa su plaza local incluso si el cliente dejó de esperar. |
| Evidencia y estado | `contracts.py`, `resolution.py`: propuesta cerrada y citas contra el mensaje del usuario; reconocimiento independiente de señales y valores; transición explícita; plan tipado y pendientes. Sin texto crudo en el estado: la web lo conserva en memoria y el siguiente turno lo envía como dato no confiable, no como autoridad. |
| Herramientas | `tools.py`: catálogo de ciudades, búsqueda pública y textos de políticas; registro cerrado. Fecha/ruta por el servicio existente; filtro exacto adicional de salida, mínimo de sillas y tarifa por pasaje antes del tope de ocho tarjetas. Sin acceso del modelo a SQL, SO o escrituras. |
| Presentación | `frontend/src/pages/AssistantPage.tsx`: mismo asistente, tarjetas, aclaraciones y fallback manual. Reiniciar descarta el estado y respuestas tardías; no equivale a cancelar Ollama. |

La fecha de referencia no se pasa al modelo: calcula fechas únicamente el resolver usando Bogotá. Una cita inventada no se convierte en condición del pasajero. Una condición real que no se puede interpretar o aplicar queda pendiente y bloquea la búsqueda; los detectores son deliberadamente acotados. Por ejemplo, no hay filtro autorizado de llegada ni cálculo de totales de grupo. Una ventana ambigua («por la mañana») requiere precisión, y una fecha imposible no se sustituye. Grupo y sillas pedidas se conservan separados; la consulta exige al menos el mayor valor, sin descuentos inferidos. El MVP no afirma entender cualquier regionalismo, todos los números escritos o referencias complejas.

### Incorporar llama.cpp más adelante

[`harness-modelos-proveedores.md`](harness-modelos-proveedores.md) tiene el pin y tamaño de **LFM2.5-1.2B-Instruct QAD Q4_0**. Tras aprobación aparte: arrancar llama.cpp en loopback desde ese artefacto verificado; agregar en `PROVIDERS` un adaptador del mismo contrato `Profile, query, timeout → propuesta JSON visible`; registrar un `Profile` local con su ID, límites y formato verificados. El adaptador debe convertir la respuesta visible y los errores al contrato de proveedores, probar truncación, indisponibilidad, validez estructural y latencia fría, y pasar la misma admisión. No decide herramientas ni ejecuta consultas. **No existe adaptador externo habilitado ni se descargó LFM.**

### Repetir comprobaciones

Con el laboratorio en `8013/5187`, desde el worktree se puede correr el smoke CDP en Chrome real (usá un nombre de reporte nuevo fuera de Git; `CHROME_BIN` permite indicar el ejecutable local):

```sh
node ai/web_smoke/browser.mjs http://127.0.0.1:5187 /tmp/transpamplona-harness-chrome.json harness
```

La comparación usa `ai/harness_bench/scenes.jsonl`, no el corpus v2. Necesita la semilla y el período de referencia de diciembre, y acceso al checkout original sin modificar D `b6bfd00`; no ejecutar en paralelo con Chrome ni otro benchmark GPU:

```sh
main=$(git rev-parse --path-format=absolute --git-common-dir)
python3 ai/harness_bench/run.py --api http://127.0.0.1:8013 \
  --control-root "${main%/.git}" --output /tmp/transpamplona-harness-comparacion
```

El corredor escribe el oráculo (IDs seleccionados a partir de la instantánea de la búsqueda pública, reglas declaradas por escena) **antes** de llamar a los modelos. Original y harness consultan PostgreSQL; D genera su intención sin cambios y se aplica en memoria a la misma instantánea porque D no tiene endpoint web. Las latencias de D no incluyen HTTP ni PostgreSQL. Las muestras de RSS de Ollama y memoria total GPU entre turnos no son picos de proceso o PyTorch.
