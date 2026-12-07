"""Dependencias de autenticación y autorización por rol."""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.database import get_session
from compartido.enums import EstadoGeneral, RolUsuario
from compartido.exceptions import AuthenticationError, PermissionError
from compartido.security import decode_access_token
from usuarios.models import Sesion, Usuario

bearer_scheme = HTTPBearer(auto_error=False)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_token_payload(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> dict[str, Any]:
    """Decodifica y valida firma y expiración del JWT."""
    if credentials is None:
        raise AuthenticationError("Se requiere iniciar sesión")
    return decode_access_token(credentials.credentials)


TokenPayload = Annotated[dict[str, Any], Depends(get_token_payload)]


async def get_current_user(payload: TokenPayload, session: SessionDep) -> Usuario:
    subject = payload.get("sub")
    try:
        user_id = int(subject)
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Token inválido o vencido") from exc

    # Sesión persistente: los tokens emitidos por /usuarios/ingresar y /google
    # llevan "sid". Si la sesión se cerró (logout / cambio de contraseña) o
    # venció, el token deja de servir aunque su firma sea válida. Los tokens sin
    # "sid" (emitidos por create_access_token directamente) se aceptan como antes,
    # para no romper a los demás módulos.
    sid = payload.get("sid")
    if sid is not None:
        sesion = await session.get(Sesion, str(sid))
        if (
            sesion is None
            or not sesion.activa
            or sesion.id_usuario != user_id
            or sesion.fecha_expiracion <= datetime.now(UTC)
        ):
            raise AuthenticationError("Sesión cerrada o expirada")

    user = await session.get(Usuario, user_id)
    if user is None or user.estado != EstadoGeneral.ACTIVO:
        raise AuthenticationError("Usuario no encontrado o inactivo")
    return user


CurrentUser = Annotated[Usuario, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> Usuario:
    if user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("Se requiere rol de administrador")
    return user


AdminUser = Annotated[Usuario, Depends(require_admin)]