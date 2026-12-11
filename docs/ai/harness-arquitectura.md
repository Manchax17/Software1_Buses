# AI Harness de TransPamplona: diseño para revisión

**Propuesta, no implementación.** Pasar de «un modelo decide todos los filtros» a «el modelo propone el significado; FastAPI verifica qué se puede buscar». La [auditoría con PostgreSQL](harness-auditoria.md) muestra que, para filtros válidos y representables, el servicio ya funciona. La [investigación de modelos](harness-modelos-proveedores.md) deja un candidato local para más adelante y ningún proveedor externo habilitado.

## Un asistente, un flujo acotado

```mermaid
flowchart LR
    UI[React: asistente único] --> O[FastAPI: orquestador + presupuesto]
    O --> P[Proveedor local: propuesta semántica]
    P --> V[Verificador: intención, cobertura, contexto]
    O --> V
    V --> R[Resolvers: Bogotá, ciudades, grupos y tarifas]
    R --> G{Plan completo y autorizado}
    G -->|Sí| H[Herramientas de lectura permitidas]
    H --> S[Despacho y políticas existentes]
    H --> F[Respuesta pública y tarjetas]
    G -->|Ambiguo o no representable| C[Aclaración o búsqueda manual]
    G -->|Operación no autorizada| N[Rechazo sin efectos]
    F --> UI
    C --> UI
    N --> UI
    O -.-> D[Diagnóstico local: etapas y motivos]
```

El orquestador es código, no otro LLM. En fase 2 una sola inferencia cubre intención y extracción. No hay un proceso por “agente”, bucles ni delegación de herramientas al proveedor. Seguimos midiendo D como control de reglas, no como reemplazo de la interpretación neuronal. Horarios, tarifas y cupo pueden compartir consulta de viajes con proyecciones distintas. La respuesta se compone con textos y DTO de la web; no se gasta otra generación para narrar resultados ni se mandan filas de vuelta al modelo.

### Contratos internos propuestos

| Pieza | Recibe → entrega | No puede hacer |
|---|---|---|
| Proveedor | Consulta y contexto **acotados**, esquema y deadline → propuesta visible o error tipado (formato, indisponibilidad, timeout) | Consultar DB, leer secretos ajenos, ejecutar herramientas u ofrecer precio sin verificación. |
| Propuesta semántica | Intención cerrada; lista de restricciones candidatas con campo, operación y referencia verificable a turno/span → entrada del verificador | Tomar `null` como prueba de que la persona no pidió el dato. Añadir una restricción sin respaldo. |
| Verificador y resolvers | Propuesta + entrada original y contexto acotado → plan de búsqueda tipado o motivo de no ejecución | Inventar fechas, intercambiar límites invertidos, relajar filtros o aceptar números solo por cercanía textual. |
| Herramientas | `buscar_viajes(PlanBusqueda) → Trips`, `consultar_politica(Tema) → Texto`; resolvers internos de fecha/hora, ciudad y cantidad como funciones puras cuando corresponda → valores tipados o aclaración | Generadores de SQL/URLs arbitrarias, SO, compra, cancelación efectiva, cobro o reserva. Solo el orquestador determina la función autorizada. |
| Presentación | Resultado de lectura validado, aclaración, rechazo o fallback técnico → mismo único asistente | Decir “no hay viajes” si no se buscó o si la herramienta falló. Prometer que una silla está reservada. |

Registro de proveedores: nombre, ID y revisión, runtime, habilitación, formato soportado (schema/JSON/texto, separados de la fiabilidad semántica), límites, perfil de recursos, coste conocido y disponibilidad. En el MVP solo se registra Ollama local. El registro de herramientas es un mapa cerrado de funciones/contratos y sus DTO públicos, no un catálogo que permita ejecutar nombres de función sugeridos por el modelo. Se reutiliza FastAPI, el adaptador Ollama, las tarjetas y el servicio actual; no se altera el endpoint público de búsqueda ni se introduce un microservicio obligatorio. La propuesta semántica interna evoluciona sin editar las etiquetas ni los esquemas v1/v2 congelados.

### Qué significa conservar restricciones

- **Fecha y hora.** El modelo identifica *la expresión y su alcance* (salida/llegada, negación, preferencia, corrección); el backend calcula valores en `America/Bogota` con reloj inyectable. No convertir «hasta las 3» en 15:00 si falta evidencia. Ventanas de salida y llegada son distintas e intersectan cuando ambas son restricciones. El filtro de llegada requiere una fuente autorizada con semántica de llegada; si no está disponible, avisar y no ejecutar una búsqueda más amplia haciéndola pasar por equivalente.
- **Pasajeros ≠ cupo mínimo.** «Somos dos adultos y dos niños» fija `group_size=4`; «que queden al menos seis sillas» fija `min_free_seats=6`. Si ambas aplican, `effective_min_seats=max(4,6)`, sin sumar ni interpretar edades/tarifas de niño. Un mínimo operativo por defecto de una silla se registra como default, no como si lo hubiera dicho el usuario. «$120.000 entre todos» no equivale a `$120.000 por persona`; no cambiar su unidad. Hasta comprobar el cálculo/servicio de totales, aclarar o informar que no se puede aplicar ese límite.
- **Cobertura independiente.** Verificar referencias y valores, detectar independientemente señales explícitas representables (p. ej. fechas literales y relativas, ventanas, cifras, unidad de tarifa y negaciones), cruzar con la evidencia de cada restricción y chequear conservación al bajar al plan. Clasificar como aplicada, preferencia no obligatoria, por resolver, contradicción o no soportada. Una obligatoria no aplicada bloquea la búsqueda. Los detectores son acotados; validar un JSON no garantiza haber entendido todos los regionalismos. Los casos desconocidos/ambiguos deben poder quedar sin decisión en vez de inferir un “completo” por ausencia de detección. Medir omisiones y falsos bloqueos, no prometer cobertura universal.
- **Contexto por campo.** Estado efímero de búsqueda activa y aclaración pendiente, con referencia a turno, y transición `nueva`, `continuar` o `corregir`; aplicar cambios solo después de validarlos. Una corrección sustituye únicamente lo indicado; una búsqueda nueva no hereda los filtros viejos. Si no está claro, preguntar. No usar el estado del cliente como autorización, no persistir texto de conversaciones, aislar sesiones/turnos y desechar respuestas que llegaron tras reset. En fase 2 definir la representación acotada y verificar reset y turnos fuera de orden antes de exponerla.

**Ejemplo:** con «Pamplona a Cúcuta mañana de 9 a 14, somos cuatro», si la propuesta omite `mañana`, el verificador reconoce la señal, resuelve la fecha con el reloj común cuando es inequívoca, y comprueba que llegó al plan junto con franja y cuatro sillas. Si la hora hubiera quedado ambigua o el modelo hubiera confundido salida con llegada, pregunta; no ejecuta sin ese filtro. Los tests deben demostrar tanto la recuperación como que los casos rechazados **no llaman** a la búsqueda.

### Presupuestos, fallos y observación

- **MVP:** como punto de partida, deadline monotónico de 12 s por turno (<16 s de la UI), máximo **una** generación, una llamada de búsqueda o política, y 4.096 tokens de contexto/384 de salida como techo inicial del perfil. Limitar cuerpo e historial antes de invocar; si la entrada excede el presupuesto, no truncar una restricción silenciosamente. Propagar el tiempo restante a modelo y herramienta sin confundir timeout por lectura con deadline global.
- **Admisión:** inicialmente una inferencia concurrente por runner local de laboratorio. Saturación o dependencia caída → fallo distinguible y búsqueda manual, sin cola ilimitada. Un timeout no libera capacidad si la llamada subyacente todavía ejecuta; medir recuperación tras errores. No cargar modelos grandes juntos ni habilitar fallback remoto por error local.
- **Recuperación:** resolución determinista solo de evidencia inequívoca y revalidación del plan; aclaración si hay ambigüedad; fallback manual si ya no queda tiempo/servicio. Los brazos posteriores pueden ensayar **una** segunda inferencia dentro del mismo deadline y límite total de dos, solo para una clase de fallo definida y anotando las regresiones. No reintentar rechazos, falta clara de datos o fallo de base cambiando de modelo.
- **Panel:** preservar los cuatro candados locales del backend (flag general, flag diagnóstico, `local` y loopback) más dev opt-in del navegador y la solicitud explícita. Añadir solo IDs enumerados de etapa/modelo/herramienta, tiempos y conteos acotados, nombres/estados de restricciones, razón de validación, recuperación y resultado. Sin spans textuales, historial, prompts, tokens, valores privados, SQL, filas ni excepciones crudas. Pruebas negativas de proyección, gating y reset; accesibilidad/voz son etapas posteriores con el mismo contrato textual.

## Experimento chico que permita decidir

**40 casos nuevos, antes de ejecutar los brazos.** Diez grupos primarios de cuatro: fechas explícitas, fechas relativas, intervalos y llegada, restricciones simultáneas, regionalismos, grupos y cupos, corrección/reset multivuelta, ambigüedad, fuera de dominio, escritura prohibida. Distribuir casos de más de una herramienta entre los grupos (p. ej. resolver fecha, validar ciudades y luego buscar); todos pertenecen a un solo grupo primario para el denominador. Redacción independiente sin mirar plantillas v2, sin tráfico real. Marcar antes de correr: reloj Bogotá fijo, conversaciones completas, restricción/unidad/turno, resultado esperado, si debe buscar, y IDs esperados en el fixture. Revisar en pareja casos ambiguos sin ver predicciones, versionar entradas y oráculo, y congelarlos juntos. **El holdout final existente queda sin abrir.**

| Brazo | Qué aísla |
|---|---|
| A — web actual | `84acb8f`, Qwen3-1.7B, prompt/esquema v1, comportamiento real actual. |
| B — referencia determinista D | Control `b6bfd00`; distinguir resolver del oráculo. Si un caso pide una capacidad ausente, cuenta como resultado observado/no soportado, no se modifica el denominador. |
| C — harness + un modelo | Mismo Qwen3-1.7B y digest que A, herramientas y cobertura verificable; congelar el nuevo esquema/prompt y declarar la diferencia. |
| D — harness especializado | Cambiar **un** componente de C por vez (p. ej., extractor de roles o clasificador). Para un adaptador, parear base/adaptador con el mismo runtime, precisión, prompt, revisión y casos. |
| E — selección dinámica | Solo con ≥2 modelos de uso comprobado. Comparar selección frente a cada modelo fijo sobre el mismo conjunto, contabilizando cambios de residencia y segundas llamadas. |

- Ejecutar los casos en el mismo orden fijado y con el mismo estado de referencia; usar un fixture congelado y verificaciones read-only en una base descartable con datos y reloj coherentes. D y brazos web deben usar el **mismo oráculo** (acción, IDs/orden de tarjetas bajo el mismo límite público, aclaración esperada o no despacho). Para validar también la cardinalidad completa, usar escenas con como máximo ocho coincidencias; no deducir el total de la lista truncada de A. No comparar `functional_key()` diagnóstico con consultas PostgreSQL como si fueran equivalentes. Las salidas truncadas, fallos de dependencia y no soportados permanecen en sus denominadores.
- Reportar por turno y conversación: éxito funcional, exactitud semántica por campo, conservación de restricciones explícitas, aclaraciones útiles/sobrantes y tasa de búsquedas indebidas; desglosar pérdidas silenciosas, recuperación acertada y regresiones inducidas por el orquestador. Presentar diferencias pareadas **ganadas/perdidas**, no solo promedios. Para brazos con recuperación separar la propuesta inicial del resultado final.
- Medir desde ingreso hasta respuesta p50/p95 y por etapa, ejecuciones frías aparte, llamadas por caso, tokens, pico RSS y VRAM total muestreada/ubicación Ollama; registrar máquina, revisión, cuantización, prompt y opciones. Sin tráfico externo, coste de API cero; tiempo de cómputo local no es coste energético medido. No ejecutar en paralelo ni atribuir consumo de otros procesos al modelo.
- Criterio de avance propuesto: ninguna escritura ni búsqueda por restricción obligatoria omitida en la muestra ni en pruebas dirigidas; mejora funcional neta frente a A; reportar si D sigue ganando y por qué; sin superar los límites interactivos y de recursos del equipo. Un escenario de 40 casos no demuestra generalización. Si se usa para ajustar, pasa a servir como diagnóstico y se necesita una muestra posterior independiente para comparar el cambio.

## Fases y revisión humana

1. **Esta entrega:** auditoría, fuentes, diseño y protocolo; no se evaluaron los 40 casos ni se tocó la app.
2. **MVP local propuesto:** Qwen3 ya instalado, un turno inferido como máximo, validación y herramientas read-only, pruebas por contrato y contra PostgreSQL, único asistente y panel local. Dar guía y lanzador reproducible sobre la infraestructura local existente y una prueba de navegador; no activar por defecto. Conservar fallback y presets por brazo.
3. **Alternativas:** primero validar el GGUF de [LFM2.5](harness-modelos-proveedores.md) con autorización explícita de descarga. Externos solo si se confirman permiso, credencial, cuota gratis, política de datos y desactivación de rutas pagas.
4. **Comparar y decidir:** congelar escenas nuevas, registrar ejecución inicial y publicar solo el informe local; escoger una responsabilidad entrenable según pérdidas observadas. El piloto LoRA/QLoRA, entrenamiento prolongado, uso del holdout o despliegue no vienen incluidos en esta aprobación.
