"""Acceso a datos de usuarios.

Responsable: Juan Sebastián. Solo consultas; ninguna regla de negocio.
Ninguna función hace commit: usan flush para no cerrar la transacción.
"""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from usuarios.models import TokenRecuperacion, Usuario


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


async def lock_recovery_user_by_email(session: AsyncSession, correo: str) -> Usuario | None:
    return await _lock_recovery_user(session, func.lower(Usuario.correo) == correo)


async def lock_recovery_user_by_id(session: AsyncSession, user_id: int) -> Usuario | None:
    return await _lock_recovery_user(session, Usuario.id_usuario == user_id)


async def _lock_recovery_user(session: AsyncSession, condition: ColumnElement[bool]) -> Usuario | None:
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
