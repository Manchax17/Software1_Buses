"""Reglas de negocio de despacho.

Responsable: Erwin. Completar los TODO sin cambiar los contratos públicos.
"""

from datetime import datetime, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.enums import EstadoBus, EstadoGeneral, EstadoSilla, EstadoViaje
from compartido.exceptions import ConflictError, DomainError, NotFoundError
from despacho import repository
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from despacho.schemas import (
    BusCreate,
    CiudadCreate,
    ConductorCreate,
    RutaCreate,
    SillaMapaOut,
    ViajeCreate,
    ViajeDetalleOut,
    ViajeOut,
)


def _to_viaje_out(
    viaje: Viaje,
    ruta,
    bus: Bus,
    conductor: Conductor,
    origen: str,
    destino: str,
    disponibles: int,
) -> ViajeOut:
    return ViajeOut(
        id_viaje=viaje.id_viaje,
        id_ruta=ruta.id_ruta,
        origen=origen,
        destino=destino,
        fecha_hora_salida=viaje.fecha_hora_salida,
        fecha_hora_llegada=viaje.fecha_hora_llegada,
        estado=viaje.estado,
        id_bus=bus.id_bus,
        placa_bus=bus.placa,
        capacidad_bus=bus.capacidad,
        id_conductor=conductor.id_conductor,
        nombre_conductor=conductor.nombre,
        sillas_disponibles=int(disponibles),
    )


def _normalizar_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def _validar_cruces(
    session: AsyncSession,
    id_bus: int,
    id_conductor: int,
    salida: datetime,
    llegada: datetime,
    excluir_viaje_id: int | None = None,
) -> None:
    stmt = select(Viaje).where(
        Viaje.estado.in_([EstadoViaje.PROGRAMADO, EstadoViaje.EN_CURSO]),
        or_(Viaje.id_bus == id_bus, Viaje.id_conductor == id_conductor),
        and_(
            Viaje.fecha_hora_salida < llegada,
            Viaje.fecha_hora_llegada > salida,
        ),
    )
    if excluir_viaje_id is not None:
        stmt = stmt.where(Viaje.id_viaje != excluir_viaje_id)

    result = await session.execute(stmt)
    if result.scalars().first() is not None:
        raise ConflictError(
            "El bus o el conductor ya tiene un viaje programado en ese horario."
        )


async def listar_ciudades(session: AsyncSession, solo_activas: bool = False):
    return await repository.list_ciudades(session, solo_activas=solo_activas)


async def listar_rutas(session: AsyncSession, solo_activas: bool = False):
    rows = await repository.list_rutas(session, solo_activas=solo_activas)
    return [
        {
            "id_ruta": ruta.id_ruta,
            "id_origen": ruta.id_origen,
            "id_destino": ruta.id_destino,
            "origen": origen,
            "destino": destino,
            "distancia_km": ruta.distancia_km,
            "duracion_estimada_min": ruta.duracion_estimada_min,
            "tarifa_base": ruta.tarifa_base,
            "estado": ruta.estado,
        }
        for ruta, origen, destino in rows
    ]


async def listar_buses(session: AsyncSession):
    return await repository.list_buses(session)


async def listar_conductores(session: AsyncSession):
    return await repository.list_conductores(session)


async def buscar_viajes(
    session: AsyncSession,
    origen: str | None = None,
    destino: str | None = None,
    fecha=None,
) -> list[ViajeOut]:
    rows = await repository.list_viajes(
        session,
        origen=origen,
        destino=destino,
        fecha=fecha,
        solo_programados=True,
    )
    return [_to_viaje_out(*row) for row in rows]


async def listar_viajes_admin(session: AsyncSession) -> list[ViajeOut]:
    rows = await repository.list_viajes(session, solo_programados=False)
    return [_to_viaje_out(*row) for row in rows]


async def obtener_viaje(session: AsyncSession, viaje_id: int) -> ViajeDetalleOut:
    completo = await repository.get_viaje_completo(session, viaje_id)
    if completo is None:
        raise NotFoundError("Viaje no encontrado.")

    viaje, ruta, bus, conductor, origen, destino = completo
    sillas_rows = await repository.get_sillas_mapa(session, viaje_id, bus.id_bus)

    sillas_mapa: list[SillaMapaOut] = []
    disponibles = 0
    for silla, reservada, vendida in sillas_rows:
        if silla.estado == EstadoSilla.INHABILITADA:
            estado_mapa = "INHABILITADA"
        elif vendida:
            estado_mapa = "OCUPADA"
        elif reservada:
            estado_mapa = "RESERVADA"
        else:
            estado_mapa = "LIBRE"
            disponibles += 1

        sillas_mapa.append(
            SillaMapaOut(id_silla=silla.id_silla, numero=silla.numero, estado=estado_mapa)
        )

    base = _to_viaje_out(viaje, ruta, bus, conductor, origen, destino, disponibles)
    return ViajeDetalleOut(**base.model_dump(), sillas=sillas_mapa)


async def crear_ciudad(session: AsyncSession, data: CiudadCreate) -> Ciudad:
    ciudad = Ciudad(nombre=data.nombre.strip())
    try:
        await repository.add(session, ciudad)
        await session.commit()
        return ciudad
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe una ciudad con ese nombre.") from exc


async def crear_ruta(session: AsyncSession, data: RutaCreate) -> dict:
    origen = await repository.get_ciudad(session, data.id_origen)
    if origen is None:
        raise NotFoundError("Ciudad de origen no encontrada.")
    destino = await repository.get_ciudad(session, data.id_destino)
    if destino is None:
        raise NotFoundError("Ciudad de destino no encontrada.")

    ruta = Ruta(
        id_origen=data.id_origen,
        id_destino=data.id_destino,
        distancia_km=data.distancia_km,
        duracion_estimada_min=data.duracion_estimada_min,
        tarifa_base=data.tarifa_base,
        estado=EstadoGeneral.ACTIVO,
    )
    try:
        await repository.add(session, ruta)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe una ruta con ese origen y destino.") from exc

    return {
        "id_ruta": ruta.id_ruta,
        "id_origen": ruta.id_origen,
        "id_destino": ruta.id_destino,
        "origen": origen.nombre,
        "destino": destino.nombre,
        "distancia_km": ruta.distancia_km,
        "duracion_estimada_min": ruta.duracion_estimada_min,
        "tarifa_base": ruta.tarifa_base,
        "estado": ruta.estado,
    }


async def crear_bus(session: AsyncSession, data: BusCreate) -> Bus:
    bus = Bus(
        placa=data.placa.strip().upper(),
        capacidad=data.capacidad,
        estado=EstadoBus.ACTIVO,
    )
    try:
        await repository.add(session, bus)
        if data.crear_sillas:
            for numero in range(1, data.capacidad + 1):
                silla = SillaBus(
                    id_bus=bus.id_bus,
                    numero=str(numero),
                    estado=EstadoSilla.HABILITADA,
                )
                session.add(silla)
        await session.commit()
        return bus
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe un bus con esa placa.") from exc


async def crear_conductor(session: AsyncSession, data: ConductorCreate) -> Conductor:
    conductor = Conductor(
        documento=data.documento.strip(),
        nombre=data.nombre.strip(),
        licencia=data.licencia.strip(),
        estado=EstadoGeneral.ACTIVO,
    )
    try:
        await repository.add(session, conductor)
        await session.commit()
        return conductor
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe un conductor con ese documento.") from exc


async def crear_viaje(session: AsyncSession, data: ViajeCreate) -> Viaje:
    ruta = await repository.get_ruta(session, data.id_ruta)
    if ruta is None:
        raise NotFoundError("Ruta no encontrada.")
    if ruta.estado != EstadoGeneral.ACTIVO:
        raise DomainError("La ruta debe estar activa.")

    bus = await repository.get_bus(session, data.id_bus)
    if bus is None:
        raise NotFoundError("Bus no encontrado.")
    if bus.estado != EstadoBus.ACTIVO:
        raise DomainError("El bus debe estar activo.")

    conductor = await repository.get_conductor(session, data.id_conductor)
    if conductor is None:
        raise NotFoundError("Conductor no encontrado.")
    if conductor.estado != EstadoGeneral.ACTIVO:
        raise DomainError("El conductor debe estar activo.")

    salida = _normalizar_dt(data.fecha_hora_salida)
    llegada = _normalizar_dt(data.fecha_hora_llegada)
    if llegada <= salida:
        raise DomainError("La llegada debe ser posterior a la salida.")

    await _validar_cruces(session, bus.id_bus, conductor.id_conductor, salida, llegada)

    viaje = Viaje(
        id_ruta=ruta.id_ruta,
        id_bus=bus.id_bus,
        id_conductor=conductor.id_conductor,
        fecha_hora_salida=salida,
        fecha_hora_llegada=llegada,
        estado=EstadoViaje.PROGRAMADO,
    )
    await repository.add(session, viaje)
    await session.commit()
    return viaje


async def cambiar_estado_viaje(
    session: AsyncSession, viaje_id: int, estado: EstadoViaje
) -> Viaje:
    viaje = await repository.get_viaje(session, viaje_id)
    if viaje is None:
        raise NotFoundError("Viaje no encontrado.")

    if estado == EstadoViaje.PROGRAMADO and viaje.estado in (
        EstadoViaje.EN_CURSO,
        EstadoViaje.FINALIZADO,
    ):
        raise DomainError("No se puede reprogramar un viaje iniciado o finalizado.")

    if estado in (EstadoViaje.PROGRAMADO, EstadoViaje.EN_CURSO):
        await _validar_cruces(
            session,
            viaje.id_bus,
            viaje.id_conductor,
            viaje.fecha_hora_salida,
            viaje.fecha_hora_llegada,
            excluir_viaje_id=viaje.id_viaje,
        )

    viaje.estado = estado
    await session.commit()
    return viaje
