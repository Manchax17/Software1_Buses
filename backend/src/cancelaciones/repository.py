"""Acceso a datos del subsistema de cancelaciones."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones.models import Cancelacion
from compartido.enums import EstadoReserva
from pagos.models import Pago
from ventas.models import ReservaSilla


async def get_cancelacion(
    session: AsyncSession, tiquete_id: int
) -> Cancelacion | None:
    result = await session.execute(
        select(Cancelacion).where(Cancelacion.id_tiquete == tiquete_id)
    )
    return result.scalar_one_or_none()


async def get_pago_compra(session: AsyncSession, compra_id: int) -> Pago | None:
    result = await session.execute(select(Pago).where(Pago.id_compra == compra_id))
    return result.scalar_one_or_none()


async def get_reserva_confirmada(
    session: AsyncSession, viaje_id: int, silla_id: int
) -> ReservaSilla | None:
    result = await session.execute(
        select(ReservaSilla).where(
            ReservaSilla.id_viaje == viaje_id,
            ReservaSilla.id_silla == silla_id,
            ReservaSilla.estado == EstadoReserva.CONFIRMADA,
        )
    )
    return result.scalar_one_or_none()
