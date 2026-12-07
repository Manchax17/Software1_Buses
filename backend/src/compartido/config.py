"""Configuración de la aplicación basada en variables de entorno."""

import re
from functools import lru_cache
from ipaddress import ip_address
from typing import Any, Self

from pydantic import Field, ModelWrapValidatorHandler, ValidationError, model_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

_LOCAL_ENVIRONMENTS = {"local", "dev", "development", "test", "testing"}
_DNS_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
_DOT_ATOM = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*")
# Una gramática de origen no admite usuario, secuencias escapadas, query ni fragmento.
_ORIGIN = re.compile(r"(?i:(https?))://(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]+)(?::([0-9]{1,5}))?/?")


def _valid_host(host: str) -> bool:
    if "%" in host:  # No se aceptan identificadores de zona IPv6.
        return False
    try:
        ip_address(host)
    except ValueError:
        dns_name = host.removesuffix(".")
        labels = dns_name.split(".")
        # Evitar formas numéricas ambiguas que el navegador interpreta como IPv4.
        return (len(dns_name) <= 253 and all(_DNS_LABEL.fullmatch(label) for label in labels)
                and not re.fullmatch(r"[0-9]+|0[xX][0-9A-Fa-f]*", labels[-1]))
    return True


def _is_envelope_address(value: str) -> bool:
    if not isinstance(value, str) or len(value) > 254:
        return False
    local, separator, domain = value.partition("@")
    return (bool(separator and len(local) <= 64 and _DOT_ATOM.fullmatch(local))
            and ":" not in domain and not domain.endswith(".") and _valid_host(domain))


def _trusted_origin(value: str, *, local_http: bool) -> str | None:
    match = _ORIGIN.fullmatch(value)
    if not match:
        return None
    scheme, authority, port = match.groups()
    scheme = scheme.lower()
    host = authority.strip("[]")
    if (authority.startswith("[") and ":" not in host) or not _valid_host(host):
        return None
    if port is not None and not 1 <= int(port) <= 65535:
        return None
    if scheme == "http":
        try:
            loopback = ip_address(host).is_loopback
        except ValueError:
            loopback = host.lower().removesuffix(".") == "localhost"
        if not (local_http and loopback):
            return None
    return f"{scheme}://{authority}" + (f":{port}" if port is not None else "")


def _invalid_smtp_setting(field: str, message: str) -> ValidationError:
    return ValidationError.from_exception_data(
        "Settings", [{"loc": (field,), "type": PydanticCustomError("smtp_config", message)}],
        hide_input=True,
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "API Transporte Intermunicipal"
    environment: str = "local"
    debug: bool = False
    api_prefix: str = "/api"

    database_url: str = (
        "postgresql+asyncpg://transporte_user:transporte_pass_dev"
        "@localhost:5432/transporte_db"
    )

    database_host: str = ""
    jwt_secret: str = "cambiar-este-secreto-solo-para-desarrollo-local"
    jwt_algorithm: str = "HS256"
    jwt_expiration_minutes: int = 30
    google_client_id: str = ""

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    reservation_minutes: int = Field(default=10, ge=1)
    scheduler_enabled: bool = True
    app_timezone: str = "America/Bogota"

    smtp_host: str = "localhost"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@transporte.local"
    smtp_starttls: bool = False
    smtp_ssl: bool = False
    smtp_enabled: bool = False
    smtp_timeout_seconds: int = Field(default=15, ge=1, le=30)
    frontend_url: str | None = None

    wompi_enabled: bool = False
    wompi_environment: str = "sandbox"
    wompi_public_key: str = ""
    wompi_private_key: str = Field(default="", repr=False)
    wompi_integrity_secret: str = Field(default="", repr=False)
    wompi_events_secret: str = Field(default="", repr=False)
    wompi_timeout_seconds: int = Field(default=10, ge=1, le=30)

    @model_validator(mode="wrap")
    @classmethod
    def _validate_without_inputs(cls, data: Any, handler: ModelWrapValidatorHandler[Self]) -> Self:
        try:
            config = handler(data)
        except ValidationError as exc:
            # hide_input_in_errors solo oculta datos en str/repr, no en errors()/json().
            # El esquema de campos usa errores nativos; su contexto solo contiene límites fijos.
            errors = [
                {key: value for key, value in error.items() if key in {"loc", "type", "ctx"}}
                for error in exc.errors(include_input=False, include_url=False)
            ]
        else:
            config._validate_smtp()
            config._validate_wompi()
            return config
        raise ValidationError.from_exception_data(cls.__name__, errors, hide_input=True)

    def _validate_smtp(self) -> None:
        if not _valid_host(self.smtp_host):
            raise _invalid_smtp_setting("smtp_host", "Se requiere un host SMTP válido.")
        if not _is_envelope_address(self.smtp_from):
            raise _invalid_smtp_setting("smtp_from", "Se requiere una dirección remitente sin nombre visible.")
        if self.smtp_ssl and self.smtp_starttls:
            raise _invalid_smtp_setting("smtp_starttls", "Seleccione solo un modo TLS para SMTP.")

        environment = self.environment.strip().lower()
        production = environment in {"prod", "production"}
        if self.smtp_enabled and production and not (self.smtp_starttls or self.smtp_ssl):
            raise _invalid_smtp_setting("smtp_starttls", "SMTP habilitado requiere TLS en producción.")
        if self.smtp_user or self.smtp_password or (self.smtp_enabled and production):
            for field in ("smtp_user", "smtp_password"):
                value = getattr(self, field)
                if not value.strip() or not value.isascii() or not value.isprintable():
                    raise _invalid_smtp_setting(field, "SMTP requiere usuario y contraseña ASCII imprimibles.")

        if self.frontend_url is not None:
            origin = _trusted_origin(self.frontend_url, local_http=environment in _LOCAL_ENVIRONMENTS)
            if origin is None:
                raise _invalid_smtp_setting("frontend_url", "Se requiere un origen HTTPS o HTTP local de desarrollo.")
            self.frontend_url = origin
        elif self.smtp_enabled:
            raise _invalid_smtp_setting("frontend_url", "Defina un origen explícito al habilitar SMTP.")

    def _validate_wompi(self) -> None:
        if self.wompi_environment != "sandbox":
            raise _invalid_smtp_setting("wompi_environment", "Solo se permite Sandbox.")
        if self.wompi_enabled:
            for field, prefix in (("wompi_public_key", "pub_test_"),
                                  ("wompi_private_key", "prv_test_"),
                                  ("wompi_integrity_secret", "test_integrity_"),
                                  ("wompi_events_secret", "test_events_")):
                if not re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9]+", getattr(self, field)):
                    raise _invalid_smtp_setting(field, "Se requiere una credencial Sandbox válida.")
            if self.frontend_url is None:
                raise _invalid_smtp_setting("frontend_url", "Defina un origen explícito al habilitar Wompi.")

    @property
    def async_database_url(self) -> str:
        """Normaliza la URL para el driver asíncrono asyncpg."""

        url = self._normalized_url()
        host = self.database_host.strip()
        if host:
            url = make_url(url).set(host=host).render_as_string(hide_password=False)
        return url

    def _normalized_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgresql+asyncpg://"):
            return url
        if url.startswith("postgresql+psycopg://"):
            return url.replace("postgresql+psycopg://", "postgresql+asyncpg://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+asyncpg://", 1)
        return url

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
