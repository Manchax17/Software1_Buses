#!/usr/bin/env bash
set -euo pipefail

usage() {
    printf '%s\n' 'Uso: bash start_ai_lab.sh [--api-port PUERTO] [--ui-port PUERTO] [--model qwen3:0.6b|qwen3:1.7b|qwen3:4b] [--voice]' \
        'Inicia el asistente local con un PostgreSQL descartable propio. No descarga pesos, imágenes ni dependencias.' \
        'Puertos por defecto: API 8003, navegador 5173. Modelo: qwen3:1.7b. Ctrl+C detiene solo este laboratorio.' \
        '--voice: usa el laboratorio de voz existente. AI_VOICE_PORT=8771, AI_VOICE_STT=small, AI_VOICE_TTS=es_MX-ald-medium (valores por defecto).'
}
fail() { printf 'Laboratorio: %s\n' "$1" >&2; exit 1; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
api_port=8003 ui_port=5173 model=qwen3:1.7b voice=0
while (( $# )); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --voice) voice=1; shift ;;
        --api-port|--ui-port|--model)
            (( $# >= 2 )) || fail "falta el valor para $1"
            case "$1" in --api-port) api_port=$2 ;; --ui-port) ui_port=$2 ;; --model) model=$2 ;; esac
            shift 2 ;;
        *) usage >&2; fail "opción no reconocida: $1" ;;
    esac
done
case "$model" in qwen3:0.6b|qwen3:1.7b|qwen3:4b) ;; *) fail 'modelo fuera de la lista local' ;; esac
for bin in docker curl node npm setsid git; do command -v "$bin" >/dev/null || fail "falta $bin"; done
main=$(git -C "$root" rev-parse --path-format=absolute --git-common-dir)
main=${main%/.git}
python="$root/backend/.venv/bin/python"
[[ -x $python ]] || python="$main/backend/.venv/bin/python"
[[ -x $python ]] || fail 'falta backend/.venv; prepará el entorno indicado en README.md'
if [[ ! -d $root/frontend/node_modules && -d $main/frontend/node_modules ]]; then
    ln -s -- "$main/frontend/node_modules" "$root/frontend/node_modules"
fi
[[ -x $root/frontend/node_modules/.bin/vite ]] || fail 'faltan las dependencias frontend indicadas en README.md'
ports=("$api_port" "$ui_port")
if (( voice )); then
    voice_port=${AI_VOICE_PORT:-8771}
    voice_stt=${AI_VOICE_STT:-small}
    voice_tts=${AI_VOICE_TTS:-es_MX-ald-medium}
    case "$voice_stt" in base|small) ;; *) fail 'perfil STT local no reconocido' ;; esac
    case "$voice_tts" in es_MX-ald-medium|es_ES-davefx-medium) ;; *) fail 'perfil TTS local no reconocido' ;; esac
    voice_python="$main/.ai-lab/voice-runtime/.venv/bin/python"
    voice_models="$main/.ai-lab/voice-runtime/models"
    [[ -x $voice_python ]] || fail 'falta el entorno Python 3.12 del laboratorio de voz'
    [[ -s $voice_models/whisper-$voice_stt/model.bin && -s $voice_models/$voice_tts/$voice_tts.onnx && -s $voice_models/$voice_tts/$voice_tts.onnx.json ]] \
        || fail 'faltan los modelos de voz seleccionados; no se descargan'
    ports+=("$voice_port")
fi
"$python" - "${ports[@]}" <<'PY'
import socket
import sys

try:
    ports = [int(p) for p in sys.argv[1:]]
    if len(set(ports)) != len(ports) or any(not 1024 <= p <= 65535 for p in ports):
        raise ValueError()
except ValueError:
    sys.exit('Laboratorio: los puertos deben ser distintos y estar entre 1024 y 65535')
for port in ports:
    try:
        with socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(('127.0.0.1', port))
    except OSError:
        sys.exit(f'Laboratorio: el puerto {port} no está disponible en loopback')
PY
"$python" -I -c 'import alembic, asyncpg, fastapi, uvicorn' || fail 'el entorno backend no tiene las dependencias de la aplicación'
curl --noproxy '*' -fsS --max-time 3 http://127.0.0.1:11434/api/tags | "$python" -I -c \
    'import json,sys; sys.exit(sys.argv[1] not in {m["name"] for m in json.load(sys.stdin)["models"]})' "$model" \
    || fail 'Ollama no respondió o no tiene instalado el modelo local indicado'
docker=(docker --host unix:///var/run/docker.sock)
"${docker[@]}" image inspect postgres:18-alpine >/dev/null 2>&1 || fail 'postgres:18-alpine no está disponible en el Docker local; no se descarga automáticamente'

work=$(mktemp -d)
mkdir "$work/runtime"
api_pid='' ui_pid='' voice_pid=''
cleanup() {
    status=$?
    trap - EXIT INT TERM
    for pid in "$ui_pid" "$api_pid" "$voice_pid"; do
        if [[ -n $pid ]]; then kill -TERM -- "-$pid" 2>/dev/null || true; fi
    done
    for pid in "$ui_pid" "$api_pid" "$voice_pid"; do if [[ -n $pid ]]; then wait "$pid" 2>/dev/null || true; fi; done
    if [[ -s $work/container ]]; then
        IFS= read -r cid < "$work/container" || true
        if [[ $cid =~ ^[0-9a-f]{64}$ ]]; then
            "${docker[@]}" stop -t 5 "$cid" >/dev/null || printf 'Laboratorio: no se pudo detener su contenedor %s\n' "$cid" >&2
        fi
    fi
    rm -rf -- "$work"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
password=$("$python" -I -c 'import secrets; print(secrets.token_hex(24))')
db=transpamplona_harness_test
POSTGRES_PASSWORD="$password" "${docker[@]}" run --rm -d --pull never --cidfile "$work/container" \
    -e POSTGRES_PASSWORD -e "POSTGRES_DB=$db" -p 127.0.0.1::5432 postgres:18-alpine >/dev/null
IFS= read -r cid < "$work/container" || true
addr=$("${docker[@]}" port "$cid" 5432/tcp)
[[ $addr =~ ^127\.0\.0\.1:[0-9]{1,5}$ ]] || fail 'PostgreSQL no tiene un único puerto loopback'
for ((attempt=0; attempt<40; attempt++)); do
    "${docker[@]}" exec "$cid" pg_isready -h 127.0.0.1 -U postgres -d "$db" >/dev/null 2>&1 && break
    sleep 0.5
done
(( attempt < 40 )) || fail 'PostgreSQL no quedó disponible'

api_env=(env -i "PATH=$PATH" "HOME=$HOME" "LANG=${LANG:-C.UTF-8}" ENVIRONMENT=local DEBUG=false
    "DATABASE_URL=postgresql+asyncpg://postgres:$password@$addr/$db"
    "ALEMBIC_DATABASE_URL=postgresql+asyncpg://postgres:$password@$addr/$db"
    "PYTHONPATH=$root/backend/src" SCHEDULER_ENABLED=false SMTP_ENABLED=false WOMPI_ENABLED=false
    "JWT_SECRET=$("$python" -I -c 'import secrets; print(secrets.token_hex(32))')"
    ASISTENTE_IA_LOCAL=1 ASISTENTE_IA_HARNESS_LOCAL=1 ASISTENTE_IA_DIAGNOSTICO_LOCAL=1 "ASISTENTE_IA_MODELO_LOCAL=$model")
unset password
cd "$work/runtime"
"${api_env[@]}" "$python" -m alembic -c "$root/backend/alembic.ini" upgrade head > "$work/db.log" 2>&1 \
    || fail 'falló Alembic en PostgreSQL descartable'
"${api_env[@]}" "$python" "$root/backend/scripts/seed_dev.py" --diciembre-2026 --confirmar-base "$db" >> "$work/db.log" 2>&1 \
    || fail 'falló la carga de datos sintéticos'
if (( voice )); then
    secret=$("$python" -I -c 'import secrets; print(secrets.token_hex(32))')
    setsid env -i "PATH=$PATH" "HOME=$HOME" "LANG=${LANG:-C.UTF-8}" \
        "AI_VOICE_SECRET=$secret" "AI_VOICE_STT=$voice_stt" "AI_VOICE_TTS=$voice_tts" \
        "$voice_python" -B "$root/ai/voice_worker.py" --port "$voice_port" --models "$voice_models" &
    voice_pid=$!
    api_env+=(ASISTENTE_IA_VOZ_LOCAL=1 "AI_VOICE_SECRET=$secret" "AI_VOICE_PORT=$voice_port" "AI_VOICE_ORIGIN=http://127.0.0.1:$ui_port")
    unset secret
fi
setsid "${api_env[@]}" "$python" -m uvicorn main:app --app-dir "$root/backend/src" --host 127.0.0.1 --port "$api_port" &
api_pid=$!
cd "$root/frontend"
setsid env -i "PATH=$PATH" "HOME=$HOME" "LANG=${LANG:-C.UTF-8}" VITE_API_URL=/api "VITE_PROXY_TARGET=http://127.0.0.1:$api_port" \
    VITE_ASISTENTE_IA_LOCAL=1 VITE_ASISTENTE_IA_HARNESS_LOCAL=1 VITE_ASISTENTE_IA_DIAGNOSTICO_LOCAL=1 "VITE_ASISTENTE_IA_VOZ_LOCAL=$voice" \
    npm run dev -- --host 127.0.0.1 --port "$ui_port" --strictPort &
ui_pid=$!
for ((attempt=0; attempt<40; attempt++)); do
    kill -0 "$api_pid" "$ui_pid" 2>/dev/null || fail 'el backend o el frontend terminó durante el arranque'
    curl --noproxy '*' -fsS --max-time 1 "http://127.0.0.1:$api_port/" >/dev/null 2>&1 && \
        curl --noproxy '*' -fsS --max-time 1 "http://127.0.0.1:$ui_port/asistente" >/dev/null 2>&1 && break
    sleep 0.5
done
(( attempt < 40 )) || fail 'el servidor web no quedó disponible'
if (( voice )); then
    kill -0 "$voice_pid" 2>/dev/null || fail 'el worker de voz terminó durante el arranque'
    curl --noproxy '*' -fsS --max-time 3 "http://127.0.0.1:$api_port/api/asistente/voz/estado" | "$python" -I -c \
        'import json, sys; sys.exit(json.load(sys.stdin).get("disponible") is not True)' \
        || fail 'el worker de voz no está listo'
    printf 'Voz local: %s y %s (CPU).\n' "$voice_stt" "$voice_tts"
fi
printf '\nAsistente listo: http://127.0.0.1:%s/asistente (modelo local %s). Ctrl+C para detener.\n' "$ui_port" "$model"
wait -n "$api_pid" "$ui_pid"
