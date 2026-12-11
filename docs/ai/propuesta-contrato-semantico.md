# Propuesta para el siguiente contrato semántico

Propuesta de revisión, no cambio del esquema v1/v2, ni de sus etiquetas. Separar lo que la persona pidió, lo que el backend derivó y lo que el backend finalmente ejecuta. Una intención válida no equivale a una disponibilidad confirmada.

| Concepto | Significado propuesto | Interpretación segura |
|---|---|---|
| `group_size` | Tamaño explícito o aritméticamente determinado del grupo | «Somos dos adultos y dos menores» → 4. «¿Quedan cuatro cupos?» no llena este campo. |
| `min_free_seats` | Umbral explícito de plazas libres, no un conteo de personas | «¿Quedan cuatro cupos?» → 4. Si ambos valores están presentes, la búsqueda debe satisfacer ambos. |
| `constraints` | Restricciones aportadas por el usuario, con campo, fragmento y turno | Fecha, origen, destino, salida, llegada, precio por silla; conservar las cotas explícitas y separar su interpretación. |
| `derived` | Valores calculados por el backend, sin autoridad de entrada del modelo | Fecha absoluta desde referente Bogotá; ID de ciudad canónico; `required_free_seats=max(1, group_size?, min_free_seats?)` para búsqueda comercial. El `1` no se guarda como tamaño del grupo. |

Los datos opcionales ausentes no implican un filtro ni una pregunta. Una restricción expresada pero no resoluble sí impide afirmar que la búsqueda la respeta: se pide aclaración cuando corresponde. En el objeto de propuesta, `null` puede marcar un campo no resuelto cuando la extracción conserva la evidencia; ni `""`, ni `0`, ni la ausencia de un campo significan lo mismo. La versión que se implemente debe definir esta distinción en su esquema y pruebas, no inferirla por coerción.

## Autoridad y estado

1. La entrada del intérprete contiene sólo consulta, contexto acotado y fecha/zona de referencia del servidor. El intérprete puede proponer intención y evidencia textual; no propone SQL, disponibilidad, precios reales ni una acción de escritura.
2. El backend verifica que la evidencia coincide con los turnos entregados. Una corrección aceptada de un campo reemplaza sólo ese campo; una mención en un turno anterior no es automáticamente una restricción vigente. Los valores heredados retienen el ID de turno, y el valor ambiguo no sobrescribe un estado válido.
3. El backend resuelve fechas relativas con reloj de Bogotá, mapea ciudades al catálogo y valida cotas inclusivas de salida y llegada por separado. `20:00–05:00` **no se intercambia**: se rechaza o se aclara si no hay evidencia de «al día siguiente» y un anclaje explícito. Si se admite nocturnidad en una versión futura, la fecha o el día relativo de cada cota deben formar parte del tipo validado.
4. La salida funcional distingue consulta de viajes, aclaración, consulta de política y rechazo. Una compra o cancelación no autorizada es rechazo, aunque pertenezca al dominio. Ninguna negativa se convierte en una operación ni en éxito de búsqueda.

### Ejemplo de separación

Entrada: «Somos dos. ¿Quedan cuatro plazas de Pamplona a Cúcuta mañana?»

- **Evidencia explícita:** grupo = 2, umbral = 4, origen/destino citados, fecha textual = «mañana».
- **Derivado por el backend:** `required_free_seats=4`, IDs de ciudades y fecha absoluta calculada con el día de referencia de Bogotá.
- **Respuesta operativa:** sólo la búsqueda pública autorizada puede devolver viajes, cupos y tarifas. El modelo no fija ninguno de esos valores.

Mantener dos métricas: extracción de evidencia/estado y equivalencia de resultados. Dos intenciones con evidencia distinta pueden coincidir en el fixture (por ejemplo, grupo de 4 frente a umbral de 4); eso no las hace semánticamente intercambiables. Antes de adoptar este contrato, adjudicar la [muestra estratificada](auditoria-semantica-v2.md) y presentar un cambio versionado, sin reescribir el benchmark histórico ni abrir el conjunto de prueba final.
