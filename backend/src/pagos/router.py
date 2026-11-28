"""Router HTTP del subsistema de pagos."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import CurrentUser
from compartido.database import get_session
from pagos import service
from pagos.schemas import PagoOut, PagoSimuladoRequest

router = APIRouter(prefix="/pagos", tags=["pagos"])


@router.post(
    "/simulado",
    response_model=PagoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Procesar un pago simulado (no mueve dinero real)",
)
async def pago_simulado(
    data: PagoSimuladoRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> PagoOut:
    return await service.pagar_simulado(session, user, data)


@router.get(
    "/{compra_id}",
    response_model=PagoOut,
    summary="Consultar el pago de una compra",
)
async def obtener_pago(
    compra_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> PagoOut:
    return await service.obtener_pago(session, compra_id, user)
