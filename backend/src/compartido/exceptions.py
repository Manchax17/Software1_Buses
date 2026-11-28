"""Excepciones de dominio y traducción uniforme a respuestas HTTP."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class DomainError(Exception):
    """Error de negocio con un mensaje apto para el cliente."""

    status_code = 400
    code = "error_dominio"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    status_code = 404
    code = "no_encontrado"


class ConflictError(DomainError):
    status_code = 409
    code = "conflicto"


class AuthenticationError(DomainError):
    status_code = 401
    code = "no_autenticado"


class PermissionError(DomainError):  # noqa: A001 - nombre explícito del dominio
    status_code = 403
    code = "sin_permiso"


class PendingFeatureError(DomainError):
    """Contrato disponible, regla de negocio todavía no implementada."""

    status_code = 501
    code = "pendiente"


class InvalidGoogleTokenInputError(DomainError):
    status_code = 422
    code = "token_google_invalido"


class DatabaseUnavailableError(DomainError):
    status_code = 503
    code = "base_datos_no_disponible"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": exc.code},
        )
