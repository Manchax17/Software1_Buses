from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

from asistente import router as module
from compartido.database import get_session
from main import app as main_app


@pytest.fixture
async def assistant(monkeypatch):
    monkeypatch.setenv("ASISTENTE_IA_LOCAL", "1")
    monkeypatch.setattr(module.settings, "environment", "test")
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_session] = lambda: object()
    search = AsyncMock()
    monkeypatch.setattr(module.despacho, "buscar_viajes", search)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, search


def intent(**data):
    return dict(intencion="consultar_tarifas", origen="Pamplona", destino="Cúcuta", fecha=None,
                desde="09:00", hasta=None, pasajeros=2, tarifa_maxima_cop=30000,
                politica=None, faltantes=[]) | data


async def test_dispatches_only_to_the_trip_service_and_redacts_internal_fields(assistant, monkeypatch):
    client, search = assistant
    monkeypatch.setattr(module, "interpret", AsyncMock(return_value=intent()))
    trip = dict(id_viaje=1, origen="Pamplona", destino="Cúcuta", tarifa_base=Decimal("30000.00"),
                fecha_hora_salida=datetime(2027, 1, 12, 14, tzinfo=timezone.utc), sillas_disponibles=2,
                placa_bus="INTERNA", nombre_conductor="NO INCLUIR")
    search.return_value = [SimpleNamespace(**row) for row in (
        trip, trip | {"id_viaje": 2, "tarifa_base": Decimal("30000.01")}, trip | {"id_viaje": 3, "sillas_disponibles": 1},
        trip | {"id_viaje": 4, "fecha_hora_salida": datetime(2027, 1, 12, 13, tzinfo=timezone.utc)},
        trip | {"id_viaje": 5, "destino": "Villa del Rosario"},
    )]
    response = await client.post("/asistente/consulta", json={"consulta": "Pasajes para dos"})
    assert response.status_code == 200
    search.assert_awaited_once()
    assert search.call_args.args[1:] == ("Pamplona", "Cúcuta", None)
    assert response.json()["viajes"] == [{"id_viaje": 1, "origen": "Pamplona", "destino": "Cúcuta",
        "tarifa_base": "30000.00", "fecha_hora_salida": "2027-01-12T14:00:00Z", "sillas_disponibles": 2}]


@pytest.mark.parametrize("output, status", [
    ({"intencion": "comprar"}, 503),
    (intent(intencion="aclaracion", origen=None, faltantes=["origen"]), 200),
    (intent(intencion="fuera_de_dominio", origen=None, destino=None, desde=None, pasajeros=None, tarifa_maxima_cop=None), 200),
])
async def test_invalid_and_nonsearch_never_dispatch(assistant, monkeypatch, output, status):
    client, search = assistant
    monkeypatch.setattr(module, "interpret", AsyncMock(return_value=output))
    response = await client.post("/asistente/consulta", json={"consulta": "Consulta de prueba"})
    assert response.status_code == status
    search.assert_not_awaited()


async def test_prototype_is_disabled_by_default_and_outside_local(assistant, monkeypatch):
    async with AsyncClient(transport=ASGITransport(app=main_app), base_url="http://test") as default:
        response = await default.post("/api/asistente/consulta", json={"consulta": "Consulta de prueba"})
    assert response.status_code == 404
    client, search = assistant
    monkeypatch.setattr(module.settings, "environment", "production")
    response = await client.post("/asistente/consulta", json={"consulta": "Consulta de prueba"})
    assert response.status_code == 404
    search.assert_not_awaited()


async def test_ollama_failure_does_not_dispatch_or_expose_details(assistant, monkeypatch):
    client, search = assistant
    monkeypatch.setattr(module, "interpret", AsyncMock(side_effect=OSError("DETALLE_INTERNO")))
    response = await client.post("/asistente/consulta", json={"consulta": "Consulta de prueba"})
    assert response.status_code == 503
    assert "DETALLE_INTERNO" not in response.text
    search.assert_not_awaited()
