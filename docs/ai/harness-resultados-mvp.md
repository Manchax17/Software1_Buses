# Resultados del MVP local

**11/12/2026, Bogotá.** El laboratorio pasó los diez escenarios pedidos en Chrome headless real contra FastAPI, Ollama y PostgreSQL 18 descartable. La comparación muestra una mejora en esta muestra, pero no un extractor listo para producción: todavía bloquea búsquedas interpretables y confunde algunas intenciones fuera del dominio.

## Comparación inicial: 40 escenas nuevas

Diez grupos de cuatro escenas, 44 turnos por brazo. El archivo `ai/harness_bench/scenes.jsonl` se redactó sin reutilizar plantillas V2 y se congeló antes de inferir (SHA-256 `8d09725d9e479bde01d394edad48aaaa483759b444386197c7cd8313aec88d67`). Se extrajo el oráculo de datos ficticios mediante búsqueda pública **antes** de las llamadas al modelo. Para aceptar una escena de búsqueda se exigieron filtros y tarjetas ordenadas exactos bajo el límite público, no solo que la respuesta tuviera viajes. Una aclaración debía pedir los campos anotados, sin buscar; una aclaración a una búsqueda válida se contó como fallo. Se distingue clasificación errónea de búsqueda física: D devuelve `fuera_de_dominio` para acciones de escritura y eso no equivale al rechazo explícito pedido.

| Brazo | Correctas / 40 | Filtros distintos en una búsqueda | Búsquedas que no debieron ejecutarse¹ | Búsquedas válidas aclaradas incorrectamente | Aclaraciones correctas | p50 / p95 por escena | Inferencias totales |
|---|---:|---:|---:|---:|---:|---:|---:|
| Asistente original | 6 | 10 | 4 | 0² | 0 | 713 / 1.425 ms | 39 |
| Control D (`b6bfd00`) | 16 | 6 | 6 | 1 | 3 | 0,053 / 0,194 ms³ | 0 |
| Harness + Qwen3-1.7B | **24** | **0** | **0** | **10** | **6** | 551 / 1.219 ms | 39 |

1. Para D es el despacho simulado por su filtro sobre la instantánea, nunca una consulta nueva de producción. Su extractor no se modificó; si D extrae llegada el adaptador la marca no aplicable, porque el servicio público común no expone ese filtro.
2. No favorece al original: tuvo **19 errores técnicos/contractuales** en la respuesta final de escena, categoría distinta de aclaración incorrecta.
3. D mide solo extracción y resolución en CPU, sin HTTP ni PostgreSQL. No usar esta latencia como comparación directa de extremo a extremo. Original y harness sí se miden por HTTP local y suman los tiempos de los turnos de cada escena; p95 es rango más próximo.

En la comparación pareada inicial, harness gana **18**, pierde **0** frente a original; gana **15**, pierde **7** frente a D. Qwen3-1.7B fue el mismo modelo local (digest `8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7`, Ollama 0.30.10); el prompt y esquema sí cambian porque son parte del brazo. Se observaron 35 intenciones propuestas en el turno final de 40 escenas y 13 despachos finales a búsqueda. Las 39 inferencias son de 44 turnos; guardas explícitas resuelven cinco sin modelo y no se hacen segundas llamadas. Fecha, horas, cupo y presupuesto aplicados por el harness salen del texto verificado, no de un valor propuesto por el modelo. Los registros desglosan tiempos de etapa, intenciones y validación; no son una ablación que aísle el efecto intrínseco de cada componente.

Máximos muestreados entre turnos, no máximos de proceso ni latencias frías: RSS agregado de procesos con nombre `ollama` **52,13 MiB** (original), **51,12 MiB** (harness); VRAM ocupada total **2.193 MiB** en ambos, incluye otros usos del dispositivo. D: pico RSS del proceso **33,82 MiB**, sin inferencias en GPU. No se atribuye el RSS de Ollama a toda la aplicación. Coste API: **cero**, no se midió energía local. No se compararon los otros tamaños Qwen en esta fase; la comparación principal mantiene constante el modelo.

### Corrección, replay y límites

La segunda corrida de Chrome detectó que el modelo propuso `Mejor` como origen y una fecha como destino al corregir una búsqueda. El verificador no debe borrar ciudades confirmadas por una propuesta sin respaldo; sí debe bloquear un cambio explícito a una ciudad desconocida. Tras corregirlo, en el **replay diagnóstico** el harness quedó en **27/40**, con **8 búsquedas válidas bloqueadas** y **7 aclaraciones correctas**; original/D siguieron en 6/40 y 16/40. No se usa el replay como prueba independiente de generalización. Misma redacción, anotaciones y fecha de referencia; no idéntico catálogo de viajes futuros: entre las instantáneas de las 01:55 y las 05:53 salió el viaje 201 de las 05:30, con cuatro listas de IDs esperadas diferentes. Cada brazo comparte el oráculo de su propia corrida.

Quedan bloqueos por menciones incidentales, citas de restricciones no resueltas y variantes de cantidades/regionalismos (F01, R03, S01, S02, L01, L04, G01, G04). Hay falsos rechazos fuera de dominio y una clasificación errónea como política. Ninguno activó herramientas de escritura. Llegada y presupuesto total no se aplican: se explican, no se traducen a salida o tarifa por persona. El criterio de cero omisiones observadas solo vale en estas escenas: el detector no tiene cobertura universal de lenguaje natural.

## Validación en Chrome y evidencia

| Escenario | Resultado observado |
|---|---|
| 15 de diciembre y franja 08:00–15:00 | Cuatro tarjetas para el día (`281, 285, 290, 294`); solo `285, 290` en la franja. Se compararon ruta, fecha/hora, tarifa y sillas visibles con la base. |
| Mañana | Solo los cuatro viajes del día siguiente de Bogotá. |
| Familia y «pa' Cúcuta» | Aplica mínimo del grupo y reconoce la ruta coloquial; no vuelve a preguntar ambas ciudades. |
| Falta origen, tema ajeno y compra | Aclaración concreta, fuera de dominio y rechazo distintos, sin tarjetas. Compra explícita: cero inferencias. |
| Presupuesto y sillas | Con al menos 35 sillas y tope COP 30.000 el 15/12, solo `290`. |
| Modificación de fecha y horario; reset | `310` el 16/12 en la nueva franja. Panel: modificación. Nueva conversación limpia estado/traza; siguiente búsqueda no hereda los filtros. |

Evidencia local, relativa al checkout principal: `.ai-lab/harness-mvp/compare`, `replay`, `chrome-verified.json`, `chrome-verified-structured-panel.png` y `SHA256SUMS` (24 archivos verificados). Se preservaron los intentos anteriores: Chrome detectó etapas omitidas por `exclude_unset`, falsos bloqueos por una cita de la fecha de referencia y el caso de modificación. El siguiente intento tuvo los diez casos correctos pero salió 1 con `ENOTEMPTY` al cerrar el perfil temporal; el último ejecutó diez y salió 0. Los modos Chrome históricos conservaron código de salida y salida exacta bajo la misma prueba de fallo de arranque.

**Pruebas:** 390 backend no integración (215 de integración no ejecutadas), 184 frontend, typecheck/build y arranque/limpieza del laboratorio. El verificador independiente no pudo correr por cuota; la revisión nativa de los cambios de aplicación y entorno está pendiente, no se inició inferencia externa. No hubo push, merge, despliegue, entrenamiento ni uso del holdout. Para probar personalmente, ver [arranque del laboratorio](harness-laboratorio.md).
