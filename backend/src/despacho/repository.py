"""Acceso a datos de despacho.

Responsable: Erwin. Completar los TODO sin cambiar los contratos públicos.
"""

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.exceptions import PendingFeatureError
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje

_PENDING_DETAIL = "Funcionalidad pendiente: despacho."


async def list_ciudades(
    session: AsyncSession, solo_activas: bool = False
) -> list[Ciudad]:
    """TODO: Consultar ciudades por nombre y filtrar por estado activo cuando se solicite."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_ciudad(session: AsyncSession, ciudad_id: int) -> Ciudad | None:
    """TODO: Consultar la ciudad por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def list_rutas(session: AsyncSession, solo_activas: bool = False) -> list[tuple]:
    """TODO: Consultar rutas con nombre de origen y destino y filtro opcional de estado."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def list_buses(session: AsyncSession) -> list[Bus]:
    """TODO: Consultar buses ordenados por placa."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def list_conductores(session: AsyncSession) -> list[Conductor]:
    """TODO: Consultar conductores ordenados por nombre."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def list_viajes(
    session: AsyncSession,
    origen: str | None = None,
    destino: str | None = None,
    fecha: date | None = None,
    solo_programados: bool = True,
) -> list[tuple]:
    """TODO: Unir ruta, bus y conductor, aplicar filtros y calcular la disponibilidad."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_viaje(session: AsyncSession, viaje_id: int) -> Viaje | None:
    """TODO: Consultar el viaje por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_viaje_completo(
    session: AsyncSession, viaje_id: int
) -> tuple[Viaje, Ruta, Bus, Conductor, str, str] | None:
    """TODO: Cargar el viaje con ruta, bus, conductor y nombres de ambas ciudades."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def count_disponibles(session: AsyncSession, viaje_id: int) -> int:
    """TODO: Contar sillas habilitadas excluyendo ocupaciones vigentes sin duplicarlas."""
    raise PendingFeatureError(_PENDING_DETAIL)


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
