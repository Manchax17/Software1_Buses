"""Router HTTP del subsistema de usuarios."""

import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.types import Message, Receive, Scope, Send

from compartido import database
from compartido.auth import CurrentAuth, CurrentUser
from compartido.config import settings
from compartido.database import get_session
from compartido.exceptions import DatabaseUnavailableError
from compartido.schemas import MessageResponse
from usuarios import google_identity, recovery_limits, recovery_mail, service
from usuarios.schemas import (
    CambiarContrasenaRequest,
    GoogleChallengeResponse,
    GoogleLoginRequest,
    RecuperarRequest,
    RestablecerRequest,
    SesionOut,
    SesionesCerradasOut,
    TokenResponse,
    UsuarioCreate,
    UsuarioLogin,
    UsuarioOut,
    UsuarioUpdate,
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


@legacy_router.patch(
    "/yo",
    response_model=UsuarioOut,
    summary="Actualizar el nombre del propio perfil",
    description="El correo es de solo lectura en esta iteración; enviarlo se rechaza con 422.",
    responses={422: {"description": "El nombre no cumple las reglas o se envió otro campo."}},
)
async def actualizar_yo(
    data: UsuarioUpdate, user: CurrentUser, session: AsyncSession = Depends(get_session)
) -> UsuarioOut:
    actualizado = await service.update_profile(session, user, data)
    return UsuarioOut.model_validate(actualizado)


@legacy_router.post(
    "/cambiar-contrasena",
    response_model=MessageResponse,
    summary="Cambiar la contraseña y cerrar las demás sesiones",
    description=(
        "Exige la contraseña actual, rechaza reutilizarla e invalida los tokens de "
        "recuperación pendientes. Las cuentas de Google no tienen contraseña local."
    ),
    responses={
        400: {"description": "La contraseña actual es incorrecta o la nueva es inválida."},
        423: {"description": "Demasiados intentos con la contraseña actual."},
        409: {"description": "La cuenta inicia sesión con Google."},
    },
)
async def cambiar_contrasena(
    data: CambiarContrasenaRequest,
    auth: CurrentAuth,
    session: AsyncSession = Depends(get_session),
) -> MessageResponse:
    await service.change_password(
        session, auth.usuario, data, current_session_id=auth.id_sesion
    )
    return MessageResponse(detail="Contraseña actualizada")


@legacy_router.post(
    "/salir",
    response_model=MessageResponse,
    summary="Cerrar la sesión actual",
    description="El token de esta sesión deja de valer aunque su firma siga vigente.",
)
async def salir(
    auth: CurrentAuth, session: AsyncSession = Depends(get_session)
) -> MessageResponse:
    await service.logout(session, auth.usuario, auth.id_sesion)
    return MessageResponse(detail="Sesión cerrada")


@legacy_router.get(
    "/sesiones",
    response_model=list[SesionOut],
    summary="Listar las sesiones activas del usuario autenticado",
)
async def sesiones(
    auth: CurrentAuth, session: AsyncSession = Depends(get_session)
) -> list[SesionOut]:
    filas = await service.list_sessions(session, auth.usuario, datetime.now(UTC))
    return [
        SesionOut(
            creada_en=fila.creada_en,
            fecha_expiracion=fila.fecha_expiracion,
            actual=fila.id_sesion == auth.id_sesion,
        )
        for fila in filas
    ]


@legacy_router.post(
    "/sesiones/cerrar-otras",
    response_model=SesionesCerradasOut,
    summary="Cerrar las demás sesiones y conservar la actual",
)
async def cerrar_otras(
    auth: CurrentAuth, session: AsyncSession = Depends(get_session)
) -> SesionesCerradasOut:
    cerradas = await service.close_other_sessions(session, auth.usuario, auth.id_sesion)
    return SesionesCerradasOut(cerradas=cerradas)


class RecoveryRoute(APIRoute):
    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        # Incluye las respuestas que genera el handler de dominio sin cambiar su contrato.
        await super().handle(scope, receive, send_no_store)

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError as error:
                # No devolver input/ctx: pueden contener el token, contraseña o correo.
                return JSONResponse(status_code=422, content={"detail": [
                    {key: issue[key] for key in ("type", "loc", "msg")} for issue in error.errors()
                ]})

        return handler


recovery_router = APIRouter(route_class=RecoveryRoute)


async def get_recovery_session_factory() -> recovery_mail.RecoverySessionFactory:
    return database.SessionFactory


@recovery_router.post(
    "/recuperar",
    response_model=MessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Solicitar recuperación de contraseña",
    description="Devuelve una respuesta genérica, incluso si no se puede iniciar la recuperación.",
)
async def recuperar(
    data: RecuperarRequest, request: Request,
    session_factory: recovery_mail.RecoverySessionFactory = Depends(get_recovery_session_factory),
) -> MessageResponse | Response:
    accepted = MessageResponse(detail="Si el correo existe, se generó un enlace de recuperación")
    origin = settings.frontend_url
    if not settings.smtp_enabled or not origin:
        return accepted
    address = service.recovery_address(data)
    if not recovery_limits.limits.admit(address, request.client.host if request.client else None):
        return accepted
    slot = recovery_mail.reserve_delivery()
    if slot is None:
        return accepted

    return recovery_mail.RecoveryResponse(accepted.model_dump(), slot, address, origin, session_factory)


@recovery_router.post(
    "/restablecer",
    response_model=MessageResponse,
    summary="Restablecer contraseña con un token de un solo uso",
    responses={503: {"description": "No se pudo restablecer la contraseña."}},
)
async def restablecer(
    data: RestablecerRequest, session: AsyncSession = Depends(get_session)
) -> MessageResponse:
    try:
        await service.reset_password(session, data)
    except SQLAlchemyError:
        with suppress(SQLAlchemyError):
            await session.rollback()
        logger.warning("No se pudo confirmar el restablecimiento de contraseña.")
        raise DatabaseUnavailableError("No se pudo restablecer la contraseña.") from None
    return MessageResponse(detail="Contraseña actualizada")


legacy_router.include_router(recovery_router)
legacy_router.include_router(google_router)
router.include_router(legacy_router)
