"""Acceso a datos de pagos.

Responsable: Jefferson. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.exceptions import PendingFeatureError
from pagos.models import Pago
from ventas.models import Compra

_PENDING_DETAIL = "Funcionalidad pendiente: pagos."


async def get_compra_con_reservas(
    session: AsyncSession, compra_id: int
) -> Compra | None:
    """TODO: Cargar la compra por ID junto con sus reservas y pasajeros."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_pago_por_compra(session: AsyncSession, compra_id: int) -> Pago | None:
    """TODO: Consultar el pago único de la compra e incluir sus transacciones."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_pago(session: AsyncSession, pago_id: int) -> Pago | None:
    """TODO: Consultar el pago por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)
