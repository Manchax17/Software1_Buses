"""Router HTTP del subsistema de usuarios."""

import logging

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import CurrentUser
from compartido.config import settings
from compartido.database import get_session
from compartido.exceptions import InvalidGoogleTokenInputError, PendingFeatureError
from compartido.schemas import MessageResponse
from usuarios import service
from usuarios.schemas import (
    GoogleAuthRequest,
    RecuperarRequest,
    RestablecerRequest,
    SeguridadOut,
    TokenResponse,
    UsuarioCreate,
    UsuarioLogin,
    UsuarioOut,
)

logger = logging.getLogger(__name__)
router = APIRouter()
legacy_router = APIRouter(prefix="/usuarios", tags=["usuarios"])


class GoogleAuthRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def without_token_echo(request: Request) -> Response:
            try:
                return await handle(request)
            except RequestValidationError:
                # FastAPI incluye el valor de entrada en sus errores por defecto.
                raise InvalidGoogleTokenInputError("id_token inválido") from None

        return without_token_echo


v1_router = APIRouter(prefix="/v1/usuarios", tags=["usuarios"], route_class=GoogleAuthRoute)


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
    return UsuarioOut.model_validate(user)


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


@v1_router.post(
    "/auth/google",
    response_model=TokenResponse,
    responses={
        422: {"description": "id_token con formato de entrada inválido (sin eco del valor)"},
        501: {"description": "Autenticación con Google pendiente"},
    },
    summary="Iniciar sesión con Google",
    description="Contrato pendiente: verificar el id_token con google-auth para la audiencia configurada.",
)
async def auth_google(data: GoogleAuthRequest) -> TokenResponse:
    raise PendingFeatureError("Funcionalidad pendiente: usuarios.")


@router.get(
    "/v1/usuarios/me/seguridad",
    tags=["usuarios"],
    response_model=SeguridadOut,
    responses={
        401: {"description": "Se requiere una cuenta activa autenticada"},
        501: {"description": "Metadatos de seguridad pendientes"},
    },
    summary="Metadatos de seguridad de la cuenta activa",
)
async def seguridad(_: CurrentUser) -> SeguridadOut:
    raise PendingFeatureError("Funcionalidad pendiente: usuarios.")


router.include_router(legacy_router)
router.include_router(v1_router)
