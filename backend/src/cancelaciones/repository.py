"""Acceso a datos de cancelaciones.

Responsable: Jefferson.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones.models import Cancelacion
from compartido.enums import EstadoReserva
from despacho.models import Viaje
from pagos.models import Pago
from ventas.models import Compra, ReservaSilla, Tiquete


async def get_cancelacion(
    session: AsyncSession, tiquete_id: int
) -> Cancelacion | None:
    """Buscar si existe una cancelación para el tiquete."""

    return await session.scalar(
        select(Cancelacion)
        .where(Cancelacion.id_tiquete == tiquete_id)
        .execution_options(populate_existing=True)
    )


async def get_tiquete(
    session: AsyncSession, tiquete_id: int, *, bloquear: bool = False
) -> tuple[Tiquete, Viaje, Compra] | None:
    """Cargar el tiquete con su viaje y compra; opcionalmente bloquearlo."""

    query = (
        select(Tiquete, Viaje, Compra)
        .join(Viaje, Tiquete.id_viaje == Viaje.id_viaje)
        .join(Compra, Tiquete.id_compra == Compra.id_compra)
        .where(Tiquete.id_tiquete == tiquete_id)
        .execution_options(populate_existing=True)
    )
    if bloquear:
        query = query.with_for_update(of=Tiquete)
    row = (await session.execute(query)).one_or_none()
    if row is None:
        return None
    return row[0], row[1], row[2]


async def get_pago_compra(session: AsyncSession, compra_id: int) -> Pago | None:
    """Consultar el pago asociado a la compra que se va a reembolsar."""

    return await session.scalar(
        select(Pago)
        .where(Pago.id_compra == compra_id)
        .execution_options(populate_existing=True)
    )


async def get_reserva_confirmada(
    session: AsyncSession,
    viaje_id: int,
    silla_id: int,
    *,
    bloquear: bool = False,
) -> ReservaSilla | None:
    """Consultar la reserva confirmada del par viaje/silla para liberarla."""

    query = (
        select(ReservaSilla)
        .where(
            ReservaSilla.id_viaje == viaje_id,
            ReservaSilla.id_silla == silla_id,
            ReservaSilla.estado == EstadoReserva.CONFIRMADA,
        )
        .order_by(ReservaSilla.id_reserva.desc())
        .execution_options(populate_existing=True)
    )
    if bloquear:
        query = query.with_for_update()
    return await session.scalar(query)
