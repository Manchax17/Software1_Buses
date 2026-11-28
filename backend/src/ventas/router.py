"""Router HTTP del subsistema de ventas."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import CurrentUser
from compartido.database import get_session
from ventas import service
from ventas.schemas import CompraCreate, CompraOut, TiqueteOut

router = APIRouter(tags=["ventas"])


@router.post(
    "/compras",
    response_model=CompraOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear compra y reservar sillas por 10 minutos",
)
async def crear_compra(
    data: CompraCreate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> CompraOut:
    return await service.crear_compra(session, user, data)


@router.get(
    "/compras/{compra_id}",
    response_model=CompraOut,
    summary="Consultar una compra propia",
)
async def obtener_compra(
    compra_id: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> CompraOut:
    return await service.obtener_compra(session, compra_id, user)


@router.get(
    "/mis-tiquetes",
    response_model=list[TiqueteOut],
    summary="Listar los tiquetes del usuario autenticado",
)
async def mis_tiquetes(
    user: CurrentUser, session: AsyncSession = Depends(get_session)
) -> list[TiqueteOut]:
    return await service.mis_tiquetes(session, user)
