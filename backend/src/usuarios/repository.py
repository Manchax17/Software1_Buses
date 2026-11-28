"""Acceso a datos de usuarios.

Responsable: Juan Sebastián. Completar los TODO sin cambiar los contratos públicos.
"""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.exceptions import PendingFeatureError
from usuarios.models import TokenRecuperacion, Usuario

_PENDING_DETAIL = "Funcionalidad pendiente: usuarios."


async def get_user_by_email(session: AsyncSession, correo: str) -> Usuario | None:
    """TODO: Buscar por correo normalizado."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_user_by_id(session: AsyncSession, user_id: int) -> Usuario | None:
    """TODO: Consultar el usuario por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def add_user(session: AsyncSession, user: Usuario) -> Usuario:
    """TODO: Añadir y hacer flush del usuario sin cerrar la transacción."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def add_recovery_token(
    session: AsyncSession, token: TokenRecuperacion
) -> TokenRecuperacion:
    """TODO: Persistir el hash del token sin cerrar la transacción."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_recovery_token(
    session: AsyncSession, token_hash: str, now: datetime
) -> TokenRecuperacion | None:
    """TODO: Buscar por hash y excluir tokens usados o vencidos."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def invalidate_user_tokens(
    session: AsyncSession, user_id: int, now: datetime
) -> None:
    """TODO: Marcar como usados los tokens activos del usuario en una sola actualización."""
    raise PendingFeatureError(_PENDING_DETAIL)
