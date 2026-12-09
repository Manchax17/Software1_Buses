from types import SimpleNamespace
from unittest.mock import AsyncMock
from datetime import datetime

from types import SimpleNamespace

from compartido.auth import get_current_user
from compartido.enums import RolUsuario,EstadoGeneral


from httpx import ASGITransport, AsyncClient
from main import app

import pytest
from fastapi import HTTPException

from despacho import service


def crear_datos_manifiesto(capacidad=40, pasajeros=None):
    if pasajeros is None:
        pasajeros = [
            SimpleNamespace(
                silla="01",
                nombre="Ana Pérez",
                documento="1234567890",
                codigo_tiquete="T001",
                estado="VENDIDO",
            )
            for _ in range(28)
        ]

    return SimpleNamespace(
        id_viaje=1,
        origen="Bucaramanga",
        destino="Bogotá",
        fecha_hora_salida=datetime(2026, 12, 8, 8, 0),
        fecha_hora_llegada=datetime(2026, 12, 8, 16, 0),
        estado="PROGRAMADO",
        id_bus=1,
        placa_bus="ABC123",
        capacidad=capacidad,
        id_conductor=1,
        nombre_conductor="Carlos Gómez",
        pasajeros=pasajeros,
    )


@pytest.mark.asyncio
async def test_manifiesto_calcula_ocupacion_y_enmascara_documento(monkeypatch):
    datos = crear_datos_manifiesto()

    monkeypatch.setattr(
        service.repository,
        "get_manifiesto_viaje",
        AsyncMock(return_value=datos),
    )

    resultado = await service.obtener_manifiesto(None, 1)

    assert resultado.vendidos == 28
    assert resultado.capacidad == 40
    assert resultado.ocupacion == 70.0
    assert resultado.pasajeros[0].documento == "****7890"
    assert resultado.pasajeros[0].nombre == "Ana Pérez"


@pytest.mark.asyncio
async def test_manifiesto_maneja_capacidad_cero(monkeypatch):
    datos = crear_datos_manifiesto(capacidad=0, pasajeros=[])

    monkeypatch.setattr(
        service.repository,
        "get_manifiesto_viaje",
        AsyncMock(return_value=datos),
    )

    resultado = await service.obtener_manifiesto(None, 1)

    assert resultado.vendidos == 0
    assert resultado.ocupacion is None
    assert resultado.inconsistencia is not None


@pytest.mark.asyncio
async def test_manifiesto_devuelve_404_si_viaje_no_existe(monkeypatch):
    monkeypatch.setattr(
        service.repository,
        "get_manifiesto_viaje",
        AsyncMock(return_value=None),
    )

    with pytest.raises(HTTPException) as error:
        await service.obtener_manifiesto(None, 999)

    assert error.value.status_code == 404

@pytest.mark.asyncio
async def test_manifiesto_sin_token_devuelve_401():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get(
            "/api/admin/viajes/1/pasajeros"
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_manifiesto_cliente_devuelve_403(monkeypatch):
    cliente = SimpleNamespace(
        rol=RolUsuario.CLIENTE,
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: cliente,
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get(
            "/api/admin/viajes/1/pasajeros"
        )

    assert response.status_code == 403

@pytest.mark.asyncio
async def test_manifiesto_administrador_devuelve_200(monkeypatch):
    administrador = SimpleNamespace(
        rol=RolUsuario.ADMINISTRADOR,
        estado=EstadoGeneral.ACTIVO,
    )

    datos = crear_datos_manifiesto()

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: administrador,
    )

    monkeypatch.setattr(
        service.repository,
        "get_manifiesto_viaje",
        AsyncMock(return_value=datos),
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get(
            "/api/admin/viajes/1/pasajeros"
        )

    assert response.status_code == 200, response.text
    assert response.json()["vendidos"] == 28
    assert response.json()["ocupacion"] == 70.0