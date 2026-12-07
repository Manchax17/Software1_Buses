
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from compartido.exceptions import AuthenticationError
from usuarios import service
from usuarios.schemas import UsuarioCreate


def crear_usuario():
    return SimpleNamespace(
        id_usuario=1,
        nombre="Ana",
        correo="ana@example.com",
        password_hash="hash_simulado",
        intentos_fallidos=0,
        bloqueado_hasta=None,
        estado="ACTIVO",
    )


@pytest.mark.asyncio
async def test_registro_exitoso(monkeypatch):
    session = AsyncMock()
    usuario_creado = []

    async def guardar_usuario(session, user):
        usuario_creado.append(user)
        user.id_usuario = 1
        return user

    monkeypatch.setattr(
        service.repository,
        "get_user_by_email",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        service.repository,
        "add_user",
        guardar_usuario,
    )
    monkeypatch.setattr(
        service.security,
        "hash_password",
        lambda password: "hash_simulado",
    )

    datos = UsuarioCreate(
        nombre=" Ana ",
        correo="ANA@example.com",
        password="Clave123*",
    )

    resultado = await service.register_user(session, datos)

    assert resultado.id_usuario == 1
    assert resultado.nombre == "Ana"
    assert resultado.correo == "ana@example.com"
    assert resultado.password_hash == "hash_simulado"
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_login_exitoso(monkeypatch):
    session = AsyncMock()
    user = crear_usuario()
    user.intentos_fallidos = 2

    monkeypatch.setattr(
        service.repository,
        "get_user_by_email",
        AsyncMock(return_value=user),
    )
    monkeypatch.setattr(
        service.security,
        "verify_password",
        lambda password, hashed: True,
    )
    monkeypatch.setattr(
        service.repository,
        "purge_expired_sessions",
        AsyncMock(),
    )
    monkeypatch.setattr(
        service.repository,
        "add_session",
        AsyncMock(),
    )

    token, usuario = await service.authenticate(
        session, "ANA@example.com", "Clave123*"
    )

    claims = service.jwt.decode(
        token,
        service.settings.jwt_secret,
        algorithms=[service.settings.jwt_algorithm],
    )

    assert usuario is user
    assert claims["sub"] == "1"
    assert "sid" in claims
    assert user.intentos_fallidos == 0
    assert user.bloqueado_hasta is None
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_login_con_password_incorrecta(monkeypatch):
    session = AsyncMock()
    user = crear_usuario()

    monkeypatch.setattr(
        service.repository,
        "get_user_by_email",
        AsyncMock(return_value=user),
    )
    monkeypatch.setattr(
        service.security,
        "verify_password",
        lambda password, hashed: False,
    )

    with pytest.raises(AuthenticationError):
        await service.authenticate(session, "ana@example.com", "Incorrecta123")

    assert user.intentos_fallidos == 1
    assert user.bloqueado_hasta is None
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_bloqueo_despues_de_cinco_intentos(monkeypatch):
    session = AsyncMock()
    user = crear_usuario()

    monkeypatch.setattr(service.settings, "login_max_attempts", 5)
    monkeypatch.setattr(service.settings, "login_lock_minutes", 15)

    monkeypatch.setattr(
        service.repository,
        "get_user_by_email",
        AsyncMock(return_value=user),
    )
    monkeypatch.setattr(
        service.security,
        "verify_password",
        lambda password, hashed: False,
    )

    for intento in range(5):
        with pytest.raises(AuthenticationError):
            await service.authenticate(
                session, "ana@example.com", "Incorrecta123"
            )

    assert user.intentos_fallidos == 0
    assert user.bloqueado_hasta is not None
    assert session.commit.await_count == 5

    from usuarios.service import AccountLockedError

    with pytest.raises(AccountLockedError):
        await service.authenticate(
            session, "ana@example.com", "Incorrecta123"
        )
