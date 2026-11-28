"""Routers HTTP del subsistema de despacho."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import AdminUser
from compartido.database import get_session
from compartido.exceptions import PendingFeatureError
from despacho import service
from despacho.schemas import (
    BusCreate,
    BusOut,
    CiudadCreate,
    CiudadOut,
    ConductorCreate,
    ConductorOut,
    EstadoViajeUpdate,
    MunicipioOut,
    MunicipioQuery,
    RutaCreate,
    RutaOut,
    ViajeCreate,
    ViajeDetalleOut,
    ViajeOut,
)

router = APIRouter(tags=["despacho"])
admin_router = APIRouter(prefix="/admin", tags=["administración"])


@router.get("/ciudades", response_model=list[CiudadOut], summary="Listar ciudades")
async def ciudades(
    solo_activas: bool = Query(default=True),
    session: AsyncSession = Depends(get_session),
) -> list[CiudadOut]:
    rows = await service.listar_ciudades(session, solo_activas)
    return [CiudadOut.model_validate(row) for row in rows]


@router.get(
    "/v1/despacho/ciudades",
    response_model=list[MunicipioOut],
    responses={501: {"description": "Búsqueda de municipios pendiente"}},
    summary="Buscar municipios de Colombia",
    description="Filtra por nombre y departamento. El par lat/lon solicita orden por cercanía.",
)
async def municipios(_: Annotated[MunicipioQuery, Query()]) -> list[MunicipioOut]:
    raise PendingFeatureError("Funcionalidad pendiente: despacho.")


@router.get("/rutas", response_model=list[RutaOut], summary="Listar rutas")
async def rutas(
    solo_activas: bool = Query(default=True),
    session: AsyncSession = Depends(get_session),
) -> list[RutaOut]:
    rows = await service.listar_rutas(session, solo_activas)
    return [RutaOut(**row) for row in rows]


@router.get("/buses", response_model=list[BusOut], summary="Listar buses")
async def buses(session: AsyncSession = Depends(get_session)) -> list[BusOut]:
    rows = await service.listar_buses(session)
    return [BusOut.model_validate(row) for row in rows]


@router.get(
    "/conductores", response_model=list[ConductorOut], summary="Listar conductores"
)
async def conductores(session: AsyncSession = Depends(get_session)) -> list[ConductorOut]:
    rows = await service.listar_conductores(session)
    return [ConductorOut.model_validate(row) for row in rows]


@router.get("/viajes", response_model=list[ViajeOut], summary="Buscar viajes")
async def viajes(
    origen: str | None = Query(default=None, max_length=100),
    destino: str | None = Query(default=None, max_length=100),
    fecha: date | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[ViajeOut]:
    return await service.buscar_viajes(session, origen, destino, fecha)


@router.get(
    "/viajes/{viaje_id}",
    response_model=ViajeDetalleOut,
    summary="Detalle del viaje y mapa de sillas",
)
async def viaje_detalle(
    viaje_id: int, session: AsyncSession = Depends(get_session)
) -> ViajeDetalleOut:
    return await service.obtener_viaje(session, viaje_id)


@admin_router.get(
    "/viajes", response_model=list[ViajeOut], summary="Listar todos los viajes"
)
async def viajes_admin(
    _: AdminUser, session: AsyncSession = Depends(get_session)
) -> list[ViajeOut]:
    return await service.listar_viajes_admin(session)


@admin_router.post(
    "/ciudades",
    response_model=CiudadOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear ciudad",
)
async def crear_ciudad(
    data: CiudadCreate,
    _: AdminUser,
    session: AsyncSession = Depends(get_session),
) -> CiudadOut:
    ciudad = await service.crear_ciudad(session, data)
    return CiudadOut.model_validate(ciudad)


@admin_router.post(
    "/rutas",
    response_model=RutaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear ruta",
)
async def crear_ruta(
    data: RutaCreate,
    _: AdminUser,
    session: AsyncSession = Depends(get_session),
) -> RutaOut:
    ruta = await service.crear_ruta(session, data)
    return RutaOut(**ruta)


@admin_router.post(
    "/buses",
    response_model=BusOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear bus y sus sillas",
)
async def crear_bus(
    data: BusCreate,
    _: AdminUser,
    session: AsyncSession = Depends(get_session),
) -> BusOut:
    bus = await service.crear_bus(session, data)
    return BusOut.model_validate(bus)


@admin_router.post(
    "/conductores",
    response_model=ConductorOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear conductor",
)
async def crear_conductor(
    data: ConductorCreate,
    _: AdminUser,
    session: AsyncSession = Depends(get_session),
) -> ConductorOut:
    conductor = await service.crear_conductor(session, data)
    return ConductorOut.model_validate(conductor)


@admin_router.post(
    "/viajes",
    response_model=ViajeDetalleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Programar viaje",
)
async def crear_viaje(
    data: ViajeCreate,
    _: AdminUser,
    session: AsyncSession = Depends(get_session),
) -> ViajeDetalleOut:
    viaje = await service.crear_viaje(session, data)
    return await service.obtener_viaje(session, viaje.id_viaje)


@admin_router.patch(
    "/viajes/{viaje_id}/estado",
    response_model=ViajeOut,
    summary="Cambiar estado de un viaje",
)
async def cambiar_estado(
    viaje_id: int,
    data: EstadoViajeUpdate,
    _: AdminUser,
    session: AsyncSession = Depends(get_session),
) -> ViajeOut:
    await service.cambiar_estado_viaje(session, viaje_id, data.estado)
    detalle = await service.obtener_viaje(session, viaje_id)
    return ViajeOut(**detalle.model_dump(exclude={"sillas"}))
