"""Router del subsistema compartido: salud y metadatos de la API."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.config import settings
from compartido.database import get_session
from compartido.exceptions import DatabaseUnavailableError
from compartido.schemas import HealthResponse
from compartido.service import database_is_available

router = APIRouter(prefix="/salud", tags=["salud"])


@router.get("", response_model=HealthResponse, summary="Estado de la API y PostgreSQL")
async def health(session: AsyncSession = Depends(get_session)) -> HealthResponse:
    available = await database_is_available(session)
    if not available:
        raise DatabaseUnavailableError("La base de datos no responde")
    return HealthResponse(estado="ok", base_datos="ok", entorno=settings.environment)
