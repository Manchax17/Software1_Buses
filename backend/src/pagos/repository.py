"""Acceso a datos de pagos.

Responsable: Jefferson.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from pagos.models import Pago
from ventas.models import Compra, ReservaSilla, Tiquete


def _pago_query():
    return select(Pago).options(
        selectinload(Pago.datos_tarjeta),
        selectinload(Pago.datos_pse),
        selectinload(Pago.transacciones),
    )


async def get_compra_con_reservas(
    session: AsyncSession, compra_id: int, *, bloquear: bool = False
) -> Compra | None:
    """Cargar la compra por ID junto con sus reservas, pasajeros y viaje."""

    query = (
        select(Compra)
        .where(Compra.id_compra == compra_id)
        .options(
            selectinload(Compra.pasajeros),
            selectinload(Compra.reservas),
        )
        .execution_options(populate_existing=True)
    )
    if bloquear:
        # El bloqueo de la compra debe ir antes que el de las reservas para
        # conservar el mismo orden que usa la expiración automática de ventas.
        query = query.with_for_update()
    return await session.scalar(query)


async def get_reservas_compra(
    session: AsyncSession, compra_id: int, *, bloquear: bool = False
) -> list[ReservaSilla]:
    """Consultar las reservas de una compra en orden estable."""

    query = (
        select(ReservaSilla)
        .where(ReservaSilla.id_compra == compra_id)
        .order_by(ReservaSilla.id_reserva)
        .execution_options(populate_existing=True)
    )
    if bloquear:
        query = query.with_for_update()
    return list(await session.scalars(query))


async def get_pago_por_compra(session: AsyncSession, compra_id: int) -> Pago | None:
    """Consultar el pago único de la compra e incluir sus transacciones."""

    return await session.scalar(
        _pago_query()
        .where(Pago.id_compra == compra_id)
        .execution_options(populate_existing=True)
    )


async def get_pago(session: AsyncSession, pago_id: int) -> Pago | None:
    """Consultar el pago por su clave primaria."""

    return await session.scalar(
        _pago_query()
        .where(Pago.id_pago == pago_id)
        .execution_options(populate_existing=True)
    )


async def get_tiquetes_compra(
    session: AsyncSession, compra_id: int
) -> list[Tiquete]:
    """Consultar los tiquetes ya emitidos para una compra."""

    return list(
        await session.scalars(
            select(Tiquete)
            .where(Tiquete.id_compra == compra_id)
            .order_by(Tiquete.id_tiquete)
        )
    )
