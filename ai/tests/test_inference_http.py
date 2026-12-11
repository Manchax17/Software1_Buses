import asyncio
import json
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from ai.inference.server import create_app


BODY = {"perfil": "base", "fecha_referencia": "2028-01-01", "historial": [], "consulta": "¿Qué viajes hay?"}
INTENT = {"intencion": "aclaracion", "origen": None, "destino": None, "fecha": None, "desde": None,
          "hasta": None, "pasajeros": None, "tarifa_maxima_cop": None, "politica": None, "faltantes": ["origen"]}
HEADERS = {"Authorization": "Bearer local-test-only-token-with-more-than-32-bytes"}
SETTINGS = {"AI_INFERENCE_TOKEN": HEADERS["Authorization"].split()[1], "AI_INFERENCE_BASE_MODEL": "qwen3:1.7b",
            "AI_INFERENCE_SPECIALIZED_MODEL": "adapted:local"}


def fake_response():
    return httpx.Response(200, json={"response": json.dumps(INTENT)})


class InferenceHTTPTest(TestCase):
    def app(self, handler):
        with patch.dict("os.environ", SETTINGS, clear=True):
            return create_app(transport=httpx.MockTransport(handler))

    def test_authentication_and_strict_operator_selected_profiles(self):
        calls = []

        def upstream(request):
            self.assertEqual(str(request.url), "http://127.0.0.1:11434/api/generate")
            self.assertNotIn("authorization", request.headers)
            payload = json.loads(request.content)
            self.assertNotIn("tools", payload)
            calls.append(payload["model"])
            return fake_response()

        with TestClient(self.app(upstream)) as client:
            for headers in ({}, {"Authorization": "Bearer wrong"}):
                response = client.post("/v1/infer", json=BODY, headers=headers)
                self.assertEqual((response.status_code, response.json(), response.headers["www-authenticate"]),
                                 (401, {"detail": "No autorizado"}, "Bearer"))
            for body in (BODY | {"url": "https://example.test"}, BODY | {"perfil": "other:tag"}):
                response = client.post("/v1/infer", json=body, headers=HEADERS)
                self.assertEqual((response.status_code, response.json()), (422, {"detail": "Consulta inválida"}))
            self.assertEqual(calls, [])
            for profile in ("base", "specialized"):
                response = client.post("/v1/infer", json=BODY | {"perfil": profile}, headers=HEADERS)
                self.assertEqual((response.status_code, response.json()), (200, {"intencion": INTENT}))
            self.assertEqual(calls, ["qwen3:1.7b", "adapted:local"])

    def test_liveness_is_local_and_readiness_checks_configured_models(self):
        models = [{"name": "qwen3:1.7b"}]
        calls = []

        def upstream(request):
            calls.append(request.url.path)
            return httpx.Response(200, json={"models": models})

        with TestClient(self.app(upstream)) as client:
            live = client.get("/health/live")
            self.assertEqual((live.status_code, live.json(), calls), (200, {"status": "ok"}, []))
            self.assertEqual(client.get("/health/ready").status_code, 401)
            self.assertEqual(calls, [])
            not_ready = client.get("/health/ready", headers=HEADERS)
            self.assertEqual((not_ready.status_code, not_ready.json(), calls), (503, {"detail": "Inferencia no disponible"}, ["/api/tags"]))
            models.append({"name": "adapted:local"})
            ready = client.get("/health/ready", headers=HEADERS)
            self.assertEqual((ready.status_code, ready.json()), (200, {"status": "ready"}))
        with patch.dict("os.environ", {}, clear=True), self.assertRaisesRegex(RuntimeError, "AI_INFERENCE_TOKEN"):
            create_app()

    def test_body_bounds_and_sanitized_dependency_failure(self):
        with TestClient(self.app(lambda request: httpx.Response(502, content=b"private upstream error"))) as client:
            response = client.post("/v1/infer", content=iter([b"x" * 9000, b"x" * 9000]), headers=HEADERS)
            self.assertEqual((response.status_code, response.json()), (413, {"detail": "Solicitud demasiado grande"}))
            response = client.post("/v1/infer", json=BODY | {"historial": ["a"] * 4}, headers=HEADERS)
            self.assertEqual((response.status_code, response.json()), (422, {"detail": "Consulta inválida"}))
            response = client.post("/v1/infer", json=BODY, headers=HEADERS)
            self.assertEqual((response.status_code, response.json()), (503, {"detail": "Inferencia no disponible"}))
        with TestClient(self.app(lambda request: httpx.Response(200, json={"response": '{"sql":"invalid"}'}))) as client:
            response = client.post("/v1/infer", json=BODY, headers=HEADERS)
            self.assertEqual((response.status_code, response.json()), (503, {"detail": "Inferencia no disponible"}))


class AdmissionTest(IsolatedAsyncioTestCase):
    async def test_inference_fails_fast_under_concurrent_load_and_times_out(self):
        entered, release = asyncio.Event(), asyncio.Event()

        async def upstream(request):
            entered.set()
            await release.wait()
            return fake_response()

        with patch.dict("os.environ", SETTINGS, clear=True), patch("ai.inference.server.DEADLINE_SECONDS", 0.25):
            app = create_app(transport=httpx.MockTransport(upstream))
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                async with asyncio.TaskGroup() as tasks:
                    first = tasks.create_task(client.post("/v1/infer", json=BODY, headers=HEADERS))
                    await asyncio.wait_for(entered.wait(), timeout=1)
                    overloaded = await client.post("/v1/infer", json=BODY, headers=HEADERS)
                    self.assertEqual((overloaded.status_code, overloaded.json()), (429, {"detail": "Inferencia ocupada"}))
                self.assertEqual((first.result().status_code, first.result().json()), (503, {"detail": "Inferencia no disponible"}))
                release.set()
                recovery = await client.post("/v1/infer", json=BODY, headers=HEADERS)
                self.assertEqual((recovery.status_code, recovery.json()), (200, {"intencion": INTENT}))
