"""Acceso a datos del subsistema de ventas."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from cancelaciones.models import Cancelacion
from compartido.enums import EstadoReserva, EstadoTiquete
from despacho.models import Ciudad, Ruta, SillaBus, Viaje
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete


async def get_compra(session: AsyncSession, compra_id: int) -> Compra | None:
    result = await session.execute(
        select(Compra)
        .where(Compra.id_compra == compra_id)
        .options(selectinload(Compra.pasajeros), selectinload(Compra.reservas))
    )
    return result.scalar_one_or_none()


async def get_reservas_compra(
    session: AsyncSession, compra_id: int
) -> list[ReservaSilla]:
    result = await session.execute(
        select(ReservaSilla).where(ReservaSilla.id_compra == compra_id)
    )
    return list(result.scalars().all())


async def sillas_ocupadas(
    session: AsyncSession, viaje_id: int, silla_ids: list[int], now: datetime
) -> set[int]:
    """Sillas con reserva vigente o tiquete vendido para el viaje."""

    reservas = await session.execute(
        select(ReservaSilla.id_silla).where(
            ReservaSilla.id_viaje == viaje_id,
            ReservaSilla.id_silla.in_(silla_ids),
            ReservaSilla.estado.in_(
                [EstadoReserva.ACTIVA.value, EstadoReserva.CONFIRMADA.value]
            ),
            ReservaSilla.fecha_hora_expiracion > now,
        )
    )
    tiquetes = await session.execute(
        select(Tiquete.id_silla).where(
            Tiquete.id_viaje == viaje_id,
            Tiquete.id_silla.in_(silla_ids),
            Tiquete.estado == EstadoTiquete.VENDIDO,
        )
    )
    return {row[0] for row in reservas.all()} | {row[0] for row in tiquetes.all()}


async def expirar_reservas_vencidas(
    session: AsyncSession, viaje_id: int, now: datetime
) -> int:
    """Marca como EXPIRADA las reservas ACTIVA ya vencidas del viaje.

    Es indispensable antes de insertar una nueva reserva: el índice único
    parcial sigue bloqueando las filas ACTIVA aunque su fecha ya venció. Si el
    job de APScheduler no ha corrido, la compra debe liberar esas filas en la
    misma transacción para que disponibilidad y restricción coincidan.
    """

    result = await session.execute(
        update(ReservaSilla)
        .where(
            ReservaSilla.id_viaje == viaje_id,
            ReservaSilla.estado == EstadoReserva.ACTIVA,
            ReservaSilla.fecha_hora_expiracion <= now,
        )
        .values(estado=EstadoReserva.EXPIRADA)
    )
    return result.rowcount or 0


async def get_tiquetes_usuario(
    session: AsyncSession, user_id: int
) -> list[tuple]:
    origen = aliased(Ciudad)
    destino = aliased(Ciudad)
    stmt = (
        select(
            Tiquete,
            Pasajero,
            SillaBus.numero,
            Viaje,
            Ruta,
            origen.nombre,
            destino.nombre,
            Cancelacion.fecha_hora,
            Cancelacion.porcentaje_reembolso,
            Cancelacion.monto_reembolso,
        )
        .join(Compra, Tiquete.id_compra == Compra.id_compra)
        .join(Pasajero, Tiquete.id_pasajero == Pasajero.id_pasajero)
        .join(SillaBus, Tiquete.id_silla == SillaBus.id_silla)
        .join(Viaje, Tiquete.id_viaje == Viaje.id_viaje)
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .outerjoin(Cancelacion, Cancelacion.id_tiquete == Tiquete.id_tiquete)
        .where(Compra.id_usuario == user_id)
        .order_by(Tiquete.emitido_en.desc())
    )
    result = await session.execute(stmt)
    return list(result.all())


async def get_tiquete(
    session: AsyncSession, tiquete_id: int
) -> tuple | None:
    origen = aliased(Ciudad)
    destino = aliased(Ciudad)
    stmt = (
        select(
            Tiquete,
            Pasajero,
            SillaBus.numero,
            Viaje,
            Ruta,
            origen.nombre,
            destino.nombre,
            Compra,
        )
        .join(Compra, Tiquete.id_compra == Compra.id_compra)
        .join(Pasajero, Tiquete.id_pasajero == Pasajero.id_pasajero)
        .join(SillaBus, Tiquete.id_silla == SillaBus.id_silla)
        .join(Viaje, Tiquete.id_viaje == Viaje.id_viaje)
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .where(Tiquete.id_tiquete == tiquete_id)
    )
    result = await session.execute(stmt)
    return result.first()


async def get_silla(session: AsyncSession, silla_id: int) -> SillaBus | None:
    return await session.get(SillaBus, silla_id)


async def get_sillas_viaje(
    session: AsyncSession, viaje_id: int, bus_id: int
) -> dict[int, SillaBus]:
    result = await session.execute(
        select(SillaBus).where(SillaBus.id_bus == bus_id)
    )
    return {silla.id_silla: silla for silla in result.scalars().all()}


async def get_reserva_por_silla(
    session: AsyncSession, viaje_id: int, silla_id: int
) -> ReservaSilla | None:
    result = await session.execute(
        select(ReservaSilla).where(
            ReservaSilla.id_viaje == viaje_id,
            ReservaSilla.id_silla == silla_id,
            ReservaSilla.estado.in_(
                [EstadoReserva.ACTIVA.value, EstadoReserva.CONFIRMADA.value]
            ),
        )
    )
    return result.scalar_one_or_none()
