"""Reglas de negocio de cancelaciones.

Responsable: Jefferson. Completar los TODO sin cambiar los contratos públicos.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones import repository  # noqa: F401 - registra los modelos del módulo
from cancelaciones.schemas import CancelacionOut, CotizacionOut
from compartido.exceptions import PendingFeatureError
from usuarios.models import Usuario

CENTAVOS = Decimal("0.01")

_PENDING_DETAIL = "Funcionalidad pendiente: cancelaciones."


def calcular_reembolso(
    precio: Decimal, salida: datetime, ahora: datetime
) -> tuple[Decimal, Decimal, Decimal]:
    """TODO: Aplicar umbrales de más de 24 h, de 2 a 24 h y menos de 2 h; redondear al final."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def cotizar(
    session: AsyncSession, tiquete_id: int, user: Usuario
) -> CotizacionOut:
    """TODO: Validar titularidad y vigencia del tiquete; calcular el reembolso sin mutar datos."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def cancelar(
    session: AsyncSession, tiquete_id: int, user: Usuario
) -> CancelacionOut:
    """
    TODO: Impedir cancelaciones duplicadas, liberar la silla y
    registrar el reembolso en una transacción.
    """
    raise PendingFeatureError(_PENDING_DETAIL)
