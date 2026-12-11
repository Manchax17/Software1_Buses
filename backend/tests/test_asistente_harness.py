import asyncio
from datetime import date, datetime, timezone
from threading import Event
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from asistente.harness import providers, router as module, tools
from compartido.database import get_session


URL = "/asistente/harness/consulta"


def proposal(**overrides):
    return dict(intencion="buscar_viajes", origen="Pamplona", destino="Cúcuta", politica=None,
                restricciones=[]) | overrides


@pytest.fixture
async def harness(monkeypatch):
    monkeypatch.setenv("ASISTENTE_IA_LOCAL", "1")
    monkeypatch.setenv("ASISTENTE_IA_HARNESS_LOCAL", "1")
    monkeypatch.setenv("ASISTENTE_IA_DIAGNOSTICO_LOCAL", "1")
    monkeypatch.setattr(module.settings, "environment", "local")
    monkeypatch.setattr(module, "today", lambda: date(2026, 12, 14))
    model = AsyncMock(return_value=proposal())
    monkeypatch.setattr(module, "generate", model)
    monkeypatch.setattr(tools.despacho, "listar_ciudades", AsyncMock(return_value=[
        SimpleNamespace(nombre="Pamplona"), SimpleNamespace(nombre="Cúcuta"), SimpleNamespace(nombre="Ocaña")]))
    sample = dict(id_viaje=7, origen="Pamplona", destino="Cúcuta", tarifa_base=Decimal("30000.00"),
                  fecha_hora_salida=datetime(2026, 12, 15, 14, tzinfo=timezone.utc), sillas_disponibles=6,
                  placa_bus="PRIVADO")
    search = AsyncMock(return_value=[SimpleNamespace(**(sample | point)) for point in (
        {"id_viaje": 5, "sillas_disponibles": 4}, {"id_viaje": 6, "tarifa_base": Decimal("31000")}, {},
        {"id_viaje": 8, "fecha_hora_salida": datetime(2026, 12, 15, 23, tzinfo=timezone.utc)},
        {"id_viaje": 9, "fecha_hora_salida": datetime(2026, 12, 16, 14, tzinfo=timezone.utc)},
    )])
    monkeypatch.setattr(tools.despacho, "buscar_viajes", search)
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_session] = lambda: object()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        yield client, model, search


async def test_grounded_constraints_even_when_model_omits_them(harness):
    client, model, search = harness
    response = await client.post(URL, json={"consulta": "Pamplona a Cúcuta mañana entre las 08:00 y las 15:00. Mi esposa, mis dos hijos y yo; al menos seis sillas y máximo $30.000 por pasaje.", "diagnostico": True})
    assert response.status_code == 200
    body = response.json()
    assert body["tipo"] == "viajes"
    assert [r["id_viaje"] for r in body["viajes"]] == [7]
    assert body["estado"]["plan"]["grupo"] == 4 and body["estado"]["plan"]["cupo"] == 6
    assert body["diagnostico"]["inferencias"] == 1
    assert body["diagnostico"]["herramientas"] == ["validar_ciudades", "buscar_viajes"]
    assert set(body["diagnostico"]["componentes_ms"]) == {"interpretacion", "resolucion", "verificacion", "ejecucion", "presentacion"}
    assert "PRIVADO" not in response.text and "esposa" not in response.text
    assert search.call_args.args[1:] == ("Pamplona", "Cúcuta", date(2026, 12, 15))
    model.assert_awaited_once()


@pytest.mark.parametrize("condition, pending, status", [
    ("el 31 de febrero de 2026", "fecha", "sin_resolver"),
    ("entre las 15:00 y las 08:00", "horario", "sin_resolver"),
    ("con llegada antes de las 11:00", "llegada", "no_aplicable"),
    ("$90.000 en total", "presupuesto", "no_aplicable"),
    ("mañana o pasado mañana", "fecha", "sin_resolver"),
])
async def test_explicit_unresolved_and_unsupported_filters_never_search(harness, condition, pending, status):
    client, model, search = harness
    response = await client.post(URL, json={"consulta": "Pamplona a Cúcuta " + condition, "diagnostico": True})
    assert response.status_code == 200
    assert response.json()["tipo"] == "aclaracion" and response.json()["viajes"] == []
    assert response.json()["diagnostico"]["restricciones"][pending] == status
    search.assert_not_awaited()
    model.assert_awaited_once()


@pytest.mark.parametrize("condition, ids", [("antes de las 09:00", []), ("después de las 09:00", [8])])
async def test_exclusive_time_bounds_exclude_the_exact_hour(harness, condition, ids):
    client, model, search = harness
    response = await client.post(URL, json={"consulta": f"Pamplona a Cúcuta mañana {condition}"})
    assert response.status_code == 200 and response.json()["tipo"] == "viajes"
    assert [r["id_viaje"] for r in response.json()["viajes"]] == ids
    search.assert_awaited_once()
    model.assert_awaited_once()


async def test_hallucinated_constraint_is_not_a_user_constraint(harness):
    client, model, search = harness
    model.return_value = proposal(restricciones=["mañana", "2026-12-14"])
    response = await client.post(URL, json={"consulta": "Viajes de Pamplona a Cúcuta mañana.", "diagnostico": True})
    assert response.status_code == 200 and response.json()["tipo"] == "viajes"
    assert "otra" not in response.json()["diagnostico"]["restricciones"]
    assert "2026-12-14" not in response.text
    model.assert_awaited_once()
    search.assert_awaited_once()
    assert search.call_args.args[3] == date(2026, 12, 15)


async def test_model_quotes_not_authority_and_contradictory_roles_do_not_search(harness):
    client, model, search = harness
    model.return_value = proposal(origen="Cúcuta", destino="Pamplona", restricciones=["el 17 de diciembre"])
    response = await client.post(URL, json={"consulta": "Pamplona a Cúcuta directo", "diagnostico": True})
    assert response.status_code == 200 and response.json()["tipo"] == "aclaracion"
    assert "el 17 de diciembre" not in response.text
    search.assert_not_awaited()


async def test_state_updates_removes_changes_intent_and_does_not_leak(harness):
    client, model, search = harness
    async def send(text, state=None):
        response = await client.post(URL, json={"consulta": text, "estado": state, "diagnostico": True})
        assert response.status_code == 200 and response.json()["tipo"] == "viajes", response.text
        return response.json()

    first = await send("Pamplona a Cúcuta mañana entre 08:00 y 15:00, máximo $30.000 por pasaje")
    # Captured in real Chrome: the model mistook actual date-edit text for two city roles.
    model.return_value = proposal(origen="Mejor", destino="16 de diciembre de 2026")
    edited = await send("Mejor el 16 de diciembre de 2026 entre 09:00 y 14:00", first["estado"])
    assert edited["diagnostico"]["transicion"] == "modificacion"
    assert edited["estado"]["plan"] | {"fecha": "2026-12-16", "desde": "09:00:00", "hasta": "14:00:00"} == edited["estado"]["plan"]
    model.return_value = proposal(origen=None, destino=None)
    removed = await send("Sin límite de precio", edited["estado"])
    assert removed["diagnostico"]["transicion"] == "eliminacion"
    assert removed["estado"]["plan"]["presupuesto"] is None
    model.return_value = proposal(intencion="consultar_disponibilidad", origen=None, destino=None)
    changed = await send("¿Y hay disponibilidad?", removed["estado"])
    assert changed["diagnostico"]["transicion"] == "cambio_intencion"
    model.return_value = proposal()
    independent = await send("Viajes de Pamplona a Cúcuta", changed["estado"])
    assert independent["diagnostico"]["transicion"] == "nueva"
    assert all(independent["estado"]["plan"][k] is None for k in ("desde", "hasta", "fecha", "presupuesto"))
    assert search.await_count == 5


async def test_explicit_unknown_city_cannot_retain_old_origin(harness):
    client, model, search = harness
    first = await client.post(URL, json={"consulta": "Viajes de Pamplona a Cúcuta mañana."})
    assert first.status_code == 200 and first.json()["tipo"] == "viajes"
    model.return_value = proposal(origen=None, destino=None)
    second = await client.post(URL, json={"consulta": "Mejor desde Narnia.", "estado": first.json()["estado"], "diagnostico": True})
    assert second.status_code == 200 and second.json()["tipo"] == "aclaracion"
    assert second.json()["estado"]["plan"]["origen"] is None
    assert second.json()["diagnostico"]["restricciones"]["origen"] == "sin_resolver"
    search.assert_awaited_once()


async def test_read_only_gate_and_diagnostics_default_off(harness, monkeypatch):
    client, model, search = harness
    denied = await client.post(URL, json={"consulta": "Quisiera comprar pasajes de Pamplona a Cúcuta"})
    assert denied.status_code == 200 and denied.json()["tipo"] == "no_autorizada"
    assert "diagnostico" not in denied.json()
    model.assert_not_awaited()
    monkeypatch.delenv("ASISTENTE_IA_HARNESS_LOCAL")
    assert (await client.post(URL, json={"consulta": "Pamplona a Cúcuta"})).status_code == 404
    monkeypatch.setenv("ASISTENTE_IA_HARNESS_LOCAL", "1")
    monkeypatch.setattr(module.settings, "environment", "production")
    assert (await client.post(URL, json={"consulta": "Pamplona a Cúcuta"})).status_code == 404
    search.assert_not_awaited()


async def test_saturated_inferer_does_not_claim_a_second_model_call(harness, monkeypatch):
    client, _, search = harness
    loop = asyncio.get_running_loop()
    admitted = asyncio.Event()
    release = Event()

    def slow(*args):
        loop.call_soon_threadsafe(admitted.set)
        assert release.wait(3)
        return proposal()

    monkeypatch.setitem(providers.PROVIDERS, "ollama", slow)
    monkeypatch.setattr(module, "generate", providers.generate)
    payload = {"consulta": "Pamplona a Cúcuta", "diagnostico": True}
    first = asyncio.create_task(client.post(URL, json=payload))
    try:
        await asyncio.wait_for(admitted.wait(), 2)
        busy = await client.post(URL, json=payload)
        assert busy.status_code == 503
        assert busy.json()["detail"]["diagnostico"]["inferencias"] == 0
        search.assert_not_awaited()
    finally:
        release.set()
        first_result = await first
    assert first_result.status_code == 200
    assert first_result.json()["diagnostico"]["inferencias"] == 1
    search.assert_awaited_once()


async def test_transport_failure_is_private_and_leaves_search_untouched(harness):
    client, model, search = harness
    model.side_effect = OSError("DO NOT LEAK")
    response = await client.post(URL, json={"consulta": "Pamplona a Cúcuta", "diagnostico": True})
    assert response.status_code == 503 and "DO NOT LEAK" not in response.text
    assert response.json()["detail"]["diagnostico"]["motivo"] == "inferencia_no_disponible"
    model.assert_awaited_once()
    search.assert_not_awaited()
