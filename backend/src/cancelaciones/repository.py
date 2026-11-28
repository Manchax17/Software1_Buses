"""Acceso a datos de cancelaciones.

Responsable: Jefferson. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones.models import Cancelacion
from compartido.exceptions import PendingFeatureError
from pagos.models import Pago
from ventas.models import ReservaSilla

_PENDING_DETAIL = "Funcionalidad pendiente: cancelaciones."


async def get_cancelacion(
    session: AsyncSession, tiquete_id: int
) -> Cancelacion | None:
    """TODO: Buscar si existe una cancelación para el tiquete."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_pago_compra(session: AsyncSession, compra_id: int) -> Pago | None:
    """TODO: Consultar el pago asociado a la compra que se va a reembolsar."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_reserva_confirmada(
    session: AsyncSession, viaje_id: int, silla_id: int
) -> ReservaSilla | None:
    """TODO: Consultar la reserva confirmada del par viaje/silla para poder liberarla."""
    raise PendingFeatureError(_PENDING_DETAIL)
