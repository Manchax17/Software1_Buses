"""Contratos HTTP aditivos; las rutas pendientes no escriben en la base."""

from hashlib import sha256
from pathlib import Path
from subprocess import run
from sys import executable
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import get_current_user
from compartido.database import get_session
from main import app
from usuarios.models import Usuario


@pytest.fixture
async def http(monkeypatch):
    session = Mock(spec=AsyncSession)
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    assert session.mock_calls == []


@pytest.mark.parametrize(
    ("method", "path", "body", "module"),
    [
        ("POST", "/api/v1/usuarios/auth/google", {"id_token": "opaque-token"}, "usuarios"),
        ("GET", "/api/v1/usuarios/me/seguridad", None, "usuarios"),
        ("GET", "/api/v1/despacho/ciudades", None, "despacho"),
        ("GET", "/api/v1/despacho/ciudades?q=San&departamento=Cauca&lat=90&lon=-180", None,
         "despacho"),
        ("GET", "/api/ciudades?solo_activas=false", None, "despacho"),
        ("POST", "/api/usuarios/ingresar", {"correo": "ana@example.com", "password": "ejemplo"},
         "usuarios"),
    ],
)
async def test_contratos_pendientes(method, path, body, module, http, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: Usuario(id_usuario=1))
    response = await http.request(method, path, json=body)
    assert response.status_code == 501
    assert response.json() == {"code": "pendiente", "detail": f"Funcionalidad pendiente: {module}."}


@pytest.mark.parametrize(
    "body",
    [{}, {"id_token": ""}, {"id_token": "  "}, {"id_token": ["no-reflejar"]},
     {"id_token": "no-reflejar" * 1000}],
)
async def test_google_rechaza_datos_invalidos_sin_reflejarlos(http, body):
    response = await http.post("/api/v1/usuarios/auth/google", json=body)
    assert response.status_code == 422
    assert response.json() == {"code": "token_google_invalido", "detail": "id_token inválido"}
    assert "no-reflejar" not in response.text


@pytest.mark.parametrize("size", [8192, 8193])
async def test_google_no_refleja_token_en_limite(http, size):
    marker = "no-reflejar-token"
    token = marker + "x" * (size - len(marker))
    response = await http.post("/api/v1/usuarios/auth/google", json={"id_token": token})
    if size == 8192:
        assert response.status_code == 501
        assert response.json() == {"code": "pendiente", "detail": "Funcionalidad pendiente: usuarios."}
    else:
        assert response.status_code == 422
        assert response.json() == {"code": "token_google_invalido", "detail": "id_token inválido"}
    assert marker not in response.text


async def test_google_no_refleja_token_en_json_malformado(http):
    response = await http.post(
        "/api/v1/usuarios/auth/google",
        content=b'{"id_token":"no-reflejar-token",',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json() == {"code": "token_google_invalido", "detail": "id_token inválido"}
    assert "no-reflejar-token" not in response.text


@pytest.mark.parametrize("query", ["lat=4", "lon=-74", "lat=91&lon=0", "lat=0&lon=-181"])
async def test_ciudades_rechaza_coordenadas_invalidas(http, query):
    response = await http.get(f"/api/v1/despacho/ciudades?{query}")
    assert response.status_code == 422
    assert len(response.json()["detail"]) == 1


async def test_seguridad_requiere_autenticacion(http):
    response = await http.get("/api/v1/usuarios/me/seguridad")
    assert response.status_code == 401
    assert response.json() == {"code": "no_autenticado", "detail": "Se requiere iniciar sesión"}


def test_openapi_contratos_aditivos():
    spec = app.openapi()
    paths = spec["paths"]
    schemas = spec["components"]["schemas"]
    google = paths["/api/v1/usuarios/auth/google"]["post"]
    login = paths["/api/usuarios/ingresar"]["post"]
    assert google["responses"]["200"] == login["responses"]["200"]
    assert schemas["GoogleAuthRequest"]["required"] == ["id_token"]
    city = paths["/api/v1/despacho/ciudades"]["get"]
    assert {parameter["name"] for parameter in city["parameters"]} == {"q", "departamento", "lat", "lon"}
    assert city["responses"]["200"]["content"]["application/json"]["schema"]["items"] == {
        "$ref": "#/components/schemas/MunicipioOut",
    }
    assert set(schemas["MunicipioOut"]["properties"]) == {
        "id_ciudad", "nombre", "departamento", "codigo_dane", "latitud", "longitud",
    }
    assert set(schemas["CiudadOut"]["properties"]) == {"id_ciudad", "nombre", "departamento", "estado"}
    security = paths["/api/v1/usuarios/me/seguridad"]["get"]
    assert security["security"] == [{"HTTPBearer": []}]
    assert set(schemas["SeguridadOut"]["properties"]) == {
        "algoritmo_cifrado", "algoritmo_hash", "algoritmo_firma_jwt", "huella_parcial",
    }
    assert all("501" in route["responses"] for route in (google, city, security))


@pytest.mark.parametrize(
    ("rows", "source", "expected_count", "bad_checksum", "error"),
    [
        ("00001,Prueba,D,0,0\n00002,Otra,D,,\n", "www.dane.gov.co", 2, False, None),
        ("00001,Prueba,D,0,0\n", "no-oficial.example", 1, False, "fuente DANE HTTPS requerida"),
        ("00001,Prueba,D,0,0\n", "www.dane.gov.co", 1, True, "SHA-256 no coincide"),
        ("00001,Prueba,D,0,\n", "www.dane.gov.co", 1, False, "fila 2: coordenadas inválidas"),
        ("0001,Prueba,D,,\n", "www.dane.gov.co", 1, False, "fila 2: código DANE inválido"),
        ("00001,Prueba,D,,\n00001,Otra,D,,\n", "www.dane.gov.co", 2, False, "fila 3: municipio duplicado"),
        ("00001,Prueba,D,,\n", "www.dane.gov.co", 2, False, "se esperaban 2 filas; hay 1"),
    ],
)
def test_importador_valida_sin_escribir(rows, source, expected_count, bad_checksum, error):
    script = Path(__file__).resolve().parents[1] / "scripts/cargar_colombia.py"
    content = ("codigo_dane,nombre,departamento,latitud,longitud\n" + rows).encode()
    with TemporaryDirectory() as directory:
        csv = Path(directory) / "municipios.csv"
        csv.write_bytes(content)
        checksum = "0" * 64 if bad_checksum else sha256(content).hexdigest()
        process = run(
            [executable, "-B", str(script), str(csv), "--fuente", f"https://{source}/divipola",
             "--sha256", checksum, "--filas-esperadas", str(expected_count)],
            cwd=directory, capture_output=True, text=True, check=False,
        )
        assert csv.read_bytes() == content
        assert list(Path(directory).iterdir()) == [csv]
        if error is None:
            assert (process.returncode, process.stdout, process.stderr) == (
                0, "2 municipios validados; no se modificó la base de datos.\n", "",
            )
        else:
            assert (process.returncode, process.stdout, process.stderr) == (2, "", f"Error: {error}\n")
