"""Router HTTP del subsistema de usuarios."""

import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from compartido.auth import CurrentUser
from compartido.config import settings
from compartido.database import get_session
from compartido.schemas import MessageResponse
from usuarios import google_identity, service
from usuarios.schemas import (
    GoogleChallengeResponse,
    GoogleLoginRequest,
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


class GoogleRoute(APIRoute):
    """Los errores de validación HTTP no deben incluir la credencial recibida."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError:
                raise HTTPException(422, "Solicitud de Google inválida.") from None

        return handler


google_router = APIRouter(prefix="/google", route_class=GoogleRoute)


def _google_cookie_options() -> tuple[str, bool]:
    secure = settings.environment.strip().lower() not in {"local", "test"}
    # __Host- impide que un subdominio imponga una cookie en el navegador.
    return ("__Host-google_desafio" if secure else "google_desafio"), secure


@google_router.get(
    "/desafio",
    response_model=GoogleChallengeResponse,
    summary="Crear un desafío de inicio de sesión de Google para el navegador",
    description="Devuelve el ID de cliente y un nonce vinculado a una cookie con vigencia de cinco minutos.",
    responses={503: {"description": "Google no está configurado."}},
)
async def google_desafio(response: Response) -> GoogleChallengeResponse:
    client_id = google_identity.client_id()
    nonce, cookie = google_identity.issue_challenge(client_id)
    key, secure = _google_cookie_options()
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        key, cookie, max_age=google_identity.CHALLENGE_TTL,
        httponly=True, secure=secure, samesite="strict",
    )
    return GoogleChallengeResponse(client_id=client_id, nonce=nonce)


@google_router.post(
    "/ingresar",
    response_model=TokenResponse,
    summary="Iniciar sesión con una credencial de Google y su desafío",
    description="Requiere la cookie del desafío. Una cuenta existente no se vincula por correo.",
    responses={
        401: {"description": "Credencial o desafío inválido, o correo sin autoridad de Google."},
        403: {"description": "La cuenta está inactiva."},
        409: {"description": "El correo ya está registrado."},
        422: {"model": MessageResponse, "description": "Solicitud de Google inválida."},
        502: {"description": "No se pudieron verificar las claves de Google."},
        503: {"description": "Google no está configurado."},
    },
)
async def google_ingresar(
    data: GoogleLoginRequest, request: Request, response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    client_id = google_identity.client_id()
    key, secure = _google_cookie_options()
    nonce = google_identity.verify_challenge(request.cookies.get(key), client_id)
    claims = await run_in_threadpool(
        google_identity.verify_credential, data.credential, client_id, nonce,
    )
    token, user = await service.authenticate_google(session, claims)
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(key, httponly=True, secure=secure, samesite="strict")
    return TokenResponse(access_token=token, usuario=UsuarioOut.model_validate(user))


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


legacy_router.include_router(google_router)
router.include_router(legacy_router)
