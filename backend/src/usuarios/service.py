"""Reglas de negocio de usuarios.

Responsable: Juan Sebastián.
"""

import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from compartido import security
from compartido.exceptions import (
    AuthenticationError,
    ConflictError,
    DomainError,
)
from compartido.exceptions import PermissionError as ForbiddenError
from usuarios import repository
from usuarios.models import TokenRecuperacion, Usuario
from usuarios.schemas import RecuperarRequest, RestablecerRequest, UsuarioCreate

RECOVERY_TOKEN_MINUTES = 30
MAX_FAILED_ATTEMPTS = 5          # Autenticacion.intentosMaximos
LOCK_MINUTES = 15


class AccountLockedError(DomainError):
    """Cuenta bloqueada por 5 intentos fallidos (el handler global la traduce a 423)."""

    status_code = 423
    code = "cuenta_bloqueada"


class GoogleUnavailableError(DomainError):
    status_code = 502
    code = "google_no_disponible"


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
    if user is None or not security.verify_password(password, user.password_hash):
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


# ------------------------------------------------------------ Google (extra)
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")


async def authenticate_google(
    session: AsyncSession, id_token: str
) -> tuple[str, Usuario]:
    """Login/registro con Google. Requiere endpoint nuevo aprobado por Diego."""
    if not GOOGLE_CLIENT_ID:
        raise GoogleUnavailableError("Google no está configurado.")
    import httpx  # import local: el módulo arranca aunque httpx no esté instalado

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                "https://oauth2.googleapis.com/tokeninfo", params={"id_token": id_token}
            )
    except httpx.HTTPError:
        raise GoogleUnavailableError("No se pudo contactar a Google.")
    if r.status_code != 200:
        raise AuthenticationError("Token de Google inválido.")
    info = r.json()
    if (
        info.get("aud") != GOOGLE_CLIENT_ID
        or str(info.get("email_verified")).lower() != "true"
    ):
        raise AuthenticationError("Token de Google no válido.")

    correo = _normalize(info["email"])
    user = await repository.get_user_by_email(session, correo)
    if user is None:
        user = await repository.add_user(
            session,
            Usuario(
                nombre=info.get("name") or correo.split("@")[0],
                correo=correo,
                password_hash=security.hash_password(secrets.token_urlsafe(32)),
            ),
        )
    if not _is_active(user):
        raise ForbiddenError("La cuenta está inactiva.")
    token = security.create_access_token(str(user.id_usuario))
    return token, user


# ------------------------------------------------------------ recuperación
async def request_password_recovery(
    session: AsyncSession, data: RecuperarRequest
) -> str | None:
    """Devuelve el token en claro solo si el usuario existe; si no, None.

    El router debe responder igual en ambos casos (respuesta indistinguible)."""
    user = await repository.get_user_by_email(session, data.correo)
    if user is None or not _is_active(user):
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
    if user is None:
        raise DomainError("Token inválido o expirado.")

    user.password_hash = security.hash_password(data.password)
    token.usado = True                                   # un solo uso
    await repository.invalidate_user_tokens(session, user.id_usuario, now)
    _failed_attempts.pop(_normalize(user.correo), None)  # desbloquea la cuenta
    await session.flush()                                # misma transacción
