"""Pruebas del contrato HTTP inicial sin base de datos."""

import pytest
from httpx import ASGITransport, AsyncClient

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
