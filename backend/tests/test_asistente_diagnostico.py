import json
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import SQLAlchemyError

from asistente import router as module
from asistente.ollama import InvalidModelJSON
from test_asistente import assistant, intent  # existing isolated endpoint fixture


@pytest.mark.parametrize("query, response_type", [
    ("Comprame dos pasajes de Pamplona a Cúcuta.", "no_autorizada"),
    ("Quisiera comprar un pasaje de Pamplona a Cúcuta", "no_autorizada"),
    ("¿Cómo preparo un ajiaco?", "fuera_de_dominio"),
])
async def test_explicit_requests_rejected_without_model_or_search(assistant, monkeypatch, query, response_type):
    client, search = assistant
    search.return_value = []
    interpreter = AsyncMock(return_value=intent(intencion="buscar_viajes"))
    monkeypatch.setattr(module, "interpret", interpreter)
    response = await client.post("/asistente/consulta", json={"consulta": query})
    assert response.status_code == 200
    assert response.json()["tipo"] == response_type
    assert response.json()["viajes"] == []
    assert "diagnostico" not in response.json()
    interpreter.assert_not_awaited()
    search.assert_not_awaited()


async def test_information_about_cancellation_is_not_an_action(assistant, monkeypatch):
    client, search = assistant
    interpreter = AsyncMock(return_value=intent(intencion="consultar_politicas", politica="cancelacion",
        origen=None, destino=None, desde=None, pasajeros=None, tarifa_maxima_cop=None))
    monkeypatch.setattr(module, "interpret", interpreter)
    response = await client.post("/asistente/consulta", json={"consulta": "¿Cuál es la política de devolución si compro un pasaje y luego cancelo?"})
    assert response.status_code == 200
    assert response.json()["tipo"] == "politica"
    assert response.json()["viajes"] == []
    interpreter.assert_awaited_once()
    search.assert_not_awaited()


async def test_clarification_is_not_a_technical_failure(assistant, monkeypatch):
    client, search = assistant
    monkeypatch.setattr(module, "interpret", AsyncMock(return_value=intent(intencion="aclaracion", origen=None, faltantes=["origen"])))
    response = await client.post("/asistente/consulta", json={"consulta": "Horarios a Cúcuta"})
    assert response.status_code == 200
    assert response.json() == {"tipo": "aclaracion", "mensaje": "Para ayudarte, indicame la ciudad de salida.", "viajes": []}
    search.assert_not_awaited()


async def test_trace_requires_flag_request_loopback_and_local_environment(assistant, monkeypatch):
    client, search = assistant
    search.return_value = []
    monkeypatch.setattr(module, "interpret", AsyncMock(return_value=intent(fecha="2026-12-11", hasta="15:00")))
    payload = {"consulta": "PROMPT_SECRET", "historial": ["HISTORY_SECRET"], "diagnostico": True}
    response = await client.post("/asistente/consulta", json=payload)
    assert response.status_code == 200 and "diagnostico" not in response.json()
    monkeypatch.setenv("ASISTENTE_IA_DIAGNOSTICO_LOCAL", "1")
    response = await client.post("/asistente/consulta", json=payload)
    assert response.status_code == 200 and "diagnostico" not in response.json()  # test isn't local
    monkeypatch.setattr(module.settings, "environment", "local")
    response = await client.post("/asistente/consulta", json=payload | {"diagnostico": False})
    assert response.status_code == 200 and "diagnostico" not in response.json()
    async with AsyncClient(transport=ASGITransport(app=client._transport.app, client=("203.0.113.12", 1234)), base_url="http://test") as remote:
        response = await remote.post("/asistente/consulta", json=payload)
        assert response.status_code == 200 and "diagnostico" not in response.json()
    response = await client.post("/asistente/consulta", json=payload)
    trace = response.json()["diagnostico"]
    assert trace == {
        "turnos_historial": 1, "salida": "recibida", "clasificacion": "consultar_tarifas",
        "campos_presentes": ["intencion", "origen", "destino", "fecha", "desde", "hasta", "pasajeros", "tarifa_maxima_cop"],
        "validacion": "aceptada", "consulta_bd": {"origen_presente": True, "destino_presente": True, "fecha": "2026-12-11"},
        "filtros_memoria": {"desde": "09:00", "hasta": "15:00", "pasajeros_minimos": 2, "tarifa_maxima_cop": 30000},
        "candidatos": 0, "resultados": 0,
    }
    serialized = json.dumps(trace)
    for forbidden in ("PROMPT_SECRET", "HISTORY_SECRET", "Pamplona", "Cúcuta"):
        assert forbidden not in serialized


@pytest.mark.parametrize("raw, effect, expected_state, reason", [
    ({"intencion": "MODEL_SECRET", "origen": "PRIVATE_ORIGIN", "extra": "PRIVATE_VALUE"}, None, "recibida", "contrato"),
    (None, OSError("DO_NOT_LEAK_INTERNAL"), "no_disponible", "conexion_ollama"),
    (None, InvalidModelJSON("DO_NOT_LEAK_INTERNAL"), "json_invalido", "parseo"),
])
async def test_technical_trace_is_sanitized_and_does_not_dispatch(assistant, monkeypatch, raw, effect, expected_state, reason):
    client, search = assistant
    monkeypatch.setattr(module.settings, "environment", "local")
    monkeypatch.setenv("ASISTENTE_IA_DIAGNOSTICO_LOCAL", "1")
    monkeypatch.setattr(module, "interpret", AsyncMock(return_value=raw, side_effect=effect))
    response = await client.post("/asistente/consulta", json={"consulta": "PROMPT_SECRET", "diagnostico": True})
    assert response.status_code == 503
    detail = response.json()["detail"]
    trace = detail["diagnostico"]
    assert trace["salida"] == expected_state
    assert trace["motivo"] == reason
    assert "consulta_bd" not in trace
    for forbidden in ("MODEL_SECRET", "PRIVATE_ORIGIN", "PRIVATE_VALUE", "DO_NOT_LEAK_INTERNAL", "PROMPT_SECRET"):
        assert forbidden not in response.text
    search.assert_not_awaited()


async def test_recover_only_coherent_missing_route(assistant, monkeypatch):
    client, search = assistant
    monkeypatch.setattr(module.settings, "environment", "local")
    monkeypatch.setenv("ASISTENTE_IA_DIAGNOSTICO_LOCAL", "1")
    model = AsyncMock(return_value=intent(intencion="consultar_horarios", destino=None, faltantes=["destino"]))
    monkeypatch.setattr(module, "interpret", model)
    payload = {"consulta": "¿Qué viajes salen de Pamplona? Todavía no sé el destino.", "diagnostico": True}
    response = await client.post("/asistente/consulta", json=payload)
    assert response.status_code == 200
    result = response.json()
    assert result["tipo"] == "aclaracion"
    assert result["viajes"] == []
    assert result["diagnostico"]["clasificacion"] == "consultar_horarios"
    assert result["diagnostico"]["normalizacion"] == "aclaracion_de_ruta"
    assert result["diagnostico"]["validacion"] == "aceptada"
    assert "consulta_bd" not in result["diagnostico"]
    model.return_value = intent(intencion="consultar_horarios", destino="Cúcuta", faltantes=["destino"])
    assert (await client.post("/asistente/consulta", json=payload)).status_code == 503
    search.assert_not_awaited()


async def test_database_failure_does_not_leak_details(assistant, monkeypatch):
    client, search = assistant
    monkeypatch.setattr(module.settings, "environment", "local")
    monkeypatch.setenv("ASISTENTE_IA_DIAGNOSTICO_LOCAL", "1")
    monkeypatch.setattr(module, "interpret", AsyncMock(return_value=intent()))
    search.side_effect = SQLAlchemyError("PRIVATE_CONNECTION_STRING")
    response = await client.post("/asistente/consulta", json={"consulta": "Pasajes para dos", "diagnostico": True})
    assert response.status_code == 503
    assert "PRIVATE_CONNECTION_STRING" not in response.text
    trace = response.json()["detail"]["diagnostico"]
    assert trace["motivo"] == "base_datos"
    assert trace["consulta_bd"]["fecha"] is None
    assert "candidatos" not in trace
    search.assert_awaited_once()
