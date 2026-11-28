"""Reglas de aplicación del subsistema de usuarios."""

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.enums import EstadoGeneral, RolUsuario
from compartido.exceptions import AuthenticationError, ConflictError, NotFoundError
from compartido.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from compartido.utils import utc_now
from usuarios import repository
from usuarios.models import TokenRecuperacion, Usuario
from usuarios.schemas import RecuperarRequest, RestablecerRequest, UsuarioCreate

RECOVERY_TOKEN_MINUTES = 30


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def register_user(session: AsyncSession, data: UsuarioCreate) -> Usuario:
    existing = await repository.get_user_by_email(session, data.correo)
    if existing is not None:
        raise ConflictError("Ya existe un usuario registrado con ese correo")

    user = Usuario(
        nombre=data.nombre.strip(),
        correo=data.correo.lower(),
        password_hash=hash_password(data.password),
        telefono=data.telefono,
        rol=RolUsuario.CLIENTE,
        estado=EstadoGeneral.ACTIVO,
    )
    try:
        await repository.add_user(session, user)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe un usuario registrado con ese correo") from exc
    await session.refresh(user)
    return user


async def authenticate(
    session: AsyncSession, correo: str, password: str
) -> tuple[str, Usuario]:
    user = await repository.get_user_by_email(session, correo)
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("Correo o contraseña incorrectos")
    if user.estado != EstadoGeneral.ACTIVO:
        raise AuthenticationError("La cuenta está inactiva")
    token = create_access_token(str(user.id_usuario))
    return token, user


async def request_password_recovery(
    session: AsyncSession, data: RecuperarRequest
) -> str | None:
    """Crea un token de un solo uso.

    Devuelve el token en claro únicamente para que el entorno local pueda
    mostrarlo en los registros de desarrollo. El envío por SMTP queda pendiente
    y el router nunca expone el token en la respuesta HTTP.
    """

    user = await repository.get_user_by_email(session, data.correo)
    if user is None:
        # Respuesta genérica: no se revela si el correo existe.
        return None

    now = utc_now()
    await repository.invalidate_user_tokens(session, user.id_usuario, now)
    token = secrets.token_urlsafe(32)
    await repository.add_recovery_token(
        session,
        TokenRecuperacion(
            id_usuario=user.id_usuario,
            token_hash=_hash_token(token),
            fecha_expiracion=now + timedelta(minutes=RECOVERY_TOKEN_MINUTES),
            usado=False,
        ),
    )
    await session.commit()
    return token


async def reset_password(session: AsyncSession, data: RestablecerRequest) -> None:
    now = utc_now()
    stored = await repository.get_recovery_token(session, _hash_token(data.token), now)
    if stored is None:
        raise NotFoundError("El token de recuperación es inválido o venció")

    user = await repository.get_user_by_id(session, stored.id_usuario)
    if user is None:
        raise NotFoundError("El usuario del token ya no existe")

    user.password_hash = hash_password(data.password)
    user.actualizado_en = now
    stored.usado = True
    await repository.invalidate_user_tokens(session, user.id_usuario, now)
    await session.commit()
