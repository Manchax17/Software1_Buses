"""Acceso a datos de despacho.

Responsable: Erwin. Completar los TODO sin cambiar los contratos públicos.
"""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import BigInteger, and_, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from compartido import utils
from compartido.enums import EstadoGeneral, EstadoTiquete, EstadoViaje
from compartido.exceptions import PendingFeatureError
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from ventas.models import Pasajero, Tiquete
from ventas.repository import silla_disponible, sillas_mapa_stmt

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

    # Un solo corte para la salida y las reservas, incluso al repetir el conteo.
    referencia = utils.utc_now()
    disponibles_subq = (
        select(func.count(SillaBus.id_silla))
        .where(SillaBus.id_bus == Viaje.id_bus, silla_disponible(referencia))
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
        stmt = stmt.where(
            Viaje.estado == EstadoViaje.PROGRAMADO,
            Viaje.fecha_hora_salida > referencia,
            disponibles_subq > 0,
        )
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
    stmt = (
        select(func.count(SillaBus.id_silla))
        .join(Viaje, Viaje.id_bus == SillaBus.id_bus)
        .where(Viaje.id_viaje == viaje_id, silla_disponible(utils.utc_now()))
    )
    result = await session.execute(stmt)
    return int(result.scalar_one())


async def get_sillas_mapa(
    session: AsyncSession, viaje_id: int, bus_id: int
) -> list[tuple]:
    stmt = sillas_mapa_stmt(viaje_id, utils.utc_now()).where(SillaBus.id_bus == bus_id)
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
    """Obtener viaje vigente y una fila por tiquete VENDIDO en un solo SELECT.

    None distingue un viaje inexistente de uno sin ventas (pasajeros=()).
    No expira reservas, no bloquea filas, no hace flush/commit ni lazy loads.
    El servicio de Juan debe aplicar AdminUser, ocultar documentos y calcular
    vendidos/ocupacion desde pasajeros. No serializar este DTO directamente.
    """
    origen, destino = aliased(Ciudad), aliased(Ciudad)
    # Numeración natural para 1, 02, 10; admite también sillas alfanuméricas.
    numero = case(
        (SillaBus.numero.op("~")(r"^[0-9]+$"), cast(SillaBus.numero, BigInteger)),
        else_=None,
    )
    stmt = (
        select(
            Viaje.id_viaje, origen.nombre.label("origen"), destino.nombre.label("destino"),
            Viaje.fecha_hora_salida, Viaje.fecha_hora_llegada, Viaje.estado,
            Bus.id_bus, Bus.placa.label("placa_bus"), Bus.capacidad,
            Conductor.id_conductor, Conductor.nombre.label("nombre_conductor"),
            Tiquete.id_tiquete, SillaBus.numero.label("silla"),
            Pasajero.nombre.label("nombre"), Pasajero.documento,
            Tiquete.codigo_tiquete, Tiquete.estado.label("estado_tiquete"),
        )
        .select_from(Viaje)
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .join(Bus, Viaje.id_bus == Bus.id_bus)
        .join(Conductor, Viaje.id_conductor == Conductor.id_conductor)
        .outerjoin(Tiquete, and_(
            Tiquete.id_viaje == Viaje.id_viaje,
            Tiquete.estado == EstadoTiquete.VENDIDO,
        ))
        .outerjoin(Pasajero, Tiquete.id_pasajero == Pasajero.id_pasajero)
        .outerjoin(SillaBus, Tiquete.id_silla == SillaBus.id_silla)
        .where(Viaje.id_viaje == viaje_id)
        .order_by(numero.asc().nulls_last(), SillaBus.numero, Tiquete.id_tiquete)
    )
    # También protege contra autoflush si el llamador usa una sesión distinta
    # de la fábrica del proyecto: esta operación siempre es solo lectura.
    with session.no_autoflush:
        rows = (await session.execute(stmt)).mappings().all()
    if not rows:
        return None
    first = rows[0]
    return ManifiestoDatos(
        id_viaje=first["id_viaje"], origen=first["origen"], destino=first["destino"],
        fecha_hora_salida=first["fecha_hora_salida"], fecha_hora_llegada=first["fecha_hora_llegada"],
        estado=first["estado"], id_bus=first["id_bus"], placa_bus=first["placa_bus"],
        capacidad=first["capacidad"], id_conductor=first["id_conductor"],
        nombre_conductor=first["nombre_conductor"],
        pasajeros=tuple(PasajeroManifiestoDatos(
            silla=row["silla"], nombre=row["nombre"], documento=row["documento"],
            codigo_tiquete=row["codigo_tiquete"], estado=row["estado_tiquete"],
        ) for row in rows if row["id_tiquete"] is not None),
    )
