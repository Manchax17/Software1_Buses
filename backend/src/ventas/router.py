"""Router HTTP del subsistema de ventas."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import CurrentUser
from compartido.database import get_session
from ventas import service
from ventas.schemas import AbandonoOut, CompraCreate, CompraOut, CompraPendienteOut, TiqueteOut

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
    "/compras/pendiente",
    response_model=CompraPendienteOut | None,
    summary="Consultar la compra activa del usuario autenticado",
)
async def obtener_compra_pendiente(
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> CompraPendienteOut | None:
    # Declarada antes de "/compras/{compra_id}" para que la ruta literal gane.
    return await service.obtener_compra_pendiente(session, user)


@router.post(
    "/compras/{id_compra}/abandonar",
    response_model=AbandonoOut,
    summary="Abandonar una compra no completada y liberar sus sillas",
)
async def abandonar_compra(
    id_compra: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> AbandonoOut:
    return await service.abandonar_compra(session, id_compra, user)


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
