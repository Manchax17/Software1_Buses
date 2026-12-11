"""Probe Dockerized inference with real Ollama or isolated HTTP fault injection."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import subprocess
import sys
from threading import Event, Thread
from time import monotonic, sleep

import httpx

URL = "http://127.0.0.1:8091"
QUERY = {"perfil": "base", "fecha_referencia": "2028-01-01", "historial": [], "consulta": "Busca viajes de Pamplona a Cúcuta."}
EXPECTED = {"intencion": "buscar_viajes", "origen": "Pamplona", "destino": "Cúcuta", "fecha": None,
            "desde": None, "hasta": None, "pasajeros": None, "tarifa_maxima_cop": None, "politica": None, "faltantes": []}


def request(path, *, query=None, authorized=True):
    headers = {"Authorization": "Bearer " + os.environ["AI_INFERENCE_TOKEN"]} if authorized else {}
    with httpx.Client(base_url=URL, timeout=14, trust_env=False) as client:
        return client.get(path, headers=headers) if query is None else client.post(path, json=query, headers=headers)


def expect(name, response, status, body=None):
    assert response.status_code == status, (name, response.status_code, status, response.text)
    if body is not None:
        assert response.json() == body, (name, response.json(), body)
    print(json.dumps({"check": name, "status": status}, ensure_ascii=False), flush=True)


def await_live():
    deadline = monotonic() + 10
    while True:
        try:
            response = request("/health/live", authorized=False)
            if response.status_code == 200:
                return response
        except httpx.ConnectError:
            pass
        if monotonic() >= deadline:
            raise RuntimeError("Uvicorn did not start")
        sleep(.1)


def base_checks():
    expect("liveness", await_live(), 200, {"status": "ok"})
    expect("readiness_authentication", request("/health/ready", authorized=False), 401, {"detail": "No autorizado"})
    expect("inference_authentication", request("/v1/infer", query=QUERY, authorized=False), 401, {"detail": "No autorizado"})
    expect("unlisted_profile_rejected", request("/v1/infer", query=QUERY | {"perfil": "qwen3:4b"}), 422, {"detail": "Consulta inválida"})
    expect("configured_models_ready", request("/health/ready"), 200, {"status": "ready"})


@contextmanager
def fault_upstream():
    entered, release = Event(), Event()

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, payload):
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            self.reply({"models": [{"name": os.environ["AI_INFERENCE_BASE_MODEL"]}]})

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            query = json.loads(data["prompt"])["consulta"]
            if query == "timeout probe":
                entered.set()
                release.wait(timeout=13)
            value = {"sql": "invalid"} if query == "invalid envelope probe" else EXPECTED
            self.reply({"response": json.dumps(value)})

    with ThreadingHTTPServer(("127.0.0.1", 11434), Upstream) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield entered, release
        finally:
            release.set()
            server.shutdown()
            thread.join(timeout=2)


def fault_checks():
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "ai.inference.server:create_app", "--factory",
                                "--host", "127.0.0.1", "--port", "8091", "--no-access-log"])
    try:
        with fault_upstream() as (entered, release):
            base_checks()
            expect("invalid_upstream_intent", request("/v1/infer", query=QUERY | {"consulta": "invalid envelope probe"}),
                   503, {"detail": "Inferencia no disponible"})
            with ThreadPoolExecutor(max_workers=1) as pool:
                start = monotonic()
                blocked = pool.submit(request, "/v1/infer", query=QUERY | {"consulta": "timeout probe"})
                assert entered.wait(timeout=3), "First request never reached the upstream socket"
                expect("admission_limit", request("/v1/infer", query=QUERY), 429, {"detail": "Inferencia ocupada"})
                expect("upstream_deadline", blocked.result(timeout=12), 503, {"detail": "Inferencia no disponible"})
                elapsed = monotonic() - start
                assert 9.0 <= elapsed <= 12.0, elapsed
                print(json.dumps({"check": "deadline_wall_seconds", "seconds": elapsed}), flush=True)
                release.set()
            expect("recovered_capacity_after_timeout", request("/v1/infer", query=QUERY), 200, {"intencion": EXPECTED})
        expect("readiness_after_upstream_stops", request("/health/ready"), 503, {"detail": "Inferencia no disponible"})
        expect("liveness_after_upstream_stops", request("/health/live", authorized=False), 200, {"status": "ok"})
        with fault_upstream():
            expect("readiness_recovered", request("/health/ready"), 200, {"status": "ready"})
    finally:
        process.terminate()
        process.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("real", "faults"))
    args = parser.parse_args()
    print(json.dumps({"mode": args.mode}), flush=True)
    if args.mode == "real":
        base_checks()
        response = request("/v1/infer", query=QUERY)
        expect("real_ollama_intent", response, 200)
        from asistente.contrato import validate_intent
        value = validate_intent(response.json()["intencion"])
        assert {key: value[key] for key in ("intencion", "origen", "destino")} == {
            key: EXPECTED[key] for key in ("intencion", "origen", "destino")}, value
        print(json.dumps({"check": "real_read_only_route", "intencion": value}, ensure_ascii=False), flush=True)
    else:
        fault_checks()


if __name__ == "__main__":
    main()
