"""Acceso a datos del subsistema de pagos."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ventas.models import Compra
from pagos.models import Pago


async def get_compra_con_reservas(
    session: AsyncSession, compra_id: int
) -> Compra | None:
    result = await session.execute(
        select(Compra)
        .where(Compra.id_compra == compra_id)
        .options(selectinload(Compra.pasajeros), selectinload(Compra.reservas))
    )
    return result.scalar_one_or_none()


async def get_pago_por_compra(session: AsyncSession, compra_id: int) -> Pago | None:
    result = await session.execute(
        select(Pago)
        .where(Pago.id_compra == compra_id)
        .options(selectinload(Pago.transacciones))
    )
    return result.scalar_one_or_none()


async def get_pago(session: AsyncSession, pago_id: int) -> Pago | None:
    return await session.get(Pago, pago_id)
