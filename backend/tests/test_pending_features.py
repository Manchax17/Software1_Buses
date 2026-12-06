"""Contratos de funciones pendientes y del catálogo, sin acceder a PostgreSQL."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from compartido import scheduler
from compartido.auth import get_current_user
from compartido.database import get_session
from despacho import repository as despacho_repo
from main import app
from usuarios import repository as usuarios_repo
from usuarios.models import Usuario




@pytest.fixture
def session():
    session = Mock(spec=AsyncSession)
    result = Mock()
    session.execute.return_value = result
    result.scalar_one_or_none.return_value = None
    result.scalars.return_value.all.return_value = []
    result.first.return_value = None
    result.rowcount = 0
    session.get.return_value = None
    return session


@pytest.mark.parametrize(
    ("modulo", "metodo", "ruta", "datos"),
    [
        (
            "usuarios", "POST", "/api/usuarios/ingresar",
            {"correo": "ana@example.com", "password": "Ejemplo123"},
        ),
    ],
)
async def test_ingreso_rechaza_una_cuenta_desconocida(modulo, metodo, ruta, datos, session, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: Usuario(id_usuario=1))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.request(metodo, ruta, json=datos)
    assert response.status_code == 401
    assert response.json() == {"code": "no_autenticado", "detail": "Credenciales inválidas."}
    session.execute.assert_awaited_once()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize(
    ("operacion", "parametros"),
    [
        (usuarios_repo.get_user_by_email, ("ana@example.com",)),
    ],
    ids=["usuarios"],
)
async def test_buscar_usuario_sin_coincidencia_devuelve_none(operacion, parametros, session):
    assert await operacion(session, *parametros) is None
    session.execute.assert_awaited_once()
    session.commit.assert_not_awaited()


async def test_registro_finaliza_la_transaccion_antes_de_responder(session, monkeypatch):
    datos = SimpleNamespace(nombre="Cliente de prueba", correo="nueva-cuenta@example.com")
    cuenta = Usuario(id_usuario=8, nombre=datos.nombre, correo=datos.correo, rol="CLIENTE", estado="ACTIVO")

    async def crear_cuenta(db, payload):
        assert db is session
        assert payload is datos
        return cuenta

    monkeypatch.setattr("usuarios.service.register_user", crear_cuenta)
    from usuarios.router import registro

    response = await registro(datos, session)

    assert response.model_dump() == {
        "id_usuario": 8, "nombre": datos.nombre, "correo": datos.correo,
        "rol": "CLIENTE", "estado": "ACTIVO",
    }
    session.commit.assert_awaited_once_with()


@pytest.fixture
def ciudad_catalogo(session):
    ciudad = SimpleNamespace(id_ciudad=7, nombre="Pamplona")
    session.execute.return_value.scalars.return_value.all.return_value = [ciudad]
    return ciudad


async def test_catalogo_de_ciudades_devuelve_200_y_serializa_resultados(session, ciudad_catalogo, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/ciudades")

    assert response.status_code == 200, response.text
    assert response.json() == [{"id_ciudad": 7, "nombre": "Pamplona"}]
    session.execute.assert_awaited_once()
    session.commit.assert_not_awaited()


async def test_repositorio_de_ciudades_devuelve_los_resultados(session, ciudad_catalogo):
    assert await despacho_repo.list_ciudades(session) == [ciudad_catalogo]
    session.execute.assert_awaited_once()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("habilitado", [False, True], ids=["deshabilitado", "habilitado"])
async def test_arranque_programa_expiracion_solo_si_habilitado(habilitado, monkeypatch):
    monkeypatch.setattr(scheduler.settings, "scheduler_enabled", habilitado)
    constructor = Mock()
    monkeypatch.setattr(scheduler, "AsyncIOScheduler", constructor)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/")
        assert response.status_code == 200
        assert response.json()["documentacion"] == "/docs"
        if habilitado:
            constructor.return_value.add_job.assert_called_once()
        else:
            constructor.assert_not_called()
    assert scheduler.scheduler is None
