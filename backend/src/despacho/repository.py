"""Acceso a datos del subsistema de despacho."""

from datetime import date, datetime, time

from sqlalchemy import and_, func, select, union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, joinedload

from compartido.enums import EstadoGeneral, EstadoReserva, EstadoTiquete
from compartido.utils import app_timezone, utc_now
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from ventas.models import ReservaSilla, Tiquete


async def list_ciudades(
    session: AsyncSession, solo_activas: bool = False
) -> list[Ciudad]:
    stmt = select(Ciudad).order_by(Ciudad.nombre)
    if solo_activas:
        stmt = stmt.where(Ciudad.estado == EstadoGeneral.ACTIVO)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_ciudad(session: AsyncSession, ciudad_id: int) -> Ciudad | None:
    return await session.get(Ciudad, ciudad_id)


async def list_rutas(session: AsyncSession, solo_activas: bool = False) -> list[tuple]:
    origen = aliased(Ciudad)
    destino = aliased(Ciudad)
    stmt = (
        select(Ruta, origen.nombre.label("origen"), destino.nombre.label("destino"))
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .order_by(Ruta.id_ruta)
    )
    if solo_activas:
        stmt = stmt.where(Ruta.estado == EstadoGeneral.ACTIVO)
    result = await session.execute(stmt)
    return list(result.all())


async def list_buses(session: AsyncSession) -> list[Bus]:
    result = await session.execute(select(Bus).order_by(Bus.placa))
    return list(result.scalars().all())


async def list_conductores(session: AsyncSession) -> list[Conductor]:
    result = await session.execute(select(Conductor).order_by(Conductor.nombre))
    return list(result.scalars().all())


def _subconsulta_ocupadas(now: datetime):
    """Sillas ocupadas por reserva vigente o tiquete vendido, sin duplicados."""

    reservas = select(ReservaSilla.id_silla.label("id_silla")).where(
        ReservaSilla.id_viaje == Viaje.id_viaje,
        ReservaSilla.estado.in_(
            [EstadoReserva.ACTIVA.value, EstadoReserva.CONFIRMADA.value]
        ),
        ReservaSilla.fecha_hora_expiracion > now,
    )
    tiquetes = select(Tiquete.id_silla.label("id_silla")).where(
        Tiquete.id_viaje == Viaje.id_viaje,
        Tiquete.estado == EstadoTiquete.VENDIDO,
    )
    return union(reservas, tiquetes).subquery()


async def list_viajes(
    session: AsyncSession,
    origen: str | None = None,
    destino: str | None = None,
    fecha: date | None = None,
    solo_programados: bool = True,
) -> list[tuple]:
    now = utc_now()
    ocupadas = _subconsulta_ocupadas(now)
    ocupadas_count = select(func.count()).select_from(ocupadas).scalar_subquery()

    origen_ciudad = aliased(Ciudad)
    destino_ciudad = aliased(Ciudad)
    stmt = (
        select(
            Viaje,
            Ruta,
            Bus,
            Conductor,
            origen_ciudad.nombre.label("origen"),
            destino_ciudad.nombre.label("destino"),
            (Bus.capacidad - ocupadas_count).label("disponibles"),
        )
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(Conductor, Viaje.id_conductor == Conductor.id_conductor)
        .join(origen_ciudad, Ruta.id_origen == origen_ciudad.id_ciudad)
        .join(destino_ciudad, Ruta.id_destino == destino_ciudad.id_ciudad)
        .order_by(Viaje.fecha_hora_salida)
    )
    if origen:
        stmt = stmt.where(func.lower(origen_ciudad.nombre) == origen.strip().lower())
    if destino:
        stmt = stmt.where(func.lower(destino_ciudad.nombre) == destino.strip().lower())
    if fecha is not None:
        tz = app_timezone()
        start = datetime.combine(fecha, time.min, tzinfo=tz)
        end = datetime.combine(fecha, time.max, tzinfo=tz)
        stmt = stmt.where(
            Viaje.fecha_hora_salida >= start,
            Viaje.fecha_hora_salida <= end,
        )
    elif solo_programados:
        stmt = stmt.where(Viaje.fecha_hora_salida >= now)
    if solo_programados:
        stmt = stmt.where(Viaje.estado == "PROGRAMADO")
    result = await session.execute(stmt)
    return list(result.all())


async def get_viaje(session: AsyncSession, viaje_id: int) -> Viaje | None:
    result = await session.execute(
        select(Viaje)
        .where(Viaje.id_viaje == viaje_id)
        .options(
            joinedload(Viaje.ruta),
            joinedload(Viaje.bus),
            joinedload(Viaje.conductor),
        )
    )
    return result.scalar_one_or_none()


async def get_viaje_completo(
    session: AsyncSession, viaje_id: int
) -> tuple[Viaje, Ruta, Bus, Conductor, str, str] | None:
    origen_ciudad = aliased(Ciudad)
    destino_ciudad = aliased(Ciudad)
    stmt = (
        select(
            Viaje,
            Ruta,
            Bus,
            Conductor,
            origen_ciudad.nombre.label("origen"),
            destino_ciudad.nombre.label("destino"),
        )
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(Conductor, Viaje.id_conductor == Conductor.id_conductor)
        .join(origen_ciudad, Ruta.id_origen == origen_ciudad.id_ciudad)
        .join(destino_ciudad, Ruta.id_destino == destino_ciudad.id_ciudad)
        .where(Viaje.id_viaje == viaje_id)
    )
    result = await session.execute(stmt)
    return result.first()


async def count_disponibles(session: AsyncSession, viaje_id: int) -> int:
    now = utc_now()
    ocupadas = _subconsulta_ocupadas(now)
    ocupadas_count = select(func.count()).select_from(ocupadas).scalar_subquery()
    result = await session.execute(
        select(Bus.capacidad - ocupadas_count)
        .join(Viaje, Viaje.id_bus == Bus.id_bus)
        .where(Viaje.id_viaje == viaje_id)
    )
    return int(result.scalar_one())


async def get_sillas_mapa(
    session: AsyncSession, viaje_id: int, bus_id: int
) -> list[tuple]:
    now = utc_now()
    stmt = (
        select(
            SillaBus.id_silla,
            SillaBus.numero,
            SillaBus.ubicacion,
            SillaBus.estado,
            ReservaSilla.id_reserva,
            Tiquete.id_tiquete,
        )
        .select_from(SillaBus)
        .outerjoin(
            ReservaSilla,
            and_(
                ReservaSilla.id_silla == SillaBus.id_silla,
                ReservaSilla.id_viaje == viaje_id,
                ReservaSilla.estado.in_(
                    [EstadoReserva.ACTIVA.value, EstadoReserva.CONFIRMADA.value]
                ),
                ReservaSilla.fecha_hora_expiracion > now,
            ),
        )
        .outerjoin(
            Tiquete,
            and_(
                Tiquete.id_silla == SillaBus.id_silla,
                Tiquete.id_viaje == viaje_id,
                Tiquete.estado == EstadoTiquete.VENDIDO,
            ),
        )
        .where(SillaBus.id_bus == bus_id)
        .order_by(SillaBus.numero)
    )
    result = await session.execute(stmt)
    return list(result.all())


async def get_sillas_por_ids(
    session: AsyncSession, bus_id: int, ids: list[int]
) -> list[SillaBus]:
    result = await session.execute(
        select(SillaBus).where(SillaBus.id_bus == bus_id, SillaBus.id_silla.in_(ids))
    )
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
