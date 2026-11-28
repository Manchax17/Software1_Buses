"""Dependencias de autenticación y autorización por rol."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.database import get_session
from compartido.enums import EstadoGeneral, RolUsuario
from compartido.exceptions import AuthenticationError, PermissionError
from compartido.security import decode_access_token
from usuarios.models import Usuario

bearer_scheme = HTTPBearer(auto_error=False)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: SessionDep,
) -> Usuario:
    if credentials is None:
        raise AuthenticationError("Se requiere iniciar sesión")

    payload = decode_access_token(credentials.credentials)
    subject = payload.get("sub")
    try:
        user_id = int(subject)
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Token inválido o vencido") from exc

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
