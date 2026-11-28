"""Reglas de negocio de ventas.

Responsable: Raúl Duván. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.exceptions import PendingFeatureError
from usuarios.models import Usuario
from ventas import repository  # noqa: F401 - registra los modelos del módulo
from ventas.schemas import CompraCreate, CompraOut, TiqueteOut

_PENDING_DETAIL = "Funcionalidad pendiente: ventas."


async def crear_compra(
    session: AsyncSession, user: Usuario, data: CompraCreate
) -> CompraOut:
    """TODO: Validar viaje, pasajeros y sillas; reservar sin sobreventa en una transacción."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def obtener_compra(
    session: AsyncSession, compra_id: int, user: Usuario
) -> CompraOut:
    """TODO: Verificar el propietario o rol de administrador y mostrar las reservas de la compra."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def mis_tiquetes(session: AsyncSession, user: Usuario) -> list[TiqueteOut]:
    """TODO: Devolver los tiquetes del usuario con asiento, viaje e información de cancelación."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def expire_reservations(session: AsyncSession | None = None) -> int:
    """
    TODO: Expirar reservas vencidas y compras sin reservas vigentes;
    coordinar la reactivación del job.
    """
    raise PendingFeatureError(_PENDING_DETAIL)
