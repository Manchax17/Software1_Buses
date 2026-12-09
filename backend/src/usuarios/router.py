"""Router HTTP del subsistema de usuarios."""

import logging

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import CurrentUser, TokenPayload
from compartido.config import settings
from compartido.database import get_session
from compartido.schemas import MessageResponse
from usuarios import service
from usuarios.mailer import send_recovery_email
from usuarios.schemas import (
    CambiarPasswordRequest,
    GoogleLoginRequest,
    RecuperarRequest,
    RestablecerRequest,
    SesionOut,
    TokenResponse,
    UsuarioCreate,
    UsuarioLogin,
    UsuarioOut,
    UsuarioUpdate,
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


@legacy_router.post(
    "/google",
    response_model=TokenResponse,
    summary="Iniciar sesión o registrarse con Google (id_token)",
)
async def ingresar_google(
    data: GoogleLoginRequest, session: AsyncSession = Depends(get_session)
) -> TokenResponse:
    token, user = await service.authenticate_google(session, data.id_token)
    return TokenResponse(access_token=token, usuario=UsuarioOut.model_validate(user))


@legacy_router.post(
    "/salir",
    response_model=MessageResponse,
    summary="Cerrar la sesión actual (invalida el token)",
)
async def salir(
    payload: TokenPayload,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await service.logout(session, payload.get("sid"), user.id_usuario)
    return MessageResponse(detail="Sesión cerrada")


@legacy_router.get("/yo", response_model=UsuarioOut, summary="Datos del usuario autenticado")
async def yo(user: CurrentUser) -> UsuarioOut:
    return UsuarioOut.model_validate(user)


@legacy_router.patch(
    "/yo", response_model=UsuarioOut, summary="Actualizar el perfil del usuario autenticado"
)
async def actualizar_yo(
    data: UsuarioUpdate,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> UsuarioOut:
    updated = await service.update_profile(session, user, data)
    return UsuarioOut.model_validate(updated)


@legacy_router.post(
    "/cambiar-contrasena",
    response_model=MessageResponse,
    summary="Cambiar la contraseña (pide la actual; cierra las demás sesiones)",
)
async def cambiar_contrasena(
    data: CambiarPasswordRequest,
    payload: TokenPayload,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await service.change_password(session, user, payload.get("sid"), data)
    return MessageResponse(detail="Contraseña actualizada")


@legacy_router.get(
    "/sesiones",
    response_model=list[SesionOut],
    summary="Sesiones activas del usuario",
)
async def sesiones(
    payload: TokenPayload,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> list[SesionOut]:
    items = await service.list_sessions(session, user, payload.get("sid"))
    return [SesionOut(**item) for item in items]


@legacy_router.post(
    "/sesiones/cerrar-otras",
    response_model=MessageResponse,
    summary="Cerrar todas las sesiones excepto la actual",
)
async def cerrar_otras_sesiones(
    payload: TokenPayload,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    cerradas = await service.close_other_sessions(session, user, payload.get("sid"))
    return MessageResponse(detail=f"Sesiones cerradas: {cerradas}")


@legacy_router.post(
    "/recuperar",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Solicitar recuperación de contraseña",
)
async def recuperar(
    data: RecuperarRequest,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    token = await service.request_password_recovery(session, data)
    if token is not None:
        # En segundo plano: la respuesta tarda igual exista o no el correo.
        background.add_task(send_recovery_email, data.correo, token)
        if settings.environment == "local":
            # Solo en desarrollo y solo en el log del servidor; nunca en la respuesta.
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