"""Acceso a datos de usuarios.

Responsable: Juan Sebastián. Solo consultas; ninguna regla de negocio.
Ninguna función hace commit: usan flush para no cerrar la transacción.
"""

from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from usuarios.models import Sesion, TokenRecuperacion, Usuario


async def get_user_by_email(session: AsyncSession, correo: str) -> Usuario | None:
    """Busca por correo normalizado (sin espacios y en minúsculas)."""
    normalizado = correo.strip().lower()
    result = await session.execute(
        select(Usuario).where(func.lower(Usuario.correo) == normalizado)
    )
    return result.scalar_one_or_none()


async def get_user_by_google_sub(session: AsyncSession, sub: str) -> Usuario | None:
    result = await session.execute(select(Usuario).where(Usuario.google_sub == sub))
    return result.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: int) -> Usuario | None:
    return await session.get(Usuario, user_id)


async def add_user(session: AsyncSession, user: Usuario) -> Usuario:
    session.add(user)
    await session.flush()      # asigna id_usuario sin cerrar la transacción
    await session.refresh(user)
    return user


async def add_recovery_token(
    session: AsyncSession, token: TokenRecuperacion
) -> TokenRecuperacion:
    session.add(token)
    await session.flush()
    return token


async def lock_user_by_email(session: AsyncSession, correo: str) -> Usuario | None:
    return await _lock_user(session, func.lower(Usuario.correo) == correo)


async def lock_user_by_id(session: AsyncSession, user_id: int) -> Usuario | None:
    return await _lock_user(session, Usuario.id_usuario == user_id)


async def _lock_user(session: AsyncSession, condition: ColumnElement[bool]) -> Usuario | None:
    """Leer el usuario con la fila bloqueada (``FOR UPDATE``) hasta el fin de la transacción.

    ``populate_existing`` evita devolver una copia obsoleta de la identidad ya cargada
    en la sesión: sin él se leería el valor anterior a un cambio concurrente.
    """
    result = await session.execute(
        select(Usuario).where(condition).with_for_update().execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def get_recovery_user_id(session: AsyncSession, token_hash: str) -> int | None:
    """Identifica la fila a bloquear sin leer la vigencia o bloquear el token."""
    result = await session.execute(
        select(TokenRecuperacion.id_usuario).where(TokenRecuperacion.token_hash == token_hash)
    )
    return result.scalar_one_or_none()


async def get_recovery_token(
    session: AsyncSession, user_id: int, token_hash: str, now: datetime
) -> TokenRecuperacion | None:
    """Relee el token NO usado y NO vencido, con la fila del usuario ya bloqueada."""
    result = await session.execute(
        select(TokenRecuperacion).where(
            TokenRecuperacion.id_usuario == user_id,
            TokenRecuperacion.token_hash == token_hash,
            TokenRecuperacion.usado.is_(False),
            TokenRecuperacion.fecha_expiracion > now,
        ).execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def invalidate_user_tokens(
    session: AsyncSession, user_id: int, now: datetime
) -> None:
    """Marca como usados todos los tokens activos del usuario en un solo UPDATE."""
    await session.execute(
        update(TokenRecuperacion)
        .where(
            TokenRecuperacion.id_usuario == user_id,
            TokenRecuperacion.usado.is_(False),
            TokenRecuperacion.fecha_expiracion > now,
        )
        .values(usado=True)
    )


# --------------------------------------------------------------------- sesiones
async def add_session(session: AsyncSession, row: Sesion) -> Sesion:
    session.add(row)
    await session.flush()
    return row


async def purge_dead_sessions(session: AsyncSession, now: datetime) -> int:
    """Borrar sesiones ya inservibles (revocadas o vencidas) para no crecer sin límite.

    No se hace en cada petición: sólo al abrir sesión y al listarlas.
    """
    resultado = await session.execute(
        delete(Sesion).where(or_(Sesion.activa.is_(False), Sesion.fecha_expiracion <= now))
    )
    return resultado.rowcount or 0


async def get_valid_session(
    session: AsyncSession, session_id: str, user_id: int, now: datetime
) -> Sesion | None:
    """Sesión vigente del usuario indicado; ``None`` si no existe, se revocó o venció."""
    return await session.scalar(
        select(Sesion).where(
            Sesion.id_sesion == session_id,
            Sesion.id_usuario == user_id,
            Sesion.activa.is_(True),
            Sesion.fecha_expiracion > now,
        )
    )


async def list_active_sessions(
    session: AsyncSession, user_id: int, now: datetime
) -> list[Sesion]:
    return list(
        await session.scalars(
            select(Sesion)
            .where(
                Sesion.id_usuario == user_id,
                Sesion.activa.is_(True),
                Sesion.fecha_expiracion > now,
            )
            .order_by(Sesion.creada_en.desc())
        )
    )


async def close_session(session: AsyncSession, session_id: str, user_id: int) -> bool:
    resultado = await session.execute(
        update(Sesion)
        .where(
            Sesion.id_sesion == session_id,
            Sesion.id_usuario == user_id,
            Sesion.activa.is_(True),
        )
        .values(activa=False)
    )
    return bool(resultado.rowcount)


async def close_other_sessions(
    session: AsyncSession, user_id: int, keep_session_id: str | None
) -> int:
    condiciones = [Sesion.id_usuario == user_id, Sesion.activa.is_(True)]
    if keep_session_id:
        condiciones.append(Sesion.id_sesion != keep_session_id)
    resultado = await session.execute(
        update(Sesion).where(*condiciones).values(activa=False)
    )
    return resultado.rowcount or 0


async def close_user_sessions(session: AsyncSession, user_id: int) -> int:
    resultado = await session.execute(
        update(Sesion)
        .where(Sesion.id_usuario == user_id, Sesion.activa.is_(True))
        .values(activa=False)
    )
    return resultado.rowcount or 0


# ------------------------------------------------------- bloqueo persistente
async def register_failed_attempt(
    session: AsyncSession,
    user: Usuario,
    *,
    intentos_maximos: int,
    minutos_bloqueo: int,
    now: datetime,
) -> tuple[int, datetime | None]:
    """Incrementar el contador del usuario bloqueado por el llamador con ``FOR UPDATE``.

    Un simple ``user.intentos_fallidos += 1`` sin bloqueo pierde actualizaciones cuando
    dos intentos simultáneos leen el mismo valor. El llamador debe haber obtenido
    ``user`` con ``lock_user_by_*`` para que la lectura y la escritura sean una sola
    sección crítica serializada por PostgreSQL.
    """
    user.intentos_fallidos += 1
    if user.intentos_fallidos >= intentos_maximos:
        user.bloqueado_hasta = now + timedelta(minutes=minutos_bloqueo)
        user.intentos_fallidos = 0
    await session.flush()
    return user.intentos_fallidos, user.bloqueado_hasta


async def clear_failed_attempts(session: AsyncSession, user: Usuario) -> None:
    user.intentos_fallidos = 0
    user.bloqueado_hasta = None
    await session.flush()


# ------------------------------------------- intentos del cambio de contraseña
async def register_password_attempt(
    session: AsyncSession,
    user: Usuario,
    *,
    intentos_maximos: int,
    minutos_bloqueo: int,
    now: datetime,
) -> tuple[int, datetime | None]:
    """Incrementar el contador del cambio de contraseña con la fila ya bloqueada.

    Es un contador distinto del de inicio de sesión a propósito: así un error de tipeo en
    el perfil no bloquea la entrada de la cuenta, ni un intento fallido de entrada consume
    intentos del perfil. El llamador debe haber obtenido ``user`` con ``lock_user_by_id``;
    esa sección crítica es la que impide perder incrementos simultáneos.
    """
    user.intentos_contrasena_fallidos += 1
    if user.intentos_contrasena_fallidos >= intentos_maximos:
        user.bloqueado_contrasena_hasta = now + timedelta(minutes=minutos_bloqueo)
        user.intentos_contrasena_fallidos = 0
    await session.flush()
    return user.intentos_contrasena_fallidos, user.bloqueado_contrasena_hasta


async def clear_password_attempts(session: AsyncSession, user: Usuario) -> None:
    user.intentos_contrasena_fallidos = 0
    user.bloqueado_contrasena_hasta = None
    await session.flush()
