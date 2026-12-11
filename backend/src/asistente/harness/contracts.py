"""Typed boundaries for untrusted proposals, local state and public results."""

from datetime import date, time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from asistente.router import TipoRespuesta, Turno, ViajeAsistente

Intent = Literal["buscar_viajes", "consultar_horarios", "consultar_tarifas", "consultar_disponibilidad",
                 "consultar_politicas", "aclaracion", "fuera_de_dominio", "no_autorizada"]
Policy = Literal["reserva", "cancelacion", "disponibilidad"]
Restriction = Literal["origen", "destino", "fecha", "horario", "grupo", "cupo", "presupuesto", "llegada", "otra"]
Issue = Literal["sin_resolver", "no_aplicable"]
Transition = Literal["nueva", "continuacion", "modificacion", "correccion", "eliminacion", "cambio_intencion"]
Stage = Literal["interpretacion", "resolucion", "verificacion", "ejecucion", "presentacion"]
Tool = Literal["validar_ciudades", "buscar_viajes", "consultar_politica"]
City = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Snippet = Annotated[str, StringConstraints(min_length=1, max_length=100)]
People = Annotated[int, Field(strict=True, ge=1, le=100)]
Fare = Annotated[int, Field(strict=True, ge=1, le=10000000)]


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Proposal(Closed):
    intencion: Intent
    origen: City | None
    destino: City | None
    politica: Policy | None
    restricciones: list[Snippet] = Field(max_length=12)


class Plan(Closed):
    origen: City | None = None
    destino: City | None = None
    fecha: date | None = None
    desde: time | None = None
    hasta: time | None = None
    grupo: People | None = None
    cupo: People | None = None
    presupuesto: Fare | None = None


class State(Closed):
    intencion: Intent
    plan: Plan
    pendientes: dict[Restriction, Issue] = Field(max_length=9)


class Turn(Closed):
    consulta: Turno
    estado: State | None = None
    diagnostico: bool = False


class Trace(Closed):
    modelo: Literal["qwen3:0.6b", "qwen3:1.7b", "qwen3:4b"] | None = None
    intencion_propuesta: Intent | None = None
    inferencias: int = 0
    componentes_ms: dict[Stage, int] = Field(default_factory=dict)
    herramientas: list[Tool] = Field(default_factory=list)
    restricciones: dict[Restriction, Literal["reconocida", "sin_resolver", "no_aplicable"]] = Field(default_factory=dict)
    filtros: list[Restriction] = Field(default_factory=list)
    transicion: Transition | None = None
    validacion: Literal["aceptada", "rechazada", "no_ejecutada"] = "no_ejecutada"
    motivo: Literal["inferencia_no_disponible", "inferencia_ocupada", "propuesta_invalida", "presupuesto_tiempo", "base_datos",
                    "restricciones_pendientes", "fuera_de_dominio", "no_autorizada"] | None = None
    candidatos: int | None = None
    resultados: int = 0


class Answer(Closed):
    tipo: TipoRespuesta
    mensaje: str
    viajes: list[ViajeAsistente] = Field(default_factory=list)
    estado: State | None = None
    diagnostico: Trace | None = None
    voz_token: str | None = None
