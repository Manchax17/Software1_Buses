"""Contratos de las funciones pendientes, sin acceder a PostgreSQL."""

from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones import repository as cancelaciones_repo
from cancelaciones.service import calcular_reembolso
from compartido import scheduler
from compartido.auth import get_current_user
from compartido.database import get_session
from compartido.exceptions import PendingFeatureError
from despacho import repository as despacho_repo
from main import app
from pagos import repository as pagos_repo
from usuarios import repository as usuarios_repo
from usuarios.models import Usuario
from ventas import repository as ventas_repo
from ventas.service import expire_reservations


@pytest.fixture
def session():
    session = Mock(spec=AsyncSession)
    result = session.execute.return_value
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
        ("despacho", "GET", "/api/ciudades", None),
        ("ventas", "GET", "/api/compras/1", None),
        ("pagos", "GET", "/api/pagos/1", None),
        ("cancelaciones", "GET", "/api/cancelaciones/cotizacion/1", None),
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
        (despacho_repo.list_ciudades, ()),
        (ventas_repo.get_compra, (1,)),
        (pagos_repo.get_pago_por_compra, (1,)),
        (cancelaciones_repo.get_cancelacion, (1,)),
        (expire_reservations, ()),
    ],
    ids=["usuarios", "despacho", "ventas", "pagos", "cancelaciones", "expiracion"],
)
async def test_operaciones_pendientes_no_acceden_a_la_sesion(operacion, parametros, session):
    with pytest.raises(PendingFeatureError):
        await operacion(session, *parametros)
    assert session.mock_calls == []


def test_calculo_de_reembolso_tambien_esta_pendiente():
    ahora = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(PendingFeatureError):
        calcular_reembolso(Decimal("100"), ahora, ahora)


@pytest.mark.parametrize("habilitado", [False, True], ids=["deshabilitado", "habilitado"])
async def test_arranque_no_programa_expiracion_pendiente(habilitado, monkeypatch):
    monkeypatch.setattr(scheduler.settings, "scheduler_enabled", habilitado)
    constructor = Mock()
    monkeypatch.setattr(scheduler, "AsyncIOScheduler", constructor)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/")
        assert response.status_code == 200
        assert response.json()["documentacion"] == "/docs"
        constructor.assert_not_called()
    assert scheduler.scheduler is None
