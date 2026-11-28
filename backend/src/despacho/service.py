"""Reglas de negocio de despacho.

Responsable: Erwin. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.enums import EstadoViaje
from compartido.exceptions import PendingFeatureError
from despacho import repository  # noqa: F401 - registra los modelos del módulo
from despacho.models import Bus, Ciudad, Conductor, Viaje
from despacho.schemas import (
    BusCreate,
    CiudadCreate,
    ConductorCreate,
    RutaCreate,
    ViajeCreate,
    ViajeDetalleOut,
    ViajeOut,
)

_PENDING_DETAIL = "Funcionalidad pendiente: despacho."


async def listar_ciudades(session: AsyncSession, solo_activas: bool = False):
    """TODO: Listar ciudades por nombre; conservar la firma sin aplicar un filtro de estado."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def listar_rutas(session: AsyncSession, solo_activas: bool = False):
    """TODO: Aplicar el filtro de rutas activas y devolver los nombres de origen y destino."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def listar_buses(session: AsyncSession):
    """TODO: Listar el catálogo de buses ordenado por placa."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def listar_conductores(session: AsyncSession):
    """TODO: Listar el catálogo de conductores ordenado por nombre."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def buscar_viajes(
    session: AsyncSession,
    origen: str | None = None,
    destino: str | None = None,
    fecha=None,
) -> list[ViajeOut]:
    """TODO: Filtrar viajes programados por origen, destino y fecha local; incluir disponibilidad."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def listar_viajes_admin(session: AsyncSession) -> list[ViajeOut]:
    """TODO: Listar viajes de todos los estados con disponibilidad."""
    raise PendingFeatureError(_PENDING_DETAIL)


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
