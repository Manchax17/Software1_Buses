# Publicación de `feat/ai-harness`: diagnóstico y próximo paso

**Estado:** `feat/ai-harness` local está limpia en `05d70816b4002138a466763cacf187507c227189`. `origin` es `https://github.com/Manchax17/Software1_Buses.git`. El `ls-remote --exit-code` de `refs/heads/feat/ai-harness` devolvió **2** (ref ausente). No se realizó un push efectivo, ni se creó `feat/ai-voice`.

## Qué exige la revisión

| Capa | Evidencia |
|---|---|
| Hook Git | `git config --show-origin --get core.hooksPath` no encuentra configuración; el Git común tiene `.git/hooks/pre-push.sample`, no `.git/hooks/pre-push` activo. |
| GitHub | API REST `rules/branches/feat%2Fai-harness` → `[]`; GraphQL `branchProtectionRules` → `nodes: []`, sin más páginas. Un `git push --dry-run` normal mostró `[new branch]` sin escribir la ref. El dry-run no es el push ni una aprobación de revisión. |
| Gentle Pi / Gentle AI | El preflight de publicación del flujo de esta sesión usa `gentle_review` (`assess`, `inspect`) sobre el rango comprometido `15cda2f21b76a845649bb211d25c3109fa17a72a..05d7081`. Entregó `rddLine:on`, `reviewDue:true`, `reviewDueReason:high_risk`, `candidate.consumed:false` (40 rutas, 4.120 líneas de diff). El binario de Gentle AI conserva la autoridad y emite la continuación nativa; la sesión aplica ese contrato antes de entregar. La inspección ofreció START; no se inició un linaje. |

Por lo tanto, no se observó un rechazo de GitHub ni una obligación en un hook del repositorio. Es un control **activo en el flujo de este agente**. La autorización del push ya existe; no se puede sustituir el recibo por un checklist, por el smoke ni por un informe de otro agente. No se deshabilitó, alteró ni eludió el control.

## Ruta local soportada; qué falta configurar

La [arquitectura oficial de Gentle Pi](https://github.com/Gentleman-Programming/gentle-pi/blob/main/docs/review-integration.md) confirma que el relay resuelve cada rol `provider/id` con el registro de modelos de la sesión y no pasa a otro modelo si falta una asignación. La [guía de modelos Pi](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/models.md#configure-a-compatible-endpoint) documenta Ollama por endpoint compatible. `127.0.0.1:11434` respondió y `qwen3:4b` está instalado. Es una ruta local soportada, pero no quedó confirmada su asignación a los revisores del perfil activo ni su capacidad para aprobar este candidato. No toqué el registro o perfil de tu usuario ni autoricé una revisión que pueda usar nube.

1. En el worktree `.ai-lab/worktrees/ai-harness`, abrí **Gentle Shell**. Dentro, `/gentle:rdd` muestra modo y fuente; salí sin cambiarlos.
2. Si aún no figura un proveedor local, agregalo al `models.json` del hogar activo de Pi (`/home/manchax/.gentle-shell/agent/models.json` en esta sesión). **Combiná** esta entrada con las existentes, no reemplaces el archivo completo. `apiKey` es el literal que espera el adaptador; Ollama local no lo usa como credencial. La ventana real del modelo debe alcanzar la del prompt emitido; un conector instalado no garantiza que un alcance grande quepa o que el resultado sea admisible.

```json
{
  "providers": {
    "ollama": {
      "baseUrl": "http://127.0.0.1:11434/v1",
      "api": "openai-completions",
      "apiKey": "ollama",
      "models": [{ "id": "qwen3:4b" }]
    }
  }
}
```

3. En `/model`, comprobá que el registro reconoce `ollama/qwen3:4b`. En `/gentle:profiles`, asigná ese modelo local a `review-risk`, `review-resilience`, `review-readability`, `review-reliability`, `review-refuter` y `review-validator` en el perfil que use la sesión. No alcanza con cambiar el modelo del chat; los roles se resuelven aparte. Dejá desactivado cualquier enrutamiento remoto en esos roles.
4. Decime qué perfil quedó activo **o** pedí desde esa sesión: «Revisá nativamente el rango comprometido `15cda2f21b76a845649bb211d25c3109fa17a72a..05d7081`, con los roles de revisión en Ollama local y sin servicios de pago; si aprueba, ejecutá el push autorizado». Resolvé el consentimiento emitido por el host para **ese** candidato. Si el proveedor informa presupuesto insuficiente, salida no válida o que no puede ejecutar el perfil local, no hay aprobación: no se sustituye el resultado ni se publica. No hace falta autorizar el push de nuevo.
5. **Solo con el rango aprobado y la revisión nativa cerrada con su acuse**, el comando previamente autorizado y su comprobación son:

```bash
git -C .ai-lab/worktrees/ai-harness push -u origin feat/ai-harness
git -C .ai-lab/worktrees/ai-harness ls-remote --exit-code --heads origin refs/heads/feat/ai-harness
# Debe mostrar: 05d70816b4002138a466763cacf187507c227189 refs/heads/feat/ai-harness
```

Después de comprobar esa igualdad se puede crear el worktree `.ai-lab/worktrees/ai-voice` desde ese SHA. Ningún procedimiento de esta guía habilita force push, merge, cambios a develop o publicación de voz.
