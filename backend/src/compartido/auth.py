"""Dependencias de autenticación y autorización por rol."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.database import get_session
from compartido.enums import EstadoGeneral, RolUsuario
from compartido.exceptions import AuthenticationError, PermissionError
from compartido.security import decode_access_token
from usuarios import repository
from usuarios.models import Usuario

bearer_scheme = HTTPBearer(auto_error=False)

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True)
class AuthenticatedSession:
    """Usuario autenticado y la sesión persistente que respalda su token."""

    usuario: Usuario
    id_sesion: str


async def get_current_auth(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: SessionDep,
) -> AuthenticatedSession:
    """Valida firma, vigencia, usuario, estado y sesión persistente del token.

    La sesión se comprueba en cada petición: revocar la fila invalida el token aunque
    su firma siga siendo válida. Un token sin ``sid`` no se acepta para no mantener un
    mecanismo de autenticación alternativo al de las sesiones persistentes.
    """
    if credentials is None:
        raise AuthenticationError("Se requiere iniciar sesión")

    payload = decode_access_token(credentials.credentials)
    subject = payload.get("sub")
    session_id = payload.get("sid")
    try:
        user_id = int(subject)
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Token inválido o vencido") from exc
    if not isinstance(session_id, str) or not session_id.strip():
        raise AuthenticationError("Sesión inválida o vencida")

    user = await session.get(Usuario, user_id)
    if user is None or user.estado != EstadoGeneral.ACTIVO:
        raise AuthenticationError("Usuario no encontrado o inactivo")

    sesion = await repository.get_valid_session(
        session, session_id, user.id_usuario, datetime.now(UTC)
    )
    if sesion is None:
        raise AuthenticationError("Sesión inválida o vencida")
    return AuthenticatedSession(usuario=user, id_sesion=sesion.id_sesion)


CurrentAuth = Annotated[AuthenticatedSession, Depends(get_current_auth)]


async def get_current_user(auth: CurrentAuth) -> Usuario:
    return auth.usuario


CurrentUser = Annotated[Usuario, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> Usuario:
    if user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("Se requiere rol de administrador")
    return user


AdminUser = Annotated[Usuario, Depends(require_admin)]
