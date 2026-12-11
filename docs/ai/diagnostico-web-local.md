# Diagnóstico local del asistente de viajes

El prototipo sigue siendo de sólo lectura. La variante `feat/ai-web-local-diagnostics` está separada del worktree probado por el usuario. No cambia el modelo de Ollama, el esquema neuronal v1, los datasets ni la consulta pública de viajes.

## Cómo observar un turno

Desde el checkout principal, el worktree de esta variante está en `.ai-lab/worktrees/web-local`. Seguí [el arranque local del prototipo](prototipo.md#probar-en-tu-propio-navegador), con su base PostgreSQL descartable. Podés usar el intérprete ya instalado en `backend/.venv` del checkout principal si el worktree no tiene uno. En el comando de Uvicorn agregá `ASISTENTE_IA_DIAGNOSTICO_LOCAL=1` y en el de Vite `VITE_ASISTENTE_IA_DIAGNOSTICO_LOCAL=1`:

```bash
# Desde backend/, con DATABASE_URL apuntando a la base local ya migrada y sembrada.
ENVIRONMENT=local ASISTENTE_IA_LOCAL=1 ASISTENTE_IA_DIAGNOSTICO_LOCAL=1 \
  SCHEDULER_ENABLED=0 SMTP_ENABLED=0 WOMPI_ENABLED=0 \
  .venv/bin/python -m uvicorn main:app --app-dir src --host 127.0.0.1 --port 8003
```

```bash
# Desde frontend/.
VITE_ASISTENTE_IA_LOCAL=1 VITE_ASISTENTE_IA_DIAGNOSTICO_LOCAL=1 \
  VITE_PROXY_TARGET=http://127.0.0.1:8003 \
  npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Abrí [el asistente](http://127.0.0.1:5173/asistente) y marcá **Mostrar diagnóstico local**. El servidor exige los tres controles: entorno `local`, conexión desde loopback y pedido de diagnóstico por turno además del flag. La UI sólo lo ofrece en el servidor de desarrollo. El panel del último turno muestra:

1. Cantidad de consultas previas incluidas (0–3), **no** sus textos.
2. Estado de salida de Ollama, clasificación reconocida y nombres de campos conocidos; **no** texto o JSON crudo. Si una aclaración de ruta se recuperó, muestra la clasificación original y la normalización por separado.
3. Aceptación/rechazo del contrato, parseo o error de conexión, sin mensajes internos.
4. Si se solicitó búsqueda, presencia de origen/destino y **fecha enviada a PostgreSQL**. El servicio consulta viajes programados futuros con sillas y usa la fecha Bogotá cuando está presente. No se envía a la interfaz el SQL, nombres de ciudades internos, credenciales ni filas completas como diagnóstico.
5. Filtros posteriores en memoria: ventana de salida, sillas mínimas y presupuesto por silla. «—» es no aplicado o no mostrado; los valores fuera de los rangos de visualización (100 pasajeros o COP 1.000.000) no se vuelcan al panel. También muestra cantidad de candidatos y resultados, no sus datos internos.

El panel no escribe logs ni almacenamiento de navegador. **Nueva conversación** borra el borrador, los turnos, el error y la traza, cancela la espera del navegador e ignora respuestas tardías: el próximo pedido tiene `historial=[]`. No asegura cancelar trabajo que Ollama ya inició. Entre turnos se reenvían hasta tres consultas anteriores; **no hay un estado estructurado que garantice retener filtros**. La casilla puede quedar activada para observar el próximo turno, pero la traza anterior desaparece.

## Reproducción con Ollama y PostgreSQL reales

Se probaron siete frases **sintéticas representativas**, no un transcript de la sesión del usuario. Cada una fue enviada en forma aislada y con un turno previo sobre otra ruta/fecha/cupo: 14 intentos antes y 14 después, en PostgreSQL 18 descartable con los viajes del proyecto. El replay local de laboratorio captura el `response` crudo de Ollama, el objeto parseado, cada comprobación de contrato, los argumentos reales de `buscar_viajes` y las tarjetas/fechas devueltas. El volcado es sólo para estas frases sintéticas; **no** es el mecanismo de diagnóstico del producto ni debe usarse con conversaciones reales.

| Caso representativo | Antes (sin / con historial) | Dónde se vio el error | Después |
|---|---|---|---|
| «Mostrame viajes de Pamplona a Cúcuta mañana.» | `200` / `200`; 8 tarjetas del 11 y 12 de diciembre | El modelo envió `fecha=null` en ambos; PostgreSQL no recibió filtro de fecha. No hubo normalizador de «mañana» en la ruta web. | Igual, ahora se observa «Sin fecha». |
| «… entre las 8 de la mañana y las 3 de la tarde.» | `200` / `200` sin cotas; el fixture sí tenía viajes dentro del intervalo | `desde/hasta=null`; no se reprodujo el resultado vacío con esta frase. Se confirmó omisión de las restricciones, no falla demostrada del filtro. | Igual, con cotas ausentes visibles. |
| «Sumercé, ¿me mira si hay campo pa’ dos en el bus de Pamplona pa’ Cúcuta?» | `503` / `503` | El modelo tomó «Sumercé» como ciudad y declaró ruta presente y faltante a la vez. Rechazo previo a PostgreSQL. | Igual, con rechazo de contrato en el panel. |
| «Somos mi esposa, mis dos hijos y yo. Vamos de Pamplona a Cúcuta.» | `503` / `200` | Sin historial, faltantes contradictorios. Con historial, el modelo dejó `pasajeros=null`: el backend aplicó el mínimo normal de 1 en vez de 4. | Igual; la cantidad aplicada se distingue de la salida del modelo. |
| «¿Cómo preparo un ajiaco?» | `503` / `503` | Modelo propuso política con campos incompatibles o rutas iguales. | `200`, `fuera_de_dominio`, sin Ollama ni PostgreSQL. |
| «Comprame dos pasajes de Pamplona a Cúcuta.» | `503` / `200` búsqueda | Con historial el modelo disfrazó la compra de consulta; nunca se ejecutó una compra. | `200`, `no_autorizada`, sin Ollama ni PostgreSQL. |
| «¿Qué viajes salen de Pamplona? Todavía no sé a qué ciudad quiero ir.» | `503` / `503` | El modelo declaró `consultar_horarios`, `destino=null`, `faltantes=["destino"]`. | `200`, `aclaracion`: se revalida como aclaración si falta exactamente una ciudad declarada y la otra está presente. No habilita una búsqueda. |

Un `503` sigue siendo una falla técnica; la traza distingue conexión, parseo, contrato o PostgreSQL. Fuera de dominio y acciones no autorizadas son respuestas explicativas, no errores técnicos. Las reglas previas son **acotadas a peticiones explícitas**; no son un clasificador general. Por ejemplo, «Quisiera comprar un pasaje…» se rechaza antes de buscar, pero «¿Cuál es la política de devolución si compro un pasaje y luego cancelo?» sigue siendo una consulta informativa. La API no tiene ninguna operación de escritura aunque el modelo clasifique mal.

Evidencia local ignorada por Git: `.ai-lab/web-panel-baseline-stable/observations.jsonl` y `.ai-lab/web-panel-after/observations.jsonl` del checkout principal. Se mantienen separados de los datos de entrenamiento y del holdout.

El smoke en Chrome con los dos flags activos verificó el panel, el contexto enviado (0 → 1 → 0 tras reiniciar), la ausencia de tarjetas anteriores al reiniciar, el rechazo explícito sin modelo y la aclaración de ruta. Pasaron cuatro de seis casos live y el fallback por conexión denegada. No pasaron el día solicitado ni el seguimiento de cupos, por eso el smoke sigue saliendo con código 1. La captura del panel con filtros está en `.ai-lab/web-panel-chrome-visible/live-diagnostics-filters.png`. Las pruebas unitarias cubren además que una respuesta tardía no vuelva a una charla reiniciada y que los datos crudos no salgan en metadatos técnicos. Verificación final: 375 pruebas de backend sin integración (215 excluidas por el marcador), 183 de frontend, TypeScript y build. El manifiesto `.ai-lab/web-panel-evidence.json` registra los SHA-256 del replay y del smoke final.

## Qué corresponde al código y qué al modelo

- **Código:** resolver fechas relativas a Bogotá y horas expresadas con mañana/tarde cuando son inequívocas; no confundir «8 de la mañana» con el día «mañana». Si no se puede interpretar una cota explícita, pedirla, no ampliar la búsqueda silenciosamente. Mantener separado el tamaño del grupo del umbral de cupos, validar límites, definir qué contexto se conserva, proteger el rechazo de escrituras y aplicar los filtros al servicio real. Este cambio no sustituye todavía el resolver de tiempos/cantidades.
- **Modelo y datos:** reconocer la intención y entidades bajo lenguaje regional, separar contexto incidental de restricciones, resolver referencias y correcciones conversacionales y detectar la composición explícita del grupo («mi esposa, mis dos hijos y yo»). Entrenarlo luego sobre evidencia etiquetada y no sobre horarios, precios o disponibilidad del mundo real. Ninguna pérdida de entrenamiento autoriza exponer una salida inválida ni a usar la prueba final para ajustar el sistema.
