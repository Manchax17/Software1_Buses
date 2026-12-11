# AI Harness: auditoría previa al diseño

**Resultado:** en la base de demostración sí había viajes el 15/12/2026. Con parámetros válidos el asistente limitó los resultados por fecha, hora de salida, sillas y tarifa por pasaje. El camino actual no verifica que una restricción que el modelo dejó en `null` estuviera ausente de la pregunta. Esta auditoría separa esas dos propiedades; no evalúa tráfico de producción ni generalización del modelo.

## Qué hay y qué se preserva

`feat/ai-harness` parte de `feat/ai-web-local-diagnostics` (`84acb8f`) en el worktree persistente `.ai-lab/worktrees/ai-harness`, bajo el checkout principal. Las referencias anteriores no se modificaron.

| Rama | Referencia observada | Activo que aporta |
|---|---|---|
| `feat/ai-experimentation` | `b49f75f` | Corpus y línea base v1. |
| `feat/ai-corpus-v2` | `4723a90` | Contrato v2, corpus y benchmark congelados. |
| `feat/ai-extraction-diagnosis` | `b6bfd00` | Checkout principal. Resolver diagnóstico y referencia D, no motor web listo para producción. |
| `feat/ai-training-smoke` | `16d7fda` | Pilotos y scripts; su worktree de `/tmp` está marcado `prunable`. |
| `feat/ai-inference-local` | `51f40e5` | Servicio separado con auth, límites y readiness; worktree `/tmp` `prunable`. No es el adaptador que usa la web. |
| `feat/ai-web-prototype` | `ce3101c` | Web original en el worktree hermano `transpamplona-ai-web`. |
| `feat/ai-web-diagnostics` | `ce3101c` | Referencia histórica; worktree `/tmp` `prunable`. |
| `feat/ai-web-local-diagnostics` | `84acb8f` | Panel y reset comprobados localmente en `.ai-lab/worktrees/web-local`. |

No se limpió ni se recuperó un worktree viejo, ni se abrió el conjunto de prueba final. Esta rama de documentación no modifica el [prototipo](prototipo.md) ni el [panel anterior](diagnostico-web-local.md).

## PostgreSQL real; extracción sustituida en la prueba de filtros

Consulta directa con `BEGIN READ ONLY` / `ROLLBACK` en PostgreSQL 18 de `transpamplona-navegador`, base local ficticia `ai_browser_test`, el **11/12/2026 01:18 Bogotá**: 20 viajes el 15/12, los 20 programados y futuros. Para Pamplona → Cúcuta: `281` 05:30, `285` 09:00, `290` 14:00 y `294` 18:00; todos a COP 30.000 de tarifa base. El día siguiente también tiene partidas y otros IDs. El reloj importa: pasada la fecha de salida, seguir en la tabla no significa seguir a la venta.

Luego se llamó al `POST /api/asistente/consulta` con ASGI en proceso. Se sustituyó **solo** `interpret()` por un objeto v1; validación, filtros, servicio y consulta son reales. La dependencia de sesión apunta a la misma base y verifica transacción de lectura en cada caso. Sin Ollama, sin servidor web nuevo y sin cambios de datos. **10/10** HTTP 200, contrato aceptado y coincidencia exacta de IDs:

| Filtros probados (ruta común Pamplona → Cúcuta) | Resultado |
|---|---|
| 15/12, mínimo 1 | `281, 285, 290, 294`; sillas `19, 30, 40, 19`. |
| 16/12, mínimo 1 | `301, 305, 310, 314`; excluye los del 15 incluso siendo ambos días futuros. |
| 01/12, fecha pasada | Sin viajes. |
| 15/12, `09:00–14:00` y `09:01–13:59` | `285, 290` con límites inclusivos; ninguno dentro del segundo intervalo. |
| 15/12, mínimo `40` y mínimo `41` | Solo `290` con 40; ninguno con 41. |
| 15/12, tope unitario `30000` y `29999` | Cuatro al tope; ninguno bajo el precio. |
| 15/12 + `09:00–14:00` + mínimo `4` + tope unitario `30000` | `285, 290`, con 30 y 40 sillas. |

Evidencia fuera de Git, relativa al checkout principal: `.ai-lab/harness-phase1/{pg-2026-12-15.txt,probe.py,service-adjacent-date.jsonl,SHA256SUMS}`. Los IDs son de la semilla; no hay datos de pasajeros. Un intervalo `08:00–15:00` tendría ambas salidas de esta ruta si se aplica a este día y no hay otra restricción; no afirmar que se reprodujo un resultado vacío reportado con otra consulta.

## Recorrido actual y límites

1. [`App.tsx`](../../frontend/src/App.tsx) y [`assistant.ts`](../../frontend/src/lib/assistant.ts): un solo `/asistente` opt-in; petición de hasta 16 s en el navegador. [`AssistantPage.tsx`](../../frontend/src/pages/AssistantPage.tsx) manda a lo sumo tres consultas previas, sin estado estructurado de búsqueda. Reset corta la espera y descarta resultados viejos; no prueba que se interrumpa la inferencia.
2. [`ollama.py`, `_generate()`](../../backend/src/asistente/ollama.py): prompt en español de extracción sin completar datos, con ejemplo de horarios, fecha de referencia Bogotá, mensaje e historial. `/api/generate`, `127.0.0.1:11434`, `qwen3:1.7b` (digest observado `8f68893c685c…`), `think:false`, `stream:false`, temp `0`, semilla `42`, contexto `4096`, hasta `384` tokens, socket de 12 s, cuerpo de respuesta acotado a 64 KiB. Lee solo `response`; el timeout de socket no es un deadline global.
3. [`intent.schema.json`](../../backend/src/asistente/intent.schema.json) / [`contrato.py`](../../backend/src/asistente/contrato.py): siete intenciones de lectura, claves fijas, validación de tipos, fechas, rangos y consistencia. V1 admite `fecha:null`, un intervalo de **salida** y `pasajeros` como mínimo efectivo; no representa llegada, tamaño de grupo separado o presupuesto total de grupo.
4. [`asistente/router.py`](../../backend/src/asistente/router.py): guardas estrechas de rechazo/aclaración, esquema, búsqueda, y DTO de tarjeta reducido. [`despacho/service.py`](../../backend/src/despacho/service.py) y [`repository.py`](../../backend/src/despacho/repository.py) ofrecen búsqueda pública de viajes programados y futuros, por ruta y fecha Bogotá, con disponibilidad. La ruta del asistente vuelve a comprobar coincidencia exacta de ciudades y aplica horas, sillas y tarifa **antes** de limitar a ocho tarjetas. La disponibilidad en ese instante no es una reserva. Reusar el servicio, no copiar SQL ni las rutas de escritura.
5. [`diagnostico.py`](../../backend/src/asistente/diagnostico.py): opt-in por consulta, flag del backend, `ENVIRONMENT=local`, cliente loopback; la UI tiene su propio flag dev. Hay metadatos de salida, validación, candidatos, filtros y resultado, pero no cronometraje por etapa ni un ledger de recuperación. No exponer esa evidencia interna como contrato público nuevo.

La evidencia anterior del [panel](diagnostico-web-local.md) mostró `mañana → fecha:null` (aceptado por contrato), franjas y agrupaciones perdidas, y un seguimiento de cupos con intención incompatible. Las pruebas de esta página aíslan el tramo posterior, **no** confirman que todo vacío sea de origen neuronal ni validan la búsqueda por llegada. El harness debe comprobar cobertura semántica *antes* de llamar al servicio y poder distinguir sin coincidencias, aclaración, fuera de dominio y fallo técnico.
