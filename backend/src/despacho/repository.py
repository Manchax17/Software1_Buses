"""Acceso a datos de despacho.

Responsable: Erwin. Completar los TODO sin cambiar los contratos públicos.
"""


from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import BigInteger, and_, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from sqlalchemy import (
    BigInteger,
    and_,
    case,
    cast,
    exists,
    func,
    or_,
    select,
)

from compartido import utils
from compartido.enums import EstadoGeneral, EstadoTiquete, EstadoViaje
from compartido.exceptions import PendingFeatureError
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from ventas.models import Pasajero, Tiquete, ReservaSilla

from compartido.enums import (
    EstadoGeneral,
    EstadoReserva,
    EstadoSilla,
    EstadoTiquete,
    EstadoViaje,
)






_PENDING_DETAIL = "Funcionalidad pendiente: despacho."



async def list_ciudades(
    session: AsyncSession, solo_activas: bool = False
) -> list[Ciudad]:
    stmt = select(Ciudad).order_by(Ciudad.nombre.asc())
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_ciudad(
    session: AsyncSession, ciudad_id: int
) -> Ciudad | None:
    stmt = select(Ciudad).where(Ciudad.id_ciudad == ciudad_id)
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def list_rutas(
    session: AsyncSession, solo_activas: bool = False
) -> list[tuple]:
    origen = aliased(Ciudad)
    destino = aliased(Ciudad)

    stmt = (
        select(
            Ruta,
            origen.nombre.label("origen"),
            destino.nombre.label("destino"),
        )
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
    )

    if solo_activas:
        stmt = stmt.where(Ruta.estado == EstadoGeneral.ACTIVO)

    stmt = stmt.order_by(origen.nombre.asc(), destino.nombre.asc())

    result = await session.execute(stmt)
    return list(result.all())


async def list_buses(session: AsyncSession) -> list[Bus]:
    stmt = select(Bus).order_by(Bus.placa.asc())
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def list_conductores(
    session: AsyncSession
) -> list[Conductor]:
    stmt = select(Conductor).order_by(Conductor.nombre.asc())
    result = await session.execute(stmt)
    return list(result.scalars().all())



async def list_viajes(
    session: AsyncSession,
    origen: str | None = None,
    destino: str | None = None,
    fecha: date | None = None,
    solo_programados: bool = True,
) -> list[tuple]:
    """Consultar viajes con datos relacionados y sillas disponibles."""

    ciudad_origen = aliased(Ciudad)
    ciudad_destino = aliased(Ciudad)

    tiquete_vendido = (
        select(Tiquete.id_tiquete)
        .where(
            Tiquete.id_viaje == Viaje.id_viaje,
            Tiquete.id_silla == SillaBus.id_silla,
            Tiquete.estado == EstadoTiquete.VENDIDO,
        )
        .correlate(Viaje, SillaBus)
        .exists()
    )

    reserva_bloqueante = (
        select(ReservaSilla.id_reserva)
        .where(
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
        .correlate(Viaje, SillaBus)
        .exists()
    )

    disponibles = (
        select(func.count(SillaBus.id_silla))
        .where(
            SillaBus.id_bus == Viaje.id_bus,
            SillaBus.estado == EstadoSilla.HABILITADA,
            ~tiquete_vendido,
            ~reserva_bloqueante,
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
            ciudad_origen.nombre.label("origen"),
            ciudad_destino.nombre.label("destino"),
            disponibles.label("sillas_disponibles"),
        )
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(Conductor, Viaje.id_conductor == Conductor.id_conductor)
        .join(ciudad_origen, Ruta.id_origen == ciudad_origen.id_ciudad)
        .join(ciudad_destino, Ruta.id_destino == ciudad_destino.id_ciudad)
    )

    if solo_programados:
        stmt = stmt.where(Viaje.estado == EstadoViaje.PROGRAMADO)

    if origen:
        stmt = stmt.where(ciudad_origen.nombre.ilike(f"%{origen.strip()}%"))

    if destino:
        stmt = stmt.where(ciudad_destino.nombre.ilike(f"%{destino.strip()}%"))

    if fecha:
        stmt = stmt.where(func.date(Viaje.fecha_hora_salida) == fecha)

    stmt = stmt.order_by(Viaje.fecha_hora_salida.asc())

    result = await session.execute(stmt)
    return list(result.all())


async def get_viaje(session: AsyncSession, viaje_id: int) -> Viaje | None:
    """TODO: Consultar el viaje por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_viaje_completo(
    session: AsyncSession, viaje_id: int
) -> tuple[Viaje, Ruta, Bus, Conductor, str, str] | None:
    """TODO: Cargar el viaje con ruta, bus, conductor y nombres de ambas ciudades."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def count_disponibles(
    session: AsyncSession, viaje_id: int
) -> int:
    """Contar sillas habilitadas que no estén vendidas ni reservadas."""

    tiquete_vendido = (
        select(Tiquete.id_tiquete)
        .where(
            Tiquete.id_viaje == Viaje.id_viaje,
            Tiquete.id_silla == SillaBus.id_silla,
            Tiquete.estado == EstadoTiquete.VENDIDO,
        )
        .correlate(Viaje, SillaBus)
        .exists()
    )

    reserva_bloqueante = (
        select(ReservaSilla.id_reserva)
        .where(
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
        .correlate(Viaje, SillaBus)
        .exists()
    )

    stmt = (
        select(func.count(SillaBus.id_silla))
        .select_from(Viaje)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(SillaBus, SillaBus.id_bus == Bus.id_bus)
        .where(
            Viaje.id_viaje == viaje_id,
            SillaBus.estado == EstadoSilla.HABILITADA,
            ~tiquete_vendido,
            ~reserva_bloqueante,
        )
    )

    result = await session.execute(stmt)
    return int(result.scalar_one() or 0)


async def get_sillas_mapa(
    session: AsyncSession, viaje_id: int, bus_id: int
) -> list[tuple]:
    """TODO: Consultar todas las sillas del bus junto a su ocupación para el viaje."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_sillas_por_ids(
    session: AsyncSession, bus_id: int, ids: list[int]
) -> list[SillaBus]:
    """TODO: Consultar los IDs pedidos y limitar la selección a las sillas de ese bus."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_bus(session: AsyncSession, bus_id: int) -> Bus | None:
    """TODO: Consultar el bus por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_conductor(session: AsyncSession, conductor_id: int) -> Conductor | None:
    """TODO: Consultar el conductor por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_ruta(session: AsyncSession, ruta_id: int) -> Ruta | None:
    """TODO: Consultar la ruta por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def add(session: AsyncSession, entity):
    """TODO: Añadir la entidad y hacer flush sin confirmar la transacción."""
    raise PendingFeatureError(_PENDING_DETAIL)



@dataclass(frozen=True, slots=True)
class PasajeroManifiestoDatos:
    """Datos internos: el service DEBE enmascarar documento antes de responder."""

    silla: str
    nombre: str
    documento: str
    codigo_tiquete: str
    estado: EstadoTiquete


@dataclass(frozen=True, slots=True)
class ManifiestoDatos:
    """Una instantánea de lectura; autorización e indicadores pertenecen al service."""

    id_viaje: int
    origen: str
    destino: str
    fecha_hora_salida: datetime
    fecha_hora_llegada: datetime
    estado: EstadoViaje
    id_bus: int
    placa_bus: str
    capacidad: int
    id_conductor: int
    nombre_conductor: str
    pasajeros: tuple[PasajeroManifiestoDatos, ...]


async def get_manifiesto_viaje(
    session: AsyncSession, viaje_id: int
) -> ManifiestoDatos | None:
    """Obtener el viaje y sus tiquetes vendidos en una sola consulta."""

    origen, destino = aliased(Ciudad), aliased(Ciudad)

    numero = case(
        (SillaBus.numero.op("~")(r"^[0-9]+$"), cast(SillaBus.numero, BigInteger)),
        else_=None,
    )

    stmt = (
        select(
            Viaje.id_viaje,
            origen.nombre.label("origen"),
            destino.nombre.label("destino"),
            Viaje.fecha_hora_salida,
            Viaje.fecha_hora_llegada,
            Viaje.estado,
            Bus.id_bus,
            Bus.placa.label("placa_bus"),
            Bus.capacidad,
            Conductor.id_conductor,
            Conductor.nombre.label("nombre_conductor"),
            Tiquete.id_tiquete,
            SillaBus.numero.label("silla"),
            Pasajero.nombre.label("nombre"),
            Pasajero.documento,
            Tiquete.codigo_tiquete,
            Tiquete.estado.label("estado_tiquete"),
        )
        .select_from(Viaje)
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(Conductor, Viaje.id_conductor == Conductor.id_conductor)
        .outerjoin(
            Tiquete,
            and_(
                Tiquete.id_viaje == Viaje.id_viaje,
                Tiquete.estado == EstadoTiquete.VENDIDO,
            ),
        )
        .outerjoin(Pasajero, Tiquete.id_pasajero == Pasajero.id_pasajero)
        .outerjoin(SillaBus, Tiquete.id_silla == SillaBus.id_silla)
        .where(Viaje.id_viaje == viaje_id)
        .order_by(numero.asc().nulls_last(), SillaBus.numero, Tiquete.id_tiquete)
    )

    with session.no_autoflush:
        rows = (await session.execute(stmt)).mappings().all()

    if not rows:
        return None

    first = rows[0]

    return ManifiestoDatos(
        id_viaje=first["id_viaje"],
        origen=first["origen"],
        destino=first["destino"],
        fecha_hora_salida=first["fecha_hora_salida"],
        fecha_hora_llegada=first["fecha_hora_llegada"],
        estado=first["estado"],
        id_bus=first["id_bus"],
        placa_bus=first["placa_bus"],
        capacidad=first["capacidad"],
        id_conductor=first["id_conductor"],
        nombre_conductor=first["nombre_conductor"],
        pasajeros=tuple(
            PasajeroManifiestoDatos(
                silla=row["silla"],
                nombre=row["nombre"],
                documento=row["documento"],
                codigo_tiquete=row["codigo_tiquete"],
                estado=row["estado_tiquete"],
            )
            for row in rows
            if row["id_tiquete"] is not None
        ),
    )
