"""El contrato HTTP de la base no publica extensiones fuera del diagrama."""

from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.config import Settings
from compartido.database import get_session
from compartido.security import create_access_token, decode_access_token
from main import app


@pytest.fixture
async def http(monkeypatch):
    session = Mock(spec=AsyncSession)
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    assert session.mock_calls == []


RETIRED_ROUTES = [
    ("POST", "/api/v1/usuarios/auth/google"),
    ("GET", "/api/v1/usuarios/me/seguridad"),
    ("GET", "/api/v1/despacho/ciudades"),
]


@pytest.mark.parametrize(("method", "path"), RETIRED_ROUTES)
async def test_rutas_fuera_del_diagrama_no_existen(method, path, http):
    response = await http.request(method, path)
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


@pytest.mark.parametrize(
    ("method", "path", "body", "module"),
    [
        ("POST", "/api/usuarios/ingresar", {"correo": "ana@example.com", "password": "ejemplo"},
         "usuarios"),
    ],
)
async def test_ingreso_sin_credenciales_no_consulta_la_sesion(method, path, body, module, http):
    response = await http.request(method, path, json={})
    assert response.status_code == 422
    assert [(error["loc"], error["type"]) for error in response.json()["detail"]] == [
        (["body", field], "missing") for field in body
    ]


def test_openapi_solo_expone_contratos_del_diagrama():
    spec = app.openapi()
    assert not {path for _, path in RETIRED_ROUTES} & spec["paths"].keys()
    schemas = spec["components"]["schemas"]
    assert not {"GoogleAuthRequest", "MunicipioOut", "MunicipioQuery", "SeguridadOut"} & schemas.keys()
    assert set(schemas["CiudadOut"]["properties"]) == {"id_ciudad", "nombre"}


@pytest.mark.parametrize(
    ("schema", "removed"),
    [
        ("UsuarioCreate", {"telefono"}),
        ("UsuarioOut", {"telefono", "creado_en", "actualizado_en"}),
        ("CiudadCreate", {"departamento", "estado"}),
        ("BusCreate", {"modelo"}),
        ("BusOut", {"modelo"}),
        ("ConductorCreate", {"telefono"}),
        ("ConductorOut", {"telefono"}),
        ("SillaMapaOut", {"ubicacion"}),
        ("ViajeCreate", {"precio_pasaje"}),
        ("ViajeOut", {"precio_pasaje"}),
        ("ViajeDetalleOut", {"precio_pasaje"}),
    ],
)
def test_openapi_no_publica_campos_de_producto_fuera_del_diagrama(schema, removed):
    models = app.openapi()["components"]["schemas"]
    assert not removed & models[schema]["properties"].keys()
    assert "tarifa_base" in models["RutaOut"]["properties"]


@pytest.mark.parametrize("schema", ["ViajeOut", "ViajeDetalleOut"])
def test_openapi_publica_tarifa_de_viaje_como_cadena_requerida(schema):
    viaje = app.openapi()["components"]["schemas"][schema]
    assert viaje["properties"]["tarifa_base"]["type"] == "string"
    assert "tarifa_base" in viaje["required"]


def test_openapi_no_ofrece_filtro_por_estado_de_ciudad():
    paths = app.openapi()["paths"]
    assert paths["/api/ciudades"]["get"].get("parameters", []) == []
    assert [p["name"] for p in paths["/api/rutas"]["get"]["parameters"]] == ["solo_activas"]


def test_sesion_por_defecto_dura_30_minutos(monkeypatch):
    monkeypatch.delenv("JWT_EXPIRATION_MINUTES", raising=False)
    monkeypatch.setattr("compartido.security.settings", Settings(_env_file=None))
    claims = decode_access_token(create_access_token("1", session_id="sesion-de-prueba"))
    assert claims["sub"] == "1"
    assert claims["sid"] == "sesion-de-prueba"
    assert claims["exp"] - claims["iat"] == 30 * 60
