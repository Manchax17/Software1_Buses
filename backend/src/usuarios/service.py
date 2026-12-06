"""Reglas de negocio de usuarios.

Responsable: Juan Sebastián.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido import security
from compartido.enums import RolUsuario
from compartido.exceptions import (
    AuthenticationError,
    ConflictError,
    DomainError,
)
from compartido.exceptions import PermissionError as ForbiddenError
from usuarios import google_identity, repository
from usuarios.models import TokenRecuperacion, Usuario
from usuarios.schemas import RecuperarRequest, RestablecerRequest, UsuarioCreate

RECOVERY_TOKEN_MINUTES = 30
MAX_FAILED_ATTEMPTS = 5          # Autenticacion.intentosMaximos
LOCK_MINUTES = 15


class AccountLockedError(DomainError):
    """Cuenta bloqueada por 5 intentos fallidos (el handler global la traduce a 423)."""

    status_code = 423
    code = "cuenta_bloqueada"


# correo -> (intentos fallidos consecutivos, bloqueado_hasta)
_failed_attempts: dict[str, tuple[int, datetime | None]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize(correo: str) -> str:
    return correo.strip().lower()


def _hash_token(token: str) -> str:
    """El token de recuperación nunca se guarda en claro: solo su SHA-256."""
    return hashlib.sha256(token.encode()).hexdigest()


def _is_active(user: Usuario) -> bool:
    return getattr(user.estado, "value", user.estado) == "ACTIVO"


# --------------------------------------------------------------- registro
async def register_user(session: AsyncSession, data: UsuarioCreate) -> Usuario:
    correo = _normalize(data.correo)
    if await repository.get_user_by_email(session, correo):
        raise ConflictError("El correo ya está registrado.")
    user = Usuario(
        nombre=data.nombre.strip(),
        correo=correo,
        password_hash=security.hash_password(data.password),
    )  # rol=CLIENTE y estado=ACTIVO vienen del server_default
    return await repository.add_user(session, user)


# ------------------------------------------------------------------ login
async def authenticate(
    session: AsyncSession, correo: str, password: str
) -> tuple[str, Usuario]:
    correo = _normalize(correo)
    intentos, bloqueado_hasta = _failed_attempts.get(correo, (0, None))
    if bloqueado_hasta and bloqueado_hasta > _now():
        raise AccountLockedError(
            "Cuenta bloqueada temporalmente por intentos fallidos."
        )

    user = await repository.get_user_by_email(session, correo)
    if (
        user is None or user.password_hash is None
        or not security.verify_password(password, user.password_hash)
    ):
        intentos += 1
        if intentos >= MAX_FAILED_ATTEMPTS:
            _failed_attempts[correo] = (0, _now() + timedelta(minutes=LOCK_MINUTES))
        else:
            _failed_attempts[correo] = (intentos, None)
        raise AuthenticationError("Credenciales inválidas.")

    if not _is_active(user):
        raise ForbiddenError("La cuenta está inactiva.")

    _failed_attempts.pop(correo, None)
    token = security.create_access_token(str(user.id_usuario))
    return token, user


# ------------------------------------------------------------------ Google
async def authenticate_google(
    session: AsyncSession, claims: dict[str, Any]
) -> tuple[str, Usuario]:
    """Inicia sesión con claims ya verificados, sin enlazar cuentas por correo."""
    sub = claims["sub"]
    user = await repository.get_user_by_google_sub(session, sub)
    if user is None:
        user = await _provision_google_user(session, sub, claims)
    if not _is_active(user):
        raise ForbiddenError("La cuenta está inactiva.")
    return security.create_access_token(str(user.id_usuario)), user


async def _provision_google_user(
    session: AsyncSession, sub: str, claims: dict[str, Any]
) -> Usuario:
    correo = _normalize(google_identity.authoritative_email(claims))
    if await repository.get_user_by_email(session, correo):
        # El alta pudo confirmarse entre la primera lectura de sub y esta.
        winner = await repository.get_user_by_google_sub(session, sub)
        if winner is not None:
            return winner
        raise ConflictError("El correo ya está registrado.")
    name = claims.get("name")
    nombre = name.replace("\x00", "").strip() if isinstance(name, str) else ""
    try:
        user = await repository.add_user(
            session,
            Usuario(
                nombre=(nombre or correo.rsplit("@", 1)[0])[:120],
                correo=correo,
                google_sub=sub,
                rol=RolUsuario.CLIENTE,
            ),
        )
        await session.commit()
        return user
    except IntegrityError:
        await session.rollback()
        # Dos peticiones pueden no haber visto aún el alta que ganó el INSERT.
        winner = await repository.get_user_by_google_sub(session, sub)
        if winner is not None:
            return winner
        if await repository.get_user_by_email(session, correo):
            raise ConflictError("El correo ya está registrado.") from None
        raise


# ------------------------------------------------------------ recuperación
async def request_password_recovery(
    session: AsyncSession, data: RecuperarRequest
) -> str | None:
    """Devuelve un token solo para cuentas activas con contraseña local.

    El router debe responder igual en ambos casos (respuesta indistinguible)."""
    user = await repository.get_user_by_email(session, data.correo)
    if user is None or user.password_hash is None or not _is_active(user):
        return None

    now = _now()
    await repository.invalidate_user_tokens(session, user.id_usuario, now)

    token = secrets.token_urlsafe(32)  # 43 caracteres, aleatorio e impredecible
    await repository.add_recovery_token(
        session,
        TokenRecuperacion(
            id_usuario=user.id_usuario,
            token_hash=_hash_token(token),
            fecha_expiracion=now + timedelta(minutes=RECOVERY_TOKEN_MINUTES),
        ),
    )
    return token


async def reset_password(session: AsyncSession, data: RestablecerRequest) -> None:
    now = _now()
    token = await repository.get_recovery_token(session, _hash_token(data.token), now)
    if token is None:
        raise DomainError("Token inválido o expirado.")

    user = await repository.get_user_by_id(session, token.id_usuario)
    if user is None or user.password_hash is None:
        raise DomainError("Token inválido o expirado.")

    user.password_hash = security.hash_password(data.password)
    token.usado = True                                   # un solo uso
    await repository.invalidate_user_tokens(session, user.id_usuario, now)
    _failed_attempts.pop(_normalize(user.correo), None)  # desbloquea la cuenta
    await session.flush()                                # misma transacción
