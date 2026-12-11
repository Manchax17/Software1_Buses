# TransPamplona — inspectable local assistant
Based on the prototype at `ce3101c`. The user's prototype branch stays intact; all verification is local or disposable.

## Specs

- S1 «Reproducir estos casos con y sin historial conversacional.» «Identificar la salida cruda del modelo, el JSON interpretado, las validaciones y los filtros enviados a PostgreSQL.» «Diferenciar los errores del modelo neuronal, del resolver, del backend y del frontend.»
- S2 «Incorporar un panel de diagnóstico local y opcional que permita visualizar estas etapas, sin exponer información sensible.»
- S3 «Añadir un botón para iniciar una conversación nueva.» «No resulta evidente qué restricciones se conservan entre turnos ni cómo iniciar una conversación nueva.»
- S4 «Diferenciar los errores técnicos de las consultas fuera del dominio, las aclaraciones y las acciones no autorizadas.»
- S5 «Documentar qué problemas deben resolverse mediante entrenamiento neuronal y cuáles mediante programación convencional.»
- S6 «No iniciar todavía el entrenamiento definitivo, no modificar los datasets congelados, no evaluar el holdout y no realizar push, merge ni despliegue.»

## Tasks

- T1 | S1, S6 | baseline replay with real Ollama and disposable PostgreSQL | inline | 14 baseline observations; two-day result reproduced, time-slot omission observed without reproducing empty results
- T2 | S2, S4, S6 | result types and bounded private diagnostic contract | inline | `e7562b3`, `5b98f62`; independent verifier confirmed privacy gates and corrected polite-purchase refusal, no paid review started
- T3 | S2, S3, S4 | local panel, reset and distinct result display | inline after worker auth failure | `3745057`; verified with Chrome and independent overlapping-turn probes
- T4 | S1–S6 | functional verification and explain remaining failure causes | inline | 375 backend, 183 frontend, typecheck/build, 14 post-change requests, Chrome 4/6 and fallback; two known model failures preserved

## Log

**L1 — Encargo original**

He ejecutado personalmente el prototipo web de TransPamplona desde el worktree feat/ai-web-prototype y he confirmado que la integración con Ollama y PostgreSQL funciona.

Sin embargo, durante las pruebas manuales encontré los siguientes problemas:

- Las consultas con "mañana" devuelven viajes de dos días diferentes.
- Una búsqueda entre las 8 de la mañana y las 3 de la tarde no devuelve resultados, aunque existen viajes dentro de ese intervalo.
- Las expresiones coloquiales colombianas provocan el mensaje de asistente no disponible.
- La inferencia de cantidades de pasajeros a partir de grupos familiares también provoca ese mensaje.
- Las consultas fuera del dominio y las solicitudes de compra no autorizadas muestran un error genérico en lugar de una respuesta explicativa.
- No resulta evidente qué restricciones se conservan entre turnos ni cómo iniciar una conversación nueva.

Necesito que trabajes sobre los siguientes puntos:

1. Reproducir estos casos con y sin historial conversacional.
2. Identificar la salida cruda del modelo, el JSON interpretado, las validaciones y los filtros enviados a PostgreSQL.
3. Diferenciar los errores del modelo neuronal, del resolver, del backend y del frontend.
4. Incorporar un panel de diagnóstico local y opcional que permita visualizar estas etapas, sin exponer información sensible.
5. Añadir un botón para iniciar una conversación nueva.
6. Diferenciar los errores técnicos de las consultas fuera del dominio, las aclaraciones y las acciones no autorizadas.
7. Documentar qué problemas deben resolverse mediante entrenamiento neuronal y cuáles mediante programación convencional.

No iniciar todavía el entrenamiento definitivo, no modificar los datasets congelados, no evaluar el holdout y no realizar push, merge ni despliegue.

Quiero comprender y observar el funcionamiento interno del asistente antes de continuar con su especialización.

**L2 — `Puedes continuar? Por favor`**

Resumed the same scope. The temporary worktree disappeared before replay reached the API; Git retained its registration. Preserved that branch and recreated the untouched baseline in the persistent ignored worktree `.ai-lab/worktrees/web-local`.
