"""Contratos de funciones pendientes y del catálogo, sin acceder a PostgreSQL."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from compartido import scheduler
from compartido.auth import get_current_user
from compartido.database import get_session
from compartido.exceptions import PendingFeatureError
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
async def test_rutas_de_negocio_devuelven_501(modulo, metodo, ruta, datos, session, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: Usuario(id_usuario=1))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.request(metodo, ruta, json=datos)
    assert response.status_code == 501, response.text
    assert response.json() == {"code": "pendiente", "detail": f"Funcionalidad pendiente: {modulo}."}
    assert session.mock_calls == []


@pytest.mark.parametrize(
    ("operacion", "parametros"),
    [
        (usuarios_repo.get_user_by_email, ("ana@example.com",)),
    ],
    ids=["usuarios"],
)
async def test_operaciones_pendientes_no_acceden_a_la_sesion(operacion, parametros, session):
    with pytest.raises(PendingFeatureError):
        await operacion(session, *parametros)
    assert session.mock_calls == []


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
