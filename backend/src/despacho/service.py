"""Reglas de negocio de despacho.

Responsable: Erwin. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import HTTPException

from despacho.schemas import ManifiestoOut, PasajeroManifiesto

from compartido.enums import EstadoViaje
from compartido.exceptions import PendingFeatureError
from despacho import repository  # noqa: F401 - registra los modelos del módulo
from despacho.models import Bus, Ciudad, Conductor, Viaje
from despacho.schemas import (
    BusCreate,
    BusOut,
    CiudadCreate,
    CiudadOut,
    ConductorCreate,
    ConductorOut,
    RutaCreate,
    RutaOut,
    ViajeCreate,
    ViajeDetalleOut,
    ViajeOut,
)

_PENDING_DETAIL = "Funcionalidad pendiente: despacho."



async def listar_ciudades(
    session: AsyncSession, solo_activas: bool = False
) -> list[CiudadOut]:
    """Listar ciudades ordenadas por nombre."""
    ciudades = await repository.list_ciudades(session)
    return [CiudadOut.model_validate(ciudad) for ciudad in ciudades]


async def listar_rutas(
    session: AsyncSession, solo_activas: bool = False
) -> list[RutaOut]:
    """Listar rutas con sus nombres de origen y destino."""
    rutas = await repository.list_rutas(session, solo_activas)

    return [
        RutaOut(
            id_ruta=ruta.id_ruta,
            id_origen=ruta.id_origen,
            id_destino=ruta.id_destino,
            origen=origen,
            destino=destino,
            distancia_km=ruta.distancia_km,
            duracion_estimada_min=ruta.duracion_estimada_min,
            tarifa_base=ruta.tarifa_base,
            estado=ruta.estado,
        )
        for ruta, origen, destino in rutas
    ]


async def listar_buses(session: AsyncSession) -> list[BusOut]:
    """Listar buses ordenados por placa."""
    buses = await repository.list_buses(session)
    return [BusOut.model_validate(bus) for bus in buses]


async def listar_conductores(
    session: AsyncSession,
) -> list[ConductorOut]:
    """Listar conductores ordenados por nombre."""
    conductores = await repository.list_conductores(session)
    return [
        ConductorOut.model_validate(conductor)
        for conductor in conductores
    ]



async def buscar_viajes(
    session: AsyncSession,
    origen: str | None = None,
    destino: str | None = None,
    fecha=None,
) -> list[ViajeOut]:
    """Buscar viajes programados con disponibilidad."""

    viajes = await repository.list_viajes(
        session,
        origen=origen,
        destino=destino,
        fecha=fecha,
        solo_programados=True,
    )

    return [
        ViajeOut(
            id_viaje=viaje.id_viaje,
            id_ruta=ruta.id_ruta,
            origen=nombre_origen,
            destino=nombre_destino,
            fecha_hora_salida=viaje.fecha_hora_salida,
            fecha_hora_llegada=viaje.fecha_hora_llegada,
            estado=viaje.estado,
            id_bus=bus.id_bus,
            placa_bus=bus.placa,
            capacidad_bus=bus.capacidad,
            id_conductor=conductor.id_conductor,
            nombre_conductor=conductor.nombre,
            sillas_disponibles=sillas_disponibles,
        )
        for (
            viaje,
            ruta,
            bus,
            conductor,
            nombre_origen,
            nombre_destino,
            sillas_disponibles,
        ) in viajes
    ]


async def listar_viajes_admin(
    session: AsyncSession,
) -> list[ViajeOut]:
    """Listar todos los viajes para administración."""

    viajes = await repository.list_viajes(
        session,
        solo_programados=False,
    )

    return [
        ViajeOut(
            id_viaje=viaje.id_viaje,
            id_ruta=ruta.id_ruta,
            origen=nombre_origen,
            destino=nombre_destino,
            fecha_hora_salida=viaje.fecha_hora_salida,
            fecha_hora_llegada=viaje.fecha_hora_llegada,
            estado=viaje.estado,
            id_bus=bus.id_bus,
            placa_bus=bus.placa,
            capacidad_bus=bus.capacidad,
            id_conductor=conductor.id_conductor,
            nombre_conductor=conductor.nombre,
            sillas_disponibles=sillas_disponibles,
        )
        for (
            viaje,
            ruta,
            bus,
            conductor,
            nombre_origen,
            nombre_destino,
            sillas_disponibles,
        ) in viajes
    ]


async def obtener_viaje(session: AsyncSession, viaje_id: int) -> ViajeDetalleOut:
    """TODO: Armar el detalle y mapa de sillas con disponibilidad según reservas y tiquetes."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def crear_ciudad(session: AsyncSession, data: CiudadCreate) -> Ciudad:
    """TODO: Persistir una ciudad y traducir duplicados de nombre."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def crear_ruta(session: AsyncSession, data: RutaCreate) -> dict:
    """TODO: Validar ambas ciudades antes de guardar una ruta única por par origen/destino."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def crear_bus(session: AsyncSession, data: BusCreate) -> Bus:
    """TODO: Guardar el bus y sus sillas habilitadas en la misma transacción."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def crear_conductor(session: AsyncSession, data: ConductorCreate) -> Conductor:
    """TODO: Guardar un conductor activo y traducir duplicados de documento."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def crear_viaje(session: AsyncSession, data: ViajeCreate) -> Viaje:
    """TODO: Validar ruta, bus y conductor; normalizar horarios y rechazar cruces. La tarifa pertenece a la ruta."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def cambiar_estado_viaje(
    session: AsyncSession, viaje_id: int, estado: EstadoViaje
) -> Viaje:
    """TODO: Impedir reprogramaciones de viajes iniciados y rechazar cruces de horario."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def obtener_manifiesto(session: AsyncSession, viaje_id: int) -> ManifiestoOut:
    """
    Consulta el manifiesto de un viaje.
    Operación exclusivamente de lectura.
    """
    datos = await repository.get_manifiesto_viaje(session, viaje_id)

    if datos is None:
        raise HTTPException(
            status_code=404,
            detail="El viaje no existe.",
        )

    pasajeros = [
        PasajeroManifiesto(
            silla=pasajero.silla,
            nombre=pasajero.nombre,
            documento=f"****{pasajero.documento[-4:]}",
            codigo_tiquete=pasajero.codigo_tiquete,
            estado=pasajero.estado,
        )
        for pasajero in datos.pasajeros
    ]

    vendidos = len(pasajeros)
    capacidad = datos.capacidad

    if capacidad > 0:
        ocupacion = round((vendidos / capacidad) * 100, 2)
        inconsistencia = None
    else:
        ocupacion = None
        inconsistencia = "El bus tiene capacidad cero; no se puede calcular la ocupación."

    return ManifiestoOut(
        id_viaje=datos.id_viaje,
        origen=datos.origen,
        destino=datos.destino,
        fecha_hora_salida=datos.fecha_hora_salida,
        fecha_hora_llegada=datos.fecha_hora_llegada,
        estado=datos.estado,
        id_bus=datos.id_bus,
        placa_bus=datos.placa_bus,
        capacidad=capacidad,
        id_conductor=datos.id_conductor,
        nombre_conductor=datos.nombre_conductor,
        vendidos=vendidos,
        ocupacion=ocupacion,
        inconsistencia=inconsistencia,
        pasajeros=pasajeros,
    )

