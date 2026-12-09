"""Acceso a datos de usuarios.

Responsable: Juan Sebastián. Solo consultas; ninguna regla de negocio.
Ninguna función hace commit: el commit lo controla el servicio (get_session
no lo hace por su cuenta).
"""

from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from usuarios.models import Sesion, TokenRecuperacion, Usuario


async def get_user_by_email(session: AsyncSession, correo: str) -> Usuario | None:
    """Busca por correo normalizado (sin espacios y en minúsculas)."""
    normalizado = correo.strip().lower()
    result = await session.execute(
        select(Usuario).where(func.lower(Usuario.correo) == normalizado)
    )
    return result.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: int) -> Usuario | None:
    return await session.get(Usuario, user_id)


async def add_user(session: AsyncSession, user: Usuario) -> Usuario:
    session.add(user)
    await session.flush()  # asigna id_usuario sin cerrar la transacción
    await session.refresh(user)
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
    """Solo devuelve tokens NO usados y NO vencidos."""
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


# ------------------------------------------------------------ sesiones
async def add_session(session: AsyncSession, sesion: Sesion) -> Sesion:
    session.add(sesion)
    await session.flush()
    return sesion


async def close_session(session: AsyncSession, session_id: str, user_id: int) -> None:
    """Cierra una sesión concreta del usuario (logout)."""
    await session.execute(
        update(Sesion)
        .where(Sesion.id_sesion == session_id, Sesion.id_usuario == user_id)
        .values(activa=False)
    )


async def close_user_sessions(session: AsyncSession, user_id: int) -> None:
    """Cierra todas las sesiones activas del usuario (p. ej. al cambiar la contraseña)."""
    await session.execute(
        update(Sesion)
        .where(Sesion.id_usuario == user_id, Sesion.activa.is_(True))
        .values(activa=False)
    )


async def purge_expired_sessions(session: AsyncSession, now: datetime) -> None:
    """GestorSesiones.purgarExpiradas: borra sesiones vencidas."""
    await session.execute(delete(Sesion).where(Sesion.fecha_expiracion < now))


async def list_active_sessions(
    session: AsyncSession, user_id: int, now: datetime
) -> list[Sesion]:
    """Sesiones activas y no vencidas del usuario, de la más reciente a la más antigua."""
    result = await session.execute(
        select(Sesion)
        .where(
            Sesion.id_usuario == user_id,
            Sesion.activa.is_(True),
            Sesion.fecha_expiracion > now,
        )
        .order_by(Sesion.creada_en.desc())
    )
    return list(result.scalars().all())


async def close_other_sessions(
    session: AsyncSession, user_id: int, keep_session_id: str | None
) -> int:
    """Cierra todas las sesiones activas del usuario excepto la indicada. Devuelve cuántas."""
    stmt = update(Sesion).where(Sesion.id_usuario == user_id, Sesion.activa.is_(True))
    if keep_session_id:
        stmt = stmt.where(Sesion.id_sesion != keep_session_id)
    result = await session.execute(stmt.values(activa=False))
    return result.rowcount or 0