# Diagnóstico de runtime: Qwen3, ventanas y adaptadores

## Por qué `response` salió vacío

En los registros congelados hay **400 respuestas visibles vacías**, las 200 de cada prompt del 4B con `think=true`. Todas tienen `done_reason=stop`, con `eval_count=115–198`, lejos del máximo 512. El archivo original conserva `response` pero no `thinking`: no se puede reconstruir ese canal para las 400 filas.

La sonda volvió a ejecutar seis consultas de desarrollo con la misma instrucción especializada y presupuesto. Cambiando sólo `think=false→true` bajo el esquema v2, **6/6** devolvieron `response=""` y un objeto de 12 campos dentro de `thinking`; terminaron con `stop`, 135–150 tokens de salida y 392–421 tokens de entrada. Cinco de esos objetos ocultos pasaban el contrato y uno contenía una fecha inexistente. No estaban ausentes por falta de generación ni por alcanzar 512. En esos seis casos, `think=false` con el mismo esquema produjo 6 visibles y 5 válidos; `think=false` con formato JSON genérico produjo 6 visibles y 0 válidos. La prueba aísla el resultado observable de esa configuración, no generaliza a otras versiones de Ollama ni autoriza usar `thinking` como respuesta.

La plantilla efectiva, guardada en el manifiesto A/B/C, abre `<think>` tras el prefijo de asistente cuando corresponde y serializa historial con `.Thinking` por separado de `.Content`. Transformers, en el piloto, renderiza `enable_thinking=False` como bloque vacío ya cerrado y decodifica texto libre sin gramática de Ollama. Cambian también el prompt (piloto corto vs especializado y esquema), precisión (BF16/NF4 de los pilotos vs tag Ollama), contexto (512 vs 2.048) y salida (160 vs 512 tokens). No atribuir diferencias sólo al motor ni comparar pérdidas de Transformers con exactitud Ollama como si fueran el mismo ensayo. Evidencia cruda: `.ai-lab/diagnosis-post/template-probe.json`.

## Las 398 ventanas no eran cotas intercambiadas

El número 398 cuenta el **primer** rechazo semántico de salida. Mirando todos los objetos parseables hay 406 inversiones de salida y 334 de llegada; pueden solaparse y una validación anterior puede ocultarlas. En los 398 rechazos de salida el gold tenía **`desde=null, hasta=null`**; cero eran un par esperado escrito al revés. Qwen3‑1.7B aportó 378 y 0.6B aportó 20. Los dos pares dominantes son `20:00–06:00` (176) y `20:00–05:00` (170), **346/398 (86,9 %)**. Aparecen en búsqueda, tarifa, políticas, ruido y otras categorías sin una ventana de salida solicitada. Esto es un patrón de cotas espurias, no resolución de intervalos nocturnos. No se intercambiaron ni se borraron límites para dar crédito. Se preservaron los registros por ID y configuración en `.ai-lab/diagnosis-audit/window-errors.json`.

## Carga efectiva y supervisión de los adaptadores

Se reabrieron los modelos base fijados y el último checkpoint de cada corrida en contenedores CUDA aislados y sin red, sin optimizador ni entrenamiento. Coincidieron SHA-256, claves y valores de los **112 tensores** de cada adaptador con el archivo `safetensors`. En `validation-00001`, desactivar y activar el adaptador en el mismo modelo cambió los logits (delta máximo **4,53125** LoRA y **0,67600** QLoRA). Eso demuestra que se cargó y actuó sobre el modelo, no que sea mejor.

Se verificó el mismo tokenizador y prompt que usó el piloto y que `completion_loss` ignora el prefijo (`-100`) y supervisa sólo el objeto de respuesta más EOS. En la sonda: **226 tokens de prefijo ignorados, 89 de respuesta supervisados**. Recalcular la entropía cruzada desplazada con `ignore_index=-100` produjo la misma pérdida de modelo, **0,821996** LoRA y **1,739948** QLoRA. El script de sonda usa máscara de atención explícita, no afirma que el warning histórico haya causado el resultado.

| Partición | Filas | Mín. / mediana / máx. de secuencia | Supera 512 |
|---|---:|---:|---:|
| Train | 5.600 | 301 / 318 / 365 | 0 |
| Desarrollo | 200 | 300 / 320 / 361 | 0 |
| Validación | 200 | 297 / 320,5 / 361 | 0 |

Ambos tokenizadores dieron la misma distribución con el prompt corto. El arranque previo con prompt largo abortó sin recortar; para los pilotos ejecutados no se observó truncamiento de entradas a 512. Alcanzar el máximo de **160 tokens generados** sí fue frecuente: LoRA **5→11** de 16 y QLoRA **10→7**; llegar al techo no prueba por sí solo que faltaba el cierre JSON. No se ha demostrado que elevarlo solucione la validez.

Aciertos crudos por campo en las mismas 16 validaciones: LoRA pasó de **0→1** en cada una de las cuatro cotas y mantuvo 0 en el resto; QLoRA mantuvo **2/16** en fecha y cayó de **1→0** en cada una de las cuatro cotas. Ambos tuvieron **0/16** campos esenciales completos, objetos válidos y exactos antes/después. Estas cifras crudas incluyen fallos de representación como incorrectos y no son una estimación de generalización. Evidencia: `.ai-lab/diagnosis-audit/pilot-scores.json` y `.ai-lab/diagnosis-post/reload-{lora-06,qlora-17}.json`. No se tocó el test final ni se reentrenó.
