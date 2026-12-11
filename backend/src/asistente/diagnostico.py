"""Closed, opt-in diagnostic projection; never serialize model or user text."""

from ipaddress import ip_address
import os
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field

from asistente.contrato import load_schema

_SCHEMA = load_schema()
_FIELDS = tuple(_SCHEMA["required"])
_KINDS = frozenset(_SCHEMA["properties"]["intencion"]["enum"])


class ConsultaBD(BaseModel):
    origen_presente: bool
    destino_presente: bool
    fecha: str | None


class FiltrosMemoria(BaseModel):
    desde: str | None
    hasta: str | None
    pasajeros_minimos: int | None
    tarifa_maxima_cop: int | None


class Diagnostico(BaseModel):
    turnos_historial: int
    salida: Literal["no_aplica", "no_disponible", "recibida", "json_invalido"] = "no_aplica"
    clasificacion: str | None = None
    campos_presentes: list[str] = Field(default_factory=list)
    validacion: Literal["no_aplica", "rechazada", "aceptada"] = "no_aplica"
    motivo: Literal["conexion_ollama", "parseo", "contrato", "ruta_invalida", "base_datos"] | None = None
    normalizacion: Literal["aclaracion_de_ruta"] | None = None
    consulta_bd: ConsultaBD | None = None
    filtros_memoria: FiltrosMemoria | None = None
    candidatos: int | None = None
    resultados: int | None = None

    def registrar_salida(self, raw: object) -> None:
        self.salida = "recibida"
        if type(raw) is not dict:
            return
        kind = raw.get("intencion")
        if type(kind) is str and kind in _KINDS:
            self.clasificacion = kind
        self.campos_presentes = [key for key in _FIELDS if raw.get(key) is not None and raw[key] != []]


def diagnostico_local(request: Request, environment: str, requested: bool, history_count: int) -> Diagnostico | None:
    if not requested or environment != "local" or os.environ.get("ASISTENTE_IA_DIAGNOSTICO_LOCAL") != "1" or not request.client:
        return None
    try:
        address = ip_address(request.client.host)
    except ValueError:
        return None
    if not address.is_loopback:
        return None
    return Diagnostico(turnos_historial=history_count, salida="no_aplica", validacion="no_aplica", campos_presentes=[])
