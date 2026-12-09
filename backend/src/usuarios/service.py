"""Reglas de negocio de usuarios.

Responsable: Juan Sebastián.

Nota: get_session no hace commit, por eso cada operación de este servicio
confirma (commit) sus propios cambios. Los intentos fallidos se confirman ANTES
de lanzar el error, para que el contador persista aunque la petición falle.
"""

import asyncio
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.config import settings
from compartido import security
from compartido.exceptions import (
    AuthenticationError,
    ConflictError,
    DomainError,
)
from compartido.exceptions import PermissionError as ForbiddenError
from usuarios import repository
from usuarios.models import Sesion, TokenRecuperacion, Usuario
from usuarios.schemas import (
    CambiarPasswordRequest,
    RecuperarRequest,
    RestablecerRequest,
    UsuarioCreate,
    UsuarioUpdate,
)

RECOVERY_TOKEN_MINUTES = 30
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


class AccountLockedError(DomainError):
    """Cuenta bloqueada por intentos fallidos (el handler global la traduce a 423)."""

    status_code = 423
    code = "cuenta_bloqueada"


class GoogleUnavailableError(DomainError):
    status_code = 502
    code = "google_no_disponible"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize(correo: str) -> str:
    return correo.strip().lower()


def _hash_token(token: str) -> str:
    """El token de recuperación nunca se guarda en claro: solo su SHA-256."""
    return hashlib.sha256(token.encode()).hexdigest()


def _is_active(user: Usuario) -> bool:
    return getattr(user.estado, "value", user.estado) == "ACTIVO"


# ----------------------------------------------------------------- sesiones
async def _open_session(session: AsyncSession, user: Usuario) -> str:
    """GestorSesiones.crearSesion: guarda la sesión (30 min) y devuelve el JWT.

    El JWT lleva el id de sesión en el claim "sid"; compartido/auth.py lo
    consulta en cada petición, así que cerrar o vencer la sesión invalida el token.
    """
    now = _now()
    expira = now + timedelta(minutes=settings.jwt_expiration_minutes)
    sid = str(uuid.uuid4())

    await repository.purge_expired_sessions(session, now)
    await repository.add_session(
        session, Sesion(id_sesion=sid, id_usuario=user.id_usuario, fecha_expiracion=expira)
    )
    await session.commit()

    payload = {
        "sub": str(user.id_usuario),
        "sid": sid,
        "iat": int(now.timestamp()),
        "exp": int(expira.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


async def logout(session: AsyncSession, session_id: str | None, user_id: int) -> None:
    """Cierre de sesión: marca la sesión como inactiva."""
    if session_id:
        await repository.close_session(session, session_id, user_id)
        await session.commit()


# ----------------------------------------------------------------- registro
async def register_user(session: AsyncSession, data: UsuarioCreate) -> Usuario:
    correo = _normalize(data.correo)
    if await repository.get_user_by_email(session, correo):
        raise ConflictError("El correo ya está registrado.")
    user = Usuario(
        nombre=data.nombre.strip(),
        correo=correo,
        password_hash=security.hash_password(data.password),
    )  # rol=CLIENTE y estado=ACTIVO vienen del server_default
    try:
        user = await repository.add_user(session, user)
        await session.commit()
    except IntegrityError:  # dos registros simultáneos con el mismo correo
        await session.rollback()
        raise ConflictError("El correo ya está registrado.")
    return user


# -------------------------------------------------------------------- login
async def authenticate(
    session: AsyncSession, correo: str, password: str
) -> tuple[str, Usuario]:
    correo = _normalize(correo)
    now = _now()
    user = await repository.get_user_by_email(session, correo)

    if user is not None and user.bloqueado_hasta and user.bloqueado_hasta > now:
        raise AccountLockedError(
            "Cuenta bloqueada temporalmente por intentos fallidos."
        )

    if user is None or not security.verify_password(password, user.password_hash):
        if user is not None:
            user.intentos_fallidos += 1
            if user.intentos_fallidos >= settings.login_max_attempts:
                user.bloqueado_hasta = now + timedelta(minutes=settings.login_lock_minutes)
                user.intentos_fallidos = 0
            await session.commit()  # persistir el contador antes de fallar
        raise AuthenticationError("Credenciales inválidas.")

    if not _is_active(user):
        raise ForbiddenError("La cuenta está inactiva.")

    user.intentos_fallidos = 0
    user.bloqueado_hasta = None
    token = await _open_session(session, user)  # incluye commit
    return token, user


# ------------------------------------------------------------ Google OAuth
def _fetch_google_tokeninfo(id_token: str) -> dict | None:
    """Llamada bloqueante a Google; se ejecuta en un hilo. None = token inválido."""
    url = f"{GOOGLE_TOKENINFO_URL}?{urllib.parse.urlencode({'id_token': id_token})}"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:  # noqa: S310
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError:
        return None  # Google rechazó el token (firma inválida, vencido, etc.)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise GoogleUnavailableError("No se pudo contactar a Google.") from exc


async def authenticate_google(
    session: AsyncSession, id_token: str
) -> tuple[str, Usuario]:
    """Login o registro con Google. El id_token se valida aquí, en el backend."""
    if not settings.google_client_id:
        raise GoogleUnavailableError("El acceso con Google no está configurado.")

    info = await asyncio.to_thread(_fetch_google_tokeninfo, id_token)
    if (
        info is None
        or info.get("aud") != settings.google_client_id
        or info.get("iss") not in GOOGLE_ISSUERS
        or str(info.get("email_verified")).lower() != "true"
        or not info.get("email")
    ):
        raise AuthenticationError("Token de Google inválido.")

    correo = _normalize(info["email"])
    user = await repository.get_user_by_email(session, correo)
    if user is None:
        try:
            user = await repository.add_user(
                session,
                Usuario(
                    nombre=(info.get("name") or correo.split("@")[0])[:120],
                    correo=correo,
                    # Contraseña aleatoria: la cuenta solo se usa con Google
                    # (o con "recuperar contraseña" si luego quiere una).
                    password_hash=security.hash_password(secrets.token_urlsafe(32)),
                ),
            )
        except IntegrityError:
            await session.rollback()
            user = await repository.get_user_by_email(session, correo)
            if user is None:
                raise AuthenticationError("No se pudo completar el acceso con Google.")
    if not _is_active(user):
        raise ForbiddenError("La cuenta está inactiva.")

    user.intentos_fallidos = 0
    user.bloqueado_hasta = None
    token = await _open_session(session, user)
    return token, user


# ------------------------------------------------------------------- perfil
async def update_profile(
    session: AsyncSession, user: Usuario, data: UsuarioUpdate
) -> Usuario:
    if data.nombre is not None:
        user.nombre = data.nombre.strip()
    await session.commit()
    await session.refresh(user)
    return user


async def change_password(
    session: AsyncSession,
    user: Usuario,
    current_session_id: str | None,
    data: CambiarPasswordRequest,
) -> int:
    """Cambia la contraseña verificando la actual y cierra las DEMÁS sesiones.

    Devuelve cuántas sesiones se cerraron. La sesión actual sigue abierta."""
    if not security.verify_password(data.password_actual, user.password_hash):
        raise DomainError("La contraseña actual es incorrecta.")
    if data.password_actual == data.password_nueva:
        raise DomainError("La nueva contraseña debe ser distinta de la actual.")
    user.password_hash = security.hash_password(data.password_nueva)
    cerradas = await repository.close_other_sessions(
        session, user.id_usuario, current_session_id
    )
    await session.commit()
    return cerradas


async def list_sessions(
    session: AsyncSession, user: Usuario, current_session_id: str | None
) -> list[dict]:
    sesiones = await repository.list_active_sessions(session, user.id_usuario, _now())
    return [
        {
            "id_sesion": s.id_sesion,
            "creada_en": s.creada_en,
            "fecha_expiracion": s.fecha_expiracion,
            "actual": s.id_sesion == current_session_id,
        }
        for s in sesiones
    ]


async def close_other_sessions(
    session: AsyncSession, user: Usuario, current_session_id: str | None
) -> int:
    cerradas = await repository.close_other_sessions(
        session, user.id_usuario, current_session_id
    )
    await session.commit()
    return cerradas


# ------------------------------------------------------------- recuperación
async def request_password_recovery(
    session: AsyncSession, data: RecuperarRequest
) -> str | None:
    """Devuelve el token en claro solo si el usuario existe; si no, None.

    El router responde igual en ambos casos (respuesta indistinguible)."""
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
    await session.commit()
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
    token.usado = True  # un solo uso
    await repository.invalidate_user_tokens(session, user.id_usuario, now)
    await repository.close_user_sessions(session, user.id_usuario)  # cierra sesiones abiertas
    user.intentos_fallidos = 0  # desbloquea la cuenta
    user.bloqueado_hasta = None
    await session.commit()  # todo en la misma transacción