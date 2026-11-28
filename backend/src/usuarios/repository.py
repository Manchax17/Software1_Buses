"""Acceso a datos del subsistema de usuarios."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from usuarios.models import TokenRecuperacion, Usuario


async def get_user_by_email(session: AsyncSession, correo: str) -> Usuario | None:
    result = await session.execute(
        select(Usuario).where(Usuario.correo == correo.lower())
    )
    return result.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: int) -> Usuario | None:
    return await session.get(Usuario, user_id)


async def add_user(session: AsyncSession, user: Usuario) -> Usuario:
    session.add(user)
    await session.flush()
    return user


async def add_recovery_token(
    session: AsyncSession, token: TokenRecuperacion
) -> TokenRecuperacion:
    session.add(token)
    await session.flush()
    return token


async def get_recovery_token(
    session: AsyncSession, token_hash: str, now: datetime
) -> TokenRecuperacion | None:
    result = await session.execute(
        select(TokenRecuperacion).where(
            TokenRecuperacion.token_hash == token_hash,
            TokenRecuperacion.usado.is_(False),
            TokenRecuperacion.fecha_expiracion > now,
        )
    )
    return result.scalar_one_or_none()


async def invalidate_user_tokens(
    session: AsyncSession, user_id: int, now: datetime
) -> None:
    await session.execute(
        update(TokenRecuperacion)
        .where(
            TokenRecuperacion.id_usuario == user_id,
            TokenRecuperacion.usado.is_(False),
        )
        .values(usado=True)
    )
