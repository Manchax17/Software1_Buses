"""Reglas de negocio de usuarios.

Responsable: Juan Sebastián. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.exceptions import PendingFeatureError
from usuarios import repository  # noqa: F401 - registra los modelos del módulo
from usuarios.models import Usuario
from usuarios.schemas import RecuperarRequest, RestablecerRequest, UsuarioCreate

RECOVERY_TOKEN_MINUTES = 30

_PENDING_DETAIL = "Funcionalidad pendiente: usuarios."


async def register_user(session: AsyncSession, data: UsuarioCreate) -> Usuario:
    """TODO: Normalizar el correo, comprobar duplicados y guardar la contraseña hasheada."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def authenticate(
    session: AsyncSession, correo: str, password: str
) -> tuple[str, Usuario]:
    """
    TODO: Validar contraseña y estado de la cuenta antes de emitir
    el JWT con los helpers compartidos.
    """
    raise PendingFeatureError(_PENDING_DETAIL)


async def request_password_recovery(
    session: AsyncSession, data: RecuperarRequest
) -> str | None:
    """
    TODO: Mantener respuesta indistinguible; invalidar tokens previos
    y guardar un hash con caducidad.
    """
    raise PendingFeatureError(_PENDING_DETAIL)


async def reset_password(session: AsyncSession, data: RestablecerRequest) -> None:
    """
    TODO: Validar y consumir el token de un solo uso al actualizar
    la contraseña en la misma transacción.
    """
    raise PendingFeatureError(_PENDING_DETAIL)
