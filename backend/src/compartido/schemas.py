"""Esquemas comunes expuestos por la API."""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    estado: str = Field(description="Estado general de la API")
    base_datos: str = Field(description="Resultado del ping a PostgreSQL")
    entorno: str


class MessageResponse(BaseModel):
    detail: str
