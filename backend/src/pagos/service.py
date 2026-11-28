"""Reglas de negocio de pagos.

Responsable: Jefferson. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.exceptions import PendingFeatureError
from pagos import repository  # noqa: F401 - registra los modelos del módulo
from pagos.schemas import PagoOut, PagoSimuladoRequest
from usuarios.models import Usuario

_PENDING_DETAIL = "Funcionalidad pendiente: pagos."


async def pagar_simulado(
    session: AsyncSession, user: Usuario, data: PagoSimuladoRequest
) -> PagoOut:
    """
    TODO: Validar titularidad y reservas vigentes; simular el pago
    y actualizar compra y sillas atómicamente.
    """
    raise PendingFeatureError(_PENDING_DETAIL)


async def obtener_pago(
    session: AsyncSession, compra_id: int, user: Usuario
) -> PagoOut:
    """
    TODO: Validar titularidad o rol de administrador y devolver
    el resultado de la última transacción.
    """
    raise PendingFeatureError(_PENDING_DETAIL)
