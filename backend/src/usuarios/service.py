"""Reglas de negocio de usuarios.

Responsable: Juan Sebastián.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from compartido import security
from compartido.config import settings
from compartido.enums import RolUsuario
from compartido.exceptions import (
    AuthenticationError,
    ConflictError,
    DomainError,
)
from compartido.exceptions import PermissionError as ForbiddenError
from usuarios import google_identity, repository
from usuarios.models import Sesion, TokenRecuperacion, Usuario
from usuarios.schemas import (
    CambiarContrasenaRequest,
    RecuperarRequest,
    RestablecerRequest,
    UsuarioCreate,
    UsuarioUpdate,
)

RECOVERY_TOKEN_MINUTES = 30
MAX_FAILED_ATTEMPTS = 5          # Autenticacion.intentosMaximos
LOCK_MINUTES = 15
# Verificar la contraseña actual desde el perfil no puede ser un oráculo ilimitado.
# Se usan los mismos valores que el bloqueo de ingreso, sobre un contador propio.
MAX_PASSWORD_CHECKS = 5          # Autenticacion.intentosMaximos
PASSWORD_CHECK_LOCK_MINUTES = 15
# La fila de sesión vence un poco después del ``exp`` del JWT: si el reloj del cliente
# va adelantado, la sesión sigue siendo válida mientras el token lo sea, y nunca al revés.
SESSION_EXPIRY_GRACE = timedelta(seconds=60)
MAX_TRACKED_UNKNOWN_ACCOUNTS = 2048


class AccountLockedError(DomainError):
    """Cuenta bloqueada por 5 intentos fallidos (el handler global la traduce a 423)."""

    status_code = 423
    code = "cuenta_bloqueada"


class PasswordAttemptsExceeded(DomainError):
    """Demasiadas verificaciones fallidas de la contraseña actual (423).

    Se distingue del bloqueo de ingreso a propósito: sólo impide cambiar la contraseña
    desde el perfil, no entrar a la cuenta ni restablecerla por recuperación.
    """

    status_code = 423
    code = "cambio_contrasena_bloqueado"


# correo -> (intentos fallidos consecutivos, bloqueado_hasta)
# Solo para correos SIN fila en ``usuario``: el bloqueo de cuentas reales es persistente
# (``usuario.intentos_fallidos``/``bloqueado_hasta``) y este mapa únicamente iguala el
# tiempo de respuesta de una cuenta inexistente sin escribir en la base.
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


def _is_locked(bloqueado_hasta: datetime | None, now: datetime) -> bool:
    return bloqueado_hasta is not None and bloqueado_hasta > now


def _forget_unknown_account(correo: str) -> None:
    _failed_attempts.pop(correo, None)


def _register_unknown_attempt(correo: str, now: datetime) -> None:
    """Bloquear en memoria un correo inexistente sin crear filas en la base."""
    intentos, _ = _failed_attempts.get(correo, (0, None))
    intentos += 1
    if intentos >= MAX_FAILED_ATTEMPTS:
        _failed_attempts[correo] = (0, now + timedelta(minutes=LOCK_MINUTES))
        return
    if len(_failed_attempts) >= MAX_TRACKED_UNKNOWN_ACCOUNTS:
        # Cota de memoria ante un ataque de enumeración con correos al azar. Las cuentas
        # reales no dependen de este mapa, así que vaciarlo no las desbloquea.
        _failed_attempts.clear()
    _failed_attempts[correo] = (intentos, None)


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
    """Validar credenciales y abrir una sesión persistente.

    La fila del usuario se bloquea (``FOR UPDATE``) antes de verificar la contraseña y
    se mantiene bloqueada hasta el ``commit``. Así este inicio de sesión se serializa con
    el cambio de contraseña y con el restablecimiento, que toman el mismo bloqueo: si la
    contraseña cambia justo antes, esta petición verifica el hash ya invalidado y falla;
    nunca emite una sesión válida con credenciales que acaban de dejar de serlo.
    """
    correo = _normalize(correo)
    now = _now()
    user = await repository.lock_user_by_email(session, correo)
    if user is None:
        # El bloqueo se evalúa antes de contar: quien llega al límite recibe el mismo 401
        # que una contraseña incorrecta y solo el intento siguiente ve el 423.
        if _is_locked(_failed_attempts.get(correo, (0, None))[1], now):
            raise AccountLockedError(
                "Cuenta bloqueada temporalmente por intentos fallidos."
            )
        _register_unknown_attempt(correo, now)
        raise AuthenticationError("Credenciales inválidas.")

    if _is_locked(user.bloqueado_hasta, now):
        raise AccountLockedError(
            "Cuenta bloqueada temporalmente por intentos fallidos."
        )
    if user.bloqueado_hasta is not None:
        user.bloqueado_hasta = None  # el bloqueo venció: se reanuda el conteo desde cero

    if (
        user.password_hash is None
        or not security.verify_password(password, user.password_hash)
    ):
        await repository.register_failed_attempt(
            session,
            user,
            intentos_maximos=MAX_FAILED_ATTEMPTS,
            minutos_bloqueo=LOCK_MINUTES,
            now=now,
        )
        # El intento fallido se confirma aunque la petición termine en 401: es el dato
        # que hace que el bloqueo sobreviva a un reinicio del backend.
        await session.commit()
        raise AuthenticationError("Credenciales inválidas.")

    if not _is_active(user):
        raise ForbiddenError("La cuenta está inactiva.")

    await repository.clear_failed_attempts(session, user)
    token, _ = await _open_session(session, user, now)
    await session.commit()
    _forget_unknown_account(correo)
    return token, user


async def _open_session(
    session: AsyncSession, user: Usuario, now: datetime
) -> tuple[str, str]:
    """Abrir una sesión persistente y firmar el JWT que la referencia (``sid``).

    Es el único punto que emite tokens, para que la autenticación con contraseña y la
    de Google compartan vigencia, purga y forma del claim.
    """
    await repository.purge_dead_sessions(session, now)
    session_id = str(uuid4())
    minutos = settings.jwt_expiration_minutes
    await repository.add_session(
        session,
        Sesion(
            id_sesion=session_id,
            id_usuario=user.id_usuario,
            fecha_expiracion=now + timedelta(minutes=minutos) + SESSION_EXPIRY_GRACE,
        ),
    )
    token = security.create_access_token(
        str(user.id_usuario), session_id=session_id, expires_minutes=minutos
    )
    return token, session_id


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
    token, _ = await _open_session(session, user, _now())
    await session.commit()
    return token, user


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
def recovery_address(data: RecuperarRequest) -> str:
    return _normalize(data.correo)


def _can_recover(user: Usuario) -> bool:
    return user.google_sub is None and user.password_hash is not None and _is_active(user)


async def request_password_recovery(session: AsyncSession, correo: str) -> str | None:
    """Prepara la emisión; solo el llamador confirma y decide si entrega el correo."""
    user = await repository.lock_user_by_email(session, correo)
    if user is None or not _can_recover(user):
        return None

    now = _now()
    await repository.invalidate_user_tokens(session, user.id_usuario, now)

    token = secrets.token_urlsafe(32)  # 43 caracteres, aleatorio e impredecible
    await repository.add_recovery_token(
        session,
        TokenRecuperacion(
            id_usuario=user.id_usuario,
            token_hash=_hash_token(token),
            creado_en=now,
            fecha_expiracion=now + timedelta(minutes=RECOVERY_TOKEN_MINUTES),
        ),
    )
    return token


async def reset_password(session: AsyncSession, data: RestablecerRequest) -> None:
    try:
        token_hash = _hash_token(data.token)
    except UnicodeError:
        raise DomainError("Token inválido o expirado.") from None
    user_id = await repository.get_recovery_user_id(session, token_hash)
    if user_id is None:
        raise DomainError("Token inválido o expirado.")

    user = await repository.lock_user_by_id(session, user_id)
    if user is None or not _can_recover(user):
        raise DomainError("Token inválido o expirado.")

    now = _now()
    if await repository.get_recovery_token(session, user_id, token_hash, now) is None:
        raise DomainError("Token inválido o expirado.")

    correo = _normalize(user.correo)
    try:
        user.password_hash = await run_in_threadpool(security.hash_password, data.password)
    except ValueError:
        raise DomainError("Contraseña inválida.") from None
    # Consume el token validado y cualquier otro aún vigente bajo el mismo lock.
    await repository.invalidate_user_tokens(session, user_id, now)
    # La contraseña anterior deja de existir: toda sesión abierta con ella se revoca.
    await repository.close_user_sessions(session, user_id)
    await repository.clear_failed_attempts(session, user)
    # El bloqueo del cambio de contraseña caduca con la contraseña que lo produjo.
    await repository.clear_password_attempts(session, user)
    await session.commit()
    _forget_unknown_account(correo)  # desbloquea solo tras confirmación durable


# ------------------------------------------------------------------ perfil
async def update_profile(
    session: AsyncSession, user: Usuario, data: UsuarioUpdate
) -> Usuario:
    """Actualizar los campos editables del propio perfil.

    Solo ``nombre``: el correo es la identidad de la cuenta y se mantiene de solo lectura
    en esta iteración, así que un intento de cambiarlo se rechaza con 422 en el esquema.
    """
    user.nombre = data.nombre
    await session.commit()
    return user


# --------------------------------------------------------------- contraseña
async def change_password(
    session: AsyncSession,
    user: Usuario,
    data: CambiarContrasenaRequest,
    *,
    current_session_id: str,
) -> None:
    """Cambiar la contraseña de la cuenta y revocar el resto del acceso.

    Bloquea la fila del usuario antes de verificar la contraseña actual, con lo que se
    serializa con ``authenticate``: un inicio de sesión simultáneo no puede emitir una
    sesión con la contraseña que esta operación está a punto de invalidar.
    """
    locked = await repository.lock_user_by_id(session, user.id_usuario)
    if locked is None or not _is_active(locked):
        raise AuthenticationError("Usuario no encontrado o inactivo")
    if locked.password_hash is None:
        # Cuenta de Google: no se le asigna una contraseña local a la ligera.
        raise ConflictError(
            "Esta cuenta inicia sesión con Google. Usa la recuperación de contraseña "
            "si necesitas acceso con contraseña."
        )

    now = _now()
    if _is_locked(locked.bloqueado_contrasena_hasta, now):
        # Se evalúa antes de contar y antes de verificar: con el límite alcanzado no se
        # compara ninguna contraseña, así el endpoint deja de ser un oráculo.
        raise PasswordAttemptsExceeded(
            "Demasiados intentos con la contraseña actual. Espera "
            f"{PASSWORD_CHECK_LOCK_MINUTES} minutos o restablece el acceso desde "
            "«Olvidé mi contraseña»."
        )
    if locked.bloqueado_contrasena_hasta is not None:
        locked.bloqueado_contrasena_hasta = None  # el bloqueo venció: se reanuda el conteo

    if not security.verify_password(data.password_actual, locked.password_hash):
        await repository.register_password_attempt(
            session,
            locked,
            intentos_maximos=MAX_PASSWORD_CHECKS,
            minutos_bloqueo=PASSWORD_CHECK_LOCK_MINUTES,
            now=now,
        )
        # El intento se confirma aunque la respuesta sea 400: el bloqueo tiene que
        # sobrevivir a un reinicio y a una petición que el cliente nunca reciba.
        await session.commit()
        raise DomainError("La contraseña actual no es correcta.")
    if data.password_nueva == data.password_actual or security.verify_password(
        data.password_nueva, locked.password_hash
    ):
        raise DomainError("La nueva contraseña debe ser distinta de la actual.")

    try:
        nuevo_hash = await run_in_threadpool(security.hash_password, data.password_nueva)
    except ValueError:
        raise DomainError("Contraseña inválida.") from None

    locked.password_hash = nuevo_hash
    # Los enlaces de recuperación pendientes perderían sentido con la contraseña nueva.
    await repository.invalidate_user_tokens(session, locked.id_usuario, now)
    # La sesión que hace el cambio se conserva; las demás dejan de servir.
    await repository.close_other_sessions(
        session, locked.id_usuario, current_session_id
    )
    await repository.clear_failed_attempts(session, locked)
    await repository.clear_password_attempts(session, locked)
    await session.commit()


# ---------------------------------------------------------------- sesiones
async def logout(session: AsyncSession, user: Usuario, session_id: str) -> None:
    """Cerrar la sesión del token actual; el JWT deja de valer en la siguiente petición."""
    await repository.close_session(session, session_id, user.id_usuario)
    await session.commit()


async def list_sessions(
    session: AsyncSession, user: Usuario, now: datetime
) -> list[Sesion]:
    await repository.purge_dead_sessions(session, now)
    await session.commit()
    return await repository.list_active_sessions(session, user.id_usuario, now)


async def close_other_sessions(
    session: AsyncSession, user: Usuario, current_session_id: str
) -> int:
    cerradas = await repository.close_other_sessions(
        session, user.id_usuario, current_session_id
    )
    await session.commit()
    return cerradas
