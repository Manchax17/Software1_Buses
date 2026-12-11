# Comparación experimental A/B/C

No importa el backend de producción, no abre PostgreSQL, no ejecuta acciones y no cambia el contrato v2. Usá Ollama local sin otros modelos residentes; el runner acepta sólo el SHA-256 congelado de `development.jsonl`.

```bash
PYTHONPATH=backend/src python3 -m ai.diagnostics.compare \
  --dataset .ai-lab/corpus-v2/development.jsonl --output .ai-lab/diagnosis-abc
```

| Diseño | Qué resuelve el modelo | Qué resuelve código | Inferencias previstas |
|---|---|---|---:|
| A | Los 12 campos v2, prompt especializado original | Validación y consulta en fixture | 1 |
| B | Intención, origen, destino y tema en un objeto compacto | Fechas, cotas, cupos, tarifa, ciudades permitidas, referencias explícitas y validación | 1 |
| C | Primero intención; segundo origen, destino y tema cuando no hay rechazo | Mismo backend experimental de B | 1–2 |

B/C reciben sólo fecha de referencia, historial y última consulta; no leen ID, categoría ni respuesta esperada durante la inferencia. Usan proyección con catálogo cerrado y vacío explícito para datos no propuestos; esto no significa que `""` sea equivalente a `null` en el contrato público. Las propuestas de ciudad necesitan evidencia de mención en la conversación, y una corrección explícita en historial puede cambiar el destino al retomar la ruta. El parser sólo resuelve formas que reconoce; la prueba no demuestra comprensión de lenguaje abierto, entidades desconocidas, horas nocturnas ni diálogo arbitrario. Ninguna alternativa almacena estado de producción.

El diseño se fijó antes de la corrida y no se ajusta a sus resultados. Mismo Qwen3 4B, calentamiento excluido y orden rotado por consulta. Semilla 42, temperatura cero, razonamiento explícitamente desactivado, contexto 2.048 y salida hasta 512 tokens en todas las fases. Se comprueba GPU en cada observación; se registran conteos `prompt_eval_count` y `eval_count`, razón de cierre, tamaño del canal de razonamiento, tiempos de cada llamada y tiempo hasta el objeto validado/rechazado. C puede usar una sola llamada al clasificar rechazo. La latencia no incluye PostgreSQL, red de producción ni render del navegador.

El éxito funcional usa el mismo fixture de 36 días desde la referencia para cada caso: debe devolver la misma acción y ruta/fecha visible, y los mismos primeros ocho viajes en orden. En aclaraciones, políticas y rechazos se compara la acción observable, no se inventa una búsqueda. Se aplican filtros de disponibilidad, presupuesto y ventanas; las respuestas inválidas no se ejecutan. El fixture reproducible no mide concordancia con datos reales; algunas restricciones distintas podrían producir el mismo resultado en una consulta particular. La [auditoría](auditoria-evaluador-v2.md) separa métricas estrictas, normalizadas, por campo, esenciales y funcionales. No se usa `test.jsonl`.
