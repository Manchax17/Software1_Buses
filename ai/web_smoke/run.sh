#!/usr/bin/env bash
# Uses only a newly created, disposable PostgreSQL container and loopback services.
set -euo pipefail
out=${1:?Pass a new absolute path for browser evidence}
python=${PYTHON_BIN:-"$PWD/backend/.venv/bin/python"}
[[ "$out" == /* && -x "$python" ]]
mkdir "$out"
export POSTGRES_PASSWORD
POSTGRES_PASSWORD=$(openssl rand -hex 24)
db="transpamplona-ai-browser-$$"
backend_pid= frontend_pid= db_started=0
cleanup() {
  if [[ -n "$frontend_pid" ]]; then kill -- "-$frontend_pid" 2>/dev/null || true; fi
  if [[ -n "$backend_pid" ]]; then kill "$backend_pid" 2>/dev/null || true; fi
  if [[ "$db_started" == 1 ]]; then docker stop "$db" >/dev/null; fi
}
trap cleanup EXIT
export API_PORT=${API_PORT:-58003} UI_PORT=${UI_PORT:-55173}
docker run -d --rm --name "$db" -e POSTGRES_PASSWORD -e POSTGRES_DB=ai_browser_test \
  -p 127.0.0.1::5432 postgres:18-alpine > "$out/container-id"
db_started=1
host_port=$(docker port "$db" 5432/tcp)
export DATABASE_URL="postgresql+asyncpg://postgres:$POSTGRES_PASSWORD@${host_port}/ai_browser_test"
unset POSTGRES_PASSWORD
# Wait for the final TCP listener, not the temporary Unix-socket initializer.
timeout 30s bash -c 'until docker exec "$1" pg_isready -h 127.0.0.1 -U postgres -d ai_browser_test >/dev/null 2>&1; do sleep 1; done' _ "$db"
export ENVIRONMENT=local ASISTENTE_IA_LOCAL=1 SCHEDULER_ENABLED=0 SMTP_ENABLED=0 WOMPI_ENABLED=0
(
  cd backend
  "$python" -m alembic upgrade head
  "$python" scripts/seed_dev.py --diciembre-2026 --confirmar-base ai_browser_test
) > "$out/database.log" 2>&1
if [[ "${AI_WEB_SMOKE_TRACE:-0}" == 1 ]]; then
  PYTHONPATH="$PWD/backend/src" "$python" ai/web_smoke/trace_api.py > "$out/api-live.log" 2>&1 &
else
  PYTHONPATH="$PWD/backend/src" "$python" -m uvicorn main:app --host 127.0.0.1 --port "$API_PORT" --no-access-log > "$out/api-live.log" 2>&1 &
fi
backend_pid=$!
export VITE_ASISTENTE_IA_LOCAL=1 VITE_PROXY_TARGET="http://127.0.0.1:$API_PORT"
setsid bash -c 'cd frontend; exec npm run dev -- --host 127.0.0.1 --port "$UI_PORT" --strictPort' > "$out/vite.log" 2>&1 &
frontend_pid=$!
timeout 30s bash -c 'until curl --max-time 2 -fsS "http://127.0.0.1:$UI_PORT/api/ciudades" >/dev/null 2>&1; do kill -0 "$1" "$2" || exit 1; sleep 1; done' _ "$backend_pid" "$frontend_pid"
base="http://127.0.0.1:$UI_PORT"
status_live=0
node ai/web_smoke/browser.mjs "$base" "$out/live.json" live || status_live=$?
kill "$backend_pid"
wait "$backend_pid" || true
backend_pid=
# Inject connection refusal only in a new backend process. Never stop the host Ollama.
PYTHONPATH="$PWD/backend/src" "$python" - > "$out/api-unavailable.log" 2>&1 <<'PY' &
import os
from http.client import HTTPConnection
import uvicorn
from asistente import ollama
ollama.HTTPConnection = lambda host, port, timeout: HTTPConnection('127.0.0.1', 1, timeout=timeout)
uvicorn.run('main:app', host='127.0.0.1', port=int(os.environ['API_PORT']), access_log=True)
PY
backend_pid=$!
timeout 30s bash -c 'until curl --max-time 2 -fsS "http://127.0.0.1:$UI_PORT/api/ciudades" >/dev/null 2>&1; do kill -0 "$1" || exit 1; sleep 1; done' _ "$backend_pid"
status_unavailable=0
node ai/web_smoke/browser.mjs "$base" "$out/unavailable.json" unavailable || status_unavailable=$?
printf 'Browser exit codes: live=%s unavailable=%s\n' "$status_live" "$status_unavailable"
if [[ "$status_live" != 0 || "$status_unavailable" != 0 ]]; then exit 1; fi
