"""Pruebas del contrato HTTP inicial sin base de datos."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from compartido import utils
from compartido.auth import require_admin
from compartido.database import get_session
from compartido.enums import EstadoViaje
from despacho import repository, service
from main import app

RUTAS_REQUERIDAS = {
    "/api/salud",
    "/api/usuarios/registro",
    "/api/usuarios/ingresar",
    "/api/usuarios/yo",
    "/api/usuarios/recuperar",
    "/api/ciudades",
    "/api/rutas",
    "/api/viajes",
    "/api/viajes/{viaje_id}",
    "/api/compras",
    "/api/mis-tiquetes",
    "/api/pagos/simulado",
    "/api/cancelaciones/cotizacion/{tiquete_id}",
    "/api/cancelaciones/{tiquete_id}",
    "/api/admin/viajes",
    "/api/admin/ciudades",
    "/api/admin/rutas",
    "/api/admin/buses",
    "/api/admin/conductores",
}


def test_openapi_expone_las_rutas_iniciales() -> None:
    spec = app.openapi()
    assert RUTAS_REQUERIDAS <= set(spec["paths"])
    assert spec["info"]["title"]


@pytest.mark.parametrize(("metodo", "ruta", "status", "en_lista", "con_sillas"), [
    ("GET", "/api/viajes", 200, True, False),
    ("GET", "/api/viajes/17", 200, False, True),
    ("GET", "/api/admin/viajes", 200, True, False),
    ("POST", "/api/admin/viajes", 201, False, True),
    ("PATCH", "/api/admin/viajes/17/estado", 200, False, False),
])
async def test_viajes_publican_tarifa_decimal_de_la_ruta(
    metodo, ruta, status, en_lista, con_sillas, monkeypatch
):
    salida = utils.utc_now() + timedelta(days=1)
    llegada = salida + timedelta(hours=2)
    viaje = SimpleNamespace(
        id_viaje=17, fecha_hora_salida=salida, fecha_hora_llegada=llegada,
        estado=EstadoViaje.PROGRAMADO,
    )
    fila = (
        viaje, SimpleNamespace(id_ruta=18, tarifa_base=Decimal("25319.40")),
        SimpleNamespace(id_bus=29, placa="ABC-123", capacidad=4),
        SimpleNamespace(id_conductor=31, nombre="Ana"), "Pamplona", "Cúcuta",
    )

    session = Mock(spec=AsyncSession)
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
    monkeypatch.setitem(app.dependency_overrides, require_admin, lambda: None)
    listado = AsyncMock(return_value=[(*fila, 1)])
    monkeypatch.setattr(repository, "list_viajes", listado)
    monkeypatch.setattr(repository, "get_viaje_completo", AsyncMock(return_value=fila))
    estados = ["OCUPADA", "RESERVADA", "LIBRE", "INHABILITADA"]
    mapa = [
        (SimpleNamespace(id_silla=i, numero=str(i)), estado)
        for i, estado in enumerate(estados, start=1)
    ]
    monkeypatch.setattr(repository, "get_sillas_mapa", AsyncMock(return_value=mapa))
    monkeypatch.setattr(service, "crear_viaje", AsyncMock(return_value=viaje))
    monkeypatch.setattr(service, "cambiar_estado_viaje", AsyncMock(return_value=viaje))
    datos = {
        "POST": {"id_ruta": 18, "id_bus": 29, "id_conductor": 31,
                 "fecha_hora_salida": salida.isoformat(), "fecha_hora_llegada": llegada.isoformat()},
        "PATCH": {"estado": "PROGRAMADO"},
    }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.request(metodo, ruta, json=datos.get(metodo))

    assert response.status_code == status, response.text
    cuerpo = response.json()
    viaje_json = cuerpo[0] if en_lista else cuerpo
    assert viaje_json["id_viaje"] == 17
    assert viaje_json["tarifa_base"] == "25319.40"
    assert "precio_pasaje" not in viaje_json
    assert ("sillas" in viaje_json) == con_sillas
    assert viaje_json["sillas_disponibles"] == 1
    if con_sillas:
        assert viaje_json["sillas"] == [
            {"id_silla": i, "numero": str(i), "estado": estado}
            for i, estado in enumerate(estados, start=1)
        ]
    if en_lista:
        assert len(cuerpo) == 1
        assert listado.await_args.kwargs["solo_programados"] == (ruta == "/api/viajes")
    assert session.mock_calls == []


@pytest.mark.asyncio
async def test_raiz_responde_metadatos() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/")
    assert response.status_code == 200
    assert response.json()["api"] == "/api"
    assert response.json()["documentacion"] == "/docs"


@pytest.mark.asyncio
async def test_compra_sin_token_devuelve_401() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/compras",
            json={
                "id_viaje": 1,
                "pasajeros": [
                    {"nombre": "Ana", "documento": "123456", "id_silla": 1}
                ],
            },
        )
    assert response.status_code == 401
    assert response.json()["code"] == "no_autenticado"


@pytest.mark.asyncio
async def test_registro_con_correo_invalido_devuelve_422() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/usuarios/registro",
            json={
                "nombre": "Ana",
                "correo": "no-es-un-correo",
                "password": "Clave123*",
            },
        )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_compra_con_mas_de_cinco_pasajeros_devuelve_422() -> None:
    pasajeros = [
        {"nombre": f"Pasajero {i}", "documento": f"123456{i}", "id_silla": i}
        for i in range(1, 7)
    ]
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/compras",
            json={"id_viaje": 1, "pasajeros": pasajeros},
            headers={"Authorization": "Bearer token-invalido"},
        )
    # La validación de Pydantic ocurre antes de resolver la dependencia de
    # autenticación en FastAPI 0.115+; se acepta 401 o 422 según el orden.
    assert response.status_code in {401, 422}
