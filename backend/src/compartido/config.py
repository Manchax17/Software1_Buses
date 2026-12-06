"""Configuración de la aplicación basada en variables de entorno."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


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
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "no-reply@transporte.local"
    smtp_starttls: bool = False
    smtp_ssl: bool = False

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
