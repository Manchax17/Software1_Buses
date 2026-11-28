"""Reglas de aplicación del subsistema de despacho."""

from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.enums import (
    EstadoBus,
    EstadoGeneral,
    EstadoSilla,
    EstadoViaje,
)
from compartido.exceptions import ConflictError, NotFoundError
from compartido.utils import app_timezone, utc_now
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


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=app_timezone())
    return value.astimezone(UTC)


def _viaje_out(row: tuple) -> ViajeOut:
    viaje, _ruta, bus, conductor, origen, destino, disponibles = row
    return ViajeOut(
        id_viaje=viaje.id_viaje,
        id_ruta=viaje.id_ruta,
        origen=origen,
        destino=destino,
        fecha_hora_salida=viaje.fecha_hora_salida,
        fecha_hora_llegada=viaje.fecha_hora_llegada,
        precio_pasaje=viaje.precio_pasaje,
        estado=viaje.estado,
        id_bus=bus.id_bus,
        placa_bus=bus.placa,
        capacidad_bus=bus.capacidad,
        id_conductor=conductor.id_conductor,
        nombre_conductor=conductor.nombre,
        sillas_disponibles=max(int(disponibles or 0), 0),
    )


async def listar_ciudades(session: AsyncSession, solo_activas: bool = False):
    return await repository.list_ciudades(session, solo_activas)


async def listar_rutas(session: AsyncSession, solo_activas: bool = False):
    rows = await repository.list_rutas(session, solo_activas)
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
        session, origen=origen, destino=destino, fecha=fecha, solo_programados=True
    )
    return [_viaje_out(row) for row in rows]


async def listar_viajes_admin(session: AsyncSession) -> list[ViajeOut]:
    rows = await repository.list_viajes(session, solo_programados=False)
    return [_viaje_out(row) for row in rows]


async def obtener_viaje(session: AsyncSession, viaje_id: int) -> ViajeDetalleOut:
    row = await repository.get_viaje_completo(session, viaje_id)
    if row is None:
        raise NotFoundError("El viaje no existe")
    viaje, _ruta, bus, conductor, origen, destino = row
    disponibles = await repository.count_disponibles(session, viaje_id)
    sillas_rows = await repository.get_sillas_mapa(session, viaje_id, bus.id_bus)
    sillas: list[SillaMapaOut] = []
    for silla_id, numero, ubicacion, estado_silla, id_reserva, id_tiquete in sillas_rows:
        if estado_silla == EstadoSilla.INHABILITADA:
            estado_mapa = "INHABILITADA"
        elif id_tiquete is not None:
            estado_mapa = "OCUPADA"
        elif id_reserva is not None:
            estado_mapa = "RESERVADA"
        else:
            estado_mapa = "LIBRE"
        sillas.append(
            SillaMapaOut(
                id_silla=silla_id,
                numero=numero,
                ubicacion=ubicacion,
                estado=estado_mapa,
            )
        )

    base = ViajeOut(
        id_viaje=viaje.id_viaje,
        id_ruta=viaje.id_ruta,
        origen=origen,
        destino=destino,
        fecha_hora_salida=viaje.fecha_hora_salida,
        fecha_hora_llegada=viaje.fecha_hora_llegada,
        precio_pasaje=viaje.precio_pasaje,
        estado=viaje.estado,
        id_bus=bus.id_bus,
        placa_bus=bus.placa,
        capacidad_bus=bus.capacidad,
        id_conductor=conductor.id_conductor,
        nombre_conductor=conductor.nombre,
        sillas_disponibles=max(disponibles, 0),
    )
    return ViajeDetalleOut(**base.model_dump(), sillas=sillas)


async def crear_ciudad(session: AsyncSession, data: CiudadCreate) -> Ciudad:
    ciudad = Ciudad(
        nombre=data.nombre.strip(),
        departamento=data.departamento.strip(),
        estado=EstadoGeneral.ACTIVO,
    )
    try:
        await repository.add(session, ciudad)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe una ciudad con ese nombre y departamento") from exc
    await session.refresh(ciudad)
    return ciudad


async def crear_ruta(session: AsyncSession, data: RutaCreate) -> dict:
    origen = await repository.get_ciudad(session, data.id_origen)
    destino = await repository.get_ciudad(session, data.id_destino)
    if origen is None or destino is None:
        raise NotFoundError("La ciudad de origen o destino no existe")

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
        raise ConflictError("Ya existe una ruta para ese par origen/destino") from exc
    await session.refresh(ruta)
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
        modelo=data.modelo,
        capacidad=data.capacidad,
        estado=EstadoBus.ACTIVO,
    )
    if data.crear_sillas:
        for numero in range(1, data.capacidad + 1):
            bus.sillas.append(
                SillaBus(
                    numero=f"{numero:02d}",
                    ubicacion="VENTANA" if numero % 2 == 1 else "PASILLO",
                    estado=EstadoSilla.HABILITADA,
                )
            )
    try:
        await repository.add(session, bus)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe un bus con esa placa") from exc
    await session.refresh(bus)
    return bus


async def crear_conductor(session: AsyncSession, data: ConductorCreate) -> Conductor:
    conductor = Conductor(
        documento=data.documento.strip(),
        nombre=data.nombre.strip(),
        licencia=data.licencia.strip(),
        telefono=data.telefono,
        estado=EstadoGeneral.ACTIVO,
    )
    try:
        await repository.add(session, conductor)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Ya existe un conductor con ese documento") from exc
    await session.refresh(conductor)
    return conductor


async def crear_viaje(session: AsyncSession, data: ViajeCreate) -> Viaje:
    ruta = await repository.get_ruta(session, data.id_ruta)
    bus = await repository.get_bus(session, data.id_bus)
    conductor = await repository.get_conductor(session, data.id_conductor)
    if ruta is None:
        raise NotFoundError("La ruta no existe")
    if bus is None:
        raise NotFoundError("El bus no existe")
    if conductor is None:
        raise NotFoundError("El conductor no existe")
    if bus.estado != EstadoBus.ACTIVO:
        raise ConflictError("El bus no está activo")
    if conductor.estado != EstadoGeneral.ACTIVO:
        raise ConflictError("El conductor no está activo")

    viaje = Viaje(
        id_ruta=data.id_ruta,
        id_bus=data.id_bus,
        id_conductor=data.id_conductor,
        fecha_hora_salida=_to_utc(data.fecha_hora_salida),
        fecha_hora_llegada=_to_utc(data.fecha_hora_llegada),
        precio_pasaje=data.precio_pasaje,
        estado=EstadoViaje.PROGRAMADO,
    )
    try:
        await repository.add(session, viaje)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        message = str(exc.orig)
        if "excl_viaje_cruce_bus" in message:
            raise ConflictError(
                "El bus ya tiene un viaje que se cruza en ese horario"
            ) from exc
        if "excl_viaje_cruce_conductor" in message:
            raise ConflictError(
                "El conductor ya tiene un viaje que se cruza en ese horario"
            ) from exc
        raise ConflictError("No fue posible programar el viaje") from exc
    await session.refresh(viaje)
    return viaje


async def cambiar_estado_viaje(
    session: AsyncSession, viaje_id: int, estado: EstadoViaje
) -> Viaje:
    viaje = await repository.get_viaje(session, viaje_id)
    if viaje is None:
        raise NotFoundError("El viaje no existe")
    if viaje.fecha_hora_salida < utc_now() and estado == EstadoViaje.PROGRAMADO:
        raise ConflictError("No se puede reprogramar un viaje que ya inició")
    viaje.estado = estado
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("El cambio de estado genera un cruce de horario") from exc
    await session.refresh(viaje)
    return viaje
