"""Acceso a datos de despacho.

Responsable: Erwin. Completar los TODO sin cambiar los contratos públicos.
"""

from datetime import date

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from compartido.enums import (
    EstadoGeneral,
    EstadoReserva,
    EstadoSilla,
    EstadoTiquete,
    EstadoViaje,
)
from compartido.exceptions import PendingFeatureError
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from ventas.models import ReservaSilla, Tiquete

_PENDING_DETAIL = "Funcionalidad pendiente: despacho."


async def list_ciudades(
    session: AsyncSession, solo_activas: bool = False
) -> list[Ciudad]:
    stmt = select(Ciudad).order_by(Ciudad.nombre)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_ciudad(session: AsyncSession, ciudad_id: int) -> Ciudad | None:
    return await session.get(Ciudad, ciudad_id)


async def list_rutas(session: AsyncSession, solo_activas: bool = False) -> list[tuple]:
    origen = aliased(Ciudad)
    destino = aliased(Ciudad)

    stmt = (
        select(Ruta, origen.nombre, destino.nombre)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .order_by(origen.nombre, destino.nombre)
    )
    if solo_activas:
        stmt = stmt.where(Ruta.estado == EstadoGeneral.ACTIVO)

    result = await session.execute(stmt)
    return list(result.all())


async def list_buses(session: AsyncSession) -> list[Bus]:
    stmt = select(Bus).order_by(Bus.placa)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_conductores(session: AsyncSession) -> list[Conductor]:
    stmt = select(Conductor).order_by(Conductor.nombre)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_viajes(
    session: AsyncSession,
    origen: str | None = None,
    destino: str | None = None,
    fecha: date | None = None,
    solo_programados: bool = True,
) -> list[tuple]:
    origen_c = aliased(Ciudad)
    destino_c = aliased(Ciudad)

    reserva_vigente = exists(
        select(1).where(
            ReservaSilla.id_viaje == Viaje.id_viaje,
            ReservaSilla.id_silla == SillaBus.id_silla,
            or_(
                ReservaSilla.estado == EstadoReserva.CONFIRMADA,
                and_(
                    ReservaSilla.estado == EstadoReserva.ACTIVA,
                    ReservaSilla.fecha_hora_expiracion > func.now(),
                ),
            ),
        )
    )
    tiquete_vendido = exists(
        select(1).where(
            Tiquete.id_viaje == Viaje.id_viaje,
            Tiquete.id_silla == SillaBus.id_silla,
            Tiquete.estado == EstadoTiquete.VENDIDO,
        )
    )
    disponibles_subq = (
        select(func.count(SillaBus.id_silla))
        .where(
            SillaBus.id_bus == Viaje.id_bus,
            SillaBus.estado == EstadoSilla.HABILITADA,
            ~reserva_vigente,
            ~tiquete_vendido,
        )
        .correlate(Viaje)
        .scalar_subquery()
    )

    stmt = (
        select(
            Viaje,
            Ruta,
            Bus,
            Conductor,
            origen_c.nombre,
            destino_c.nombre,
            disponibles_subq.label("disponibles"),
        )
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(Conductor, Viaje.id_conductor == Conductor.id_conductor)
        .join(origen_c, Ruta.id_origen == origen_c.id_ciudad)
        .join(destino_c, Ruta.id_destino == destino_c.id_ciudad)
        .order_by(Viaje.fecha_hora_salida)
    )

    if solo_programados:
        stmt = stmt.where(Viaje.estado == EstadoViaje.PROGRAMADO)
    if origen:
        stmt = stmt.where(origen_c.nombre.ilike(f"%{origen.strip()}%"))
    if destino:
        stmt = stmt.where(destino_c.nombre.ilike(f"%{destino.strip()}%"))
    if fecha:
        stmt = stmt.where(
            func.date(func.timezone("America/Bogota", Viaje.fecha_hora_salida)) == fecha
        )

    result = await session.execute(stmt)
    return list(result.all())


async def get_viaje(session: AsyncSession, viaje_id: int) -> Viaje | None:
    return await session.get(Viaje, viaje_id)


async def get_viaje_completo(
    session: AsyncSession, viaje_id: int
) -> tuple[Viaje, Ruta, Bus, Conductor, str, str] | None:
    origen = aliased(Ciudad)
    destino = aliased(Ciudad)

    stmt = (
        select(Viaje, Ruta, Bus, Conductor, origen.nombre, destino.nombre)
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(Conductor, Viaje.id_conductor == Conductor.id_conductor)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .where(Viaje.id_viaje == viaje_id)
    )
    result = await session.execute(stmt)
    row = result.first()
    return tuple(row) if row is not None else None


async def count_disponibles(session: AsyncSession, viaje_id: int) -> int:
    reserva_vigente = exists(
        select(1).where(
            ReservaSilla.id_viaje == viaje_id,
            ReservaSilla.id_silla == SillaBus.id_silla,
            or_(
                ReservaSilla.estado == EstadoReserva.CONFIRMADA,
                and_(
                    ReservaSilla.estado == EstadoReserva.ACTIVA,
                    ReservaSilla.fecha_hora_expiracion > func.now(),
                ),
            ),
        )
    )
    tiquete_vendido = exists(
        select(1).where(
            Tiquete.id_viaje == viaje_id,
            Tiquete.id_silla == SillaBus.id_silla,
            Tiquete.estado == EstadoTiquete.VENDIDO,
        )
    )

    stmt = (
        select(func.count(SillaBus.id_silla))
        .join(Viaje, Viaje.id_bus == SillaBus.id_bus)
        .where(
            Viaje.id_viaje == viaje_id,
            SillaBus.estado == EstadoSilla.HABILITADA,
            ~reserva_vigente,
            ~tiquete_vendido,
        )
    )
    result = await session.execute(stmt)
    return int(result.scalar_one())


async def get_sillas_mapa(
    session: AsyncSession, viaje_id: int, bus_id: int
) -> list[tuple]:
    tiene_reserva = exists(
        select(1).where(
            ReservaSilla.id_viaje == viaje_id,
            ReservaSilla.id_silla == SillaBus.id_silla,
            or_(
                ReservaSilla.estado == EstadoReserva.CONFIRMADA,
                and_(
                    ReservaSilla.estado == EstadoReserva.ACTIVA,
                    ReservaSilla.fecha_hora_expiracion > func.now(),
                ),
            ),
        )
    )
    tiene_tiquete = exists(
        select(1).where(
            Tiquete.id_viaje == viaje_id,
            Tiquete.id_silla == SillaBus.id_silla,
            Tiquete.estado == EstadoTiquete.VENDIDO,
        )
    )

    stmt = (
        select(
            SillaBus,
            tiene_reserva.label("reservada"),
            tiene_tiquete.label("vendida"),
        )
        .where(SillaBus.id_bus == bus_id)
        .order_by(SillaBus.id_silla)
    )
    result = await session.execute(stmt)
    return list(result.all())


async def get_sillas_por_ids(
    session: AsyncSession, bus_id: int, ids: list[int]
) -> list[SillaBus]:
    if not ids:
        return []
    stmt = select(SillaBus).where(
        SillaBus.id_bus == bus_id,
        SillaBus.id_silla.in_(ids),
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_bus(session: AsyncSession, bus_id: int) -> Bus | None:
    return await session.get(Bus, bus_id)


async def get_conductor(session: AsyncSession, conductor_id: int) -> Conductor | None:
    return await session.get(Conductor, conductor_id)


async def get_ruta(session: AsyncSession, ruta_id: int) -> Ruta | None:
    return await session.get(Ruta, ruta_id)


async def add(session: AsyncSession, entity):
    session.add(entity)
    await session.flush()
    return entity
