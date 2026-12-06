"""Router HTTP del subsistema de usuarios."""

import logging

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import CurrentUser
from compartido.config import settings
from compartido.database import get_session
from compartido.schemas import MessageResponse
from usuarios import service
from usuarios.schemas import (
    RecuperarRequest,
    RestablecerRequest,
    TokenResponse,
    UsuarioCreate,
    UsuarioLogin,
    UsuarioOut,
)

logger = logging.getLogger(__name__)
router = APIRouter()
legacy_router = APIRouter(prefix="/usuarios", tags=["usuarios"])


@legacy_router.post(
    "/registro",
    response_model=UsuarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un usuario cliente",
)
async def registro(
    data: UsuarioCreate, session: AsyncSession = Depends(get_session)
) -> UsuarioOut:
    user = await service.register_user(session, data)
    response = UsuarioOut.model_validate(user)
    await session.commit()
    return response


@legacy_router.post(
    "/ingresar",
    response_model=TokenResponse,
    summary="Iniciar sesión y obtener un token JWT",
)
async def ingresar(
    data: UsuarioLogin, session: AsyncSession = Depends(get_session)
) -> TokenResponse:
    token, user = await service.authenticate(session, data.correo, data.password)
    return TokenResponse(access_token=token, usuario=UsuarioOut.model_validate(user))


@legacy_router.get("/yo", response_model=UsuarioOut, summary="Datos del usuario autenticado")
async def yo(user: CurrentUser) -> UsuarioOut:
    return UsuarioOut.model_validate(user)


@legacy_router.post(
    "/recuperar",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Solicitar recuperación de contraseña",
)
async def recuperar(
    data: RecuperarRequest, session: AsyncSession = Depends(get_session)
) -> MessageResponse:
    token = await service.request_password_recovery(session, data)
    if token is not None and settings.environment == "local":
        # Solo en desarrollo y solo en el log del servidor. El envío real por
        # SMTP está pendiente; nunca se devuelve el token en la respuesta.
        logger.info(
            "Token de recuperación de desarrollo para %s: %s", data.correo, token
        )
    return MessageResponse(
        detail="Si el correo existe, se generó un enlace de recuperación"
    )


@legacy_router.post(
    "/restablecer",
    response_model=MessageResponse,
    summary="Restablecer contraseña con un token de un solo uso",
)
async def restablecer(
    data: RestablecerRequest, session: AsyncSession = Depends(get_session)
) -> MessageResponse:
    await service.reset_password(session, data)
    return MessageResponse(detail="Contraseña actualizada")


router.include_router(legacy_router)
