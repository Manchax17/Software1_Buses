"""Router HTTP del subsistema de cancelaciones."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones import service
from cancelaciones.schemas import CancelacionOut, CotizacionOut
from compartido.auth import CurrentUser
from compartido.database import get_session

router = APIRouter(prefix="/cancelaciones", tags=["cancelaciones"])


@router.get(
    "/cotizacion/{tiquete_id}",
    response_model=CotizacionOut,
    summary="Calcular el reembolso antes de cancelar",
)
async def cotizacion(
    tiquete_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> CotizacionOut:
    return await service.cotizar(session, tiquete_id, user)


@router.post(
    "/{tiquete_id}",
    response_model=CancelacionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Cancelar un tiquete y registrar el reembolso simulado",
)
async def cancelar(
    tiquete_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> CancelacionOut:
    return await service.cancelar(session, tiquete_id, user)
