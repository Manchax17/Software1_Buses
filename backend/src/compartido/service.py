"""Servicio de salud del subsistema compartido."""

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.repository import ping


async def database_is_available(session: AsyncSession) -> bool:
    try:
        return await ping(session)
    except Exception:  # noqa: BLE001 - el healthcheck debe responder, no propagar
        return False
