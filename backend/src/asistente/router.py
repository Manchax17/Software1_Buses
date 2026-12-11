"""Prototipo local: intérprete acotado y búsqueda exclusivamente de lectura."""

from datetime import date, datetime, time
from decimal import Decimal
from http.client import HTTPException as HTTPClientError
import re
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from asistente import local_enabled
from asistente.contrato import validate_intent
from asistente.diagnostico import ConsultaBD, Diagnostico, FiltrosMemoria, diagnostico_local
from asistente.ollama import InvalidModelJSON, interpret
from compartido.config import settings
from compartido.database import get_session
from despacho import service as despacho

router = APIRouter(prefix="/asistente", tags=["asistente local"])
BOGOTA = ZoneInfo("America/Bogota")
Turno = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Consulta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consulta: Turno
    historial: list[Turno] = Field(default_factory=list, max_length=3)
    diagnostico: bool = False


class ViajeAsistente(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_viaje: int
    origen: str
    destino: str
    fecha_hora_salida: datetime
    tarifa_base: Decimal
    sillas_disponibles: int


TipoRespuesta = Literal["viajes", "politica", "aclaracion", "fuera_de_dominio", "no_autorizada"]


class Respuesta(BaseModel):
    tipo: TipoRespuesta
    mensaje: str
    viajes: list[ViajeAsistente] = Field(default_factory=list)
    diagnostico: Diagnostico | None = None


_ERROR = "El asistente no está disponible. Podés buscar viajes directamente."
_SCOPE = "Puedo consultar viajes, horarios, tarifas, disponibilidad y políticas de TransPamplona."
_NO_ACTION = "No puedo comprar, pagar, reservar ni cancelar pasajes. Puedo ayudarte a buscar opciones."
_ACTION = re.compile(
    r"^(?:(?:compr[aá]me|reserv[aá]me|cancel[aá]me|pag[aá]me|cobr[aá]me)\b|"
    r"(?:quiero|quisiera|necesito)\s+(?:comprar|reservar|cancelar|pagar)\b|"
    r"(?:compr[aá]|reserv[aá]|cancel[aá]|pag[aá]|cobr[aá])\s+(?:un[ao]?|dos|tres|\d+|mi|mis|el|los|la|las)\b)"
)
_TRIP_WORD = re.compile(r"\b(?:pasajes?|tiquetes?|puestos?|sillas?|reservas?|viajes?|equipaje|buses?)\b")
_COOKING = re.compile(r"^(?:c[oó]mo\s+(?:preparo|cocino)\b|dame\s+una\s+receta\b)")
_TRIP_INTENTS = {"buscar_viajes", "consultar_horarios", "consultar_tarifas", "consultar_disponibilidad"}


def _explicit_outcome(query: str) -> TipoRespuesta | None:
    text = re.sub(r"^por favor[, ]+", "", query.strip().lstrip("¿¡").casefold())
    if _ACTION.search(text) and _TRIP_WORD.search(text):
        return "no_autorizada"
    if text.startswith("no quiero información de viajes:") or (_COOKING.search(text) and not _TRIP_WORD.search(text)):
        return "fuera_de_dominio"
    return None


def _route_clarification(raw: object) -> dict | None:
    if type(raw) is not dict or type(raw.get("intencion")) is not str or raw["intencion"] not in _TRIP_INTENTS:
        return None
    missing = raw.get("faltantes")
    if missing not in (["origen"], ["destino"]) or raw.get(missing[0]) is not None:
        return None
    other = "destino" if missing == ["origen"] else "origen"
    if not raw.get(other):
        return None
    try:
        return validate_intent(raw | {"intencion": "aclaracion"})
    except ValueError:
        return None


_MISSING = {
    "origen": "la ciudad de salida", "destino": "la ciudad de llegada", "fecha": "la fecha",
    "desde": "la hora mínima", "hasta": "la hora máxima", "pasajeros": "cuántas personas viajan",
    "tarifa_maxima_cop": "el presupuesto por pasaje", "politica": "qué política querés consultar",
}


@router.post("/consulta", response_model=Respuesta, response_model_exclude_unset=True,
             summary="Interpretar una consulta local de sólo lectura")
async def consultar(data: Consulta, request: Request, session: Annotated[AsyncSession, Depends(get_session)]) -> Respuesta:
    if not local_enabled(settings.environment):
        raise HTTPException(404, "Asistente no disponible")
    trace = diagnostico_local(request, settings.environment, data.diagnostico, len(data.historial))

    def answer(kind: TipoRespuesta, text: str, trips: list[ViajeAsistente] | None = None) -> Respuesta:
        if trace is None:
            return Respuesta(tipo=kind, mensaje=text, viajes=trips or [])
        trace.resultados = len(trips or [])
        return Respuesta(tipo=kind, mensaje=text, viajes=trips or [], diagnostico=trace)

    def unavailable() -> HTTPException:
        detail = _ERROR if trace is None else {"mensaje": _ERROR, "diagnostico": trace.model_dump(exclude_unset=True)}
        return HTTPException(503, detail)

    explicit = _explicit_outcome(data.consulta)
    if explicit is not None:
        return answer(explicit, _NO_ACTION if explicit == "no_autorizada" else _SCOPE)

    try:
        raw = await interpret(data.consulta, data.historial, datetime.now(BOGOTA).date().isoformat())
    except InvalidModelJSON:
        if trace is not None:
            trace.salida, trace.motivo = "json_invalido", "parseo"
        raise unavailable() from None
    except (OSError, HTTPClientError, ValueError, KeyError, TypeError):
        if trace is not None:
            trace.salida, trace.motivo = "no_disponible", "conexion_ollama"
        raise unavailable() from None
    if trace is not None:
        trace.registrar_salida(raw)
    try:
        intent = validate_intent(raw)
    except ValueError:
        intent = _route_clarification(raw)
        if intent is None:
            if trace is not None:
                trace.validacion, trace.motivo = "rechazada", "contrato"
            raise unavailable() from None
        if trace is not None:
            trace.normalizacion = "aclaracion_de_ruta"
    if trace is not None:
        trace.validacion = "aceptada"

    kind = intent["intencion"]
    if kind == "fuera_de_dominio":
        return answer("fuera_de_dominio", _SCOPE)
    if kind == "aclaracion":
        fields = ", ".join(_MISSING[key] for key in intent["faltantes"])
        return answer("aclaracion", f"Para ayudarte, indicame {fields}.")
    if kind == "consultar_politicas":
        policy = {
            "reserva": f"Una reserva temporal dura {settings.reservation_minutes} minutos. El asistente no crea reservas.",
            "cancelacion": "El cálculo depende del tiempo hasta la salida: más de 24 h, 90 %; desde 2 h hasta 24 h, 50 %; con menos de 2 h o después de la salida, 0 %. Esto no confirma una devolución.",
            "disponibilidad": "Las sillas consultadas reflejan el estado al buscar y pueden cambiar. Consultarlas no reserva un asiento.",
        }
        return answer("politica", policy[intent["politica"]])

    origin, destination = intent["origen"].strip(), intent["destino"].strip()
    if not origin or not destination or any(ch in origin + destination for ch in ("%", "_", "\\", "\x00")):
        if trace is not None:
            trace.motivo = "ruta_invalida"
        return answer("aclaracion", "Indicame la ciudad de salida y la ciudad de llegada por nombre.")
    day = date.fromisoformat(intent["fecha"]) if intent["fecha"] else None
    lower = time.fromisoformat(intent["desde"]) if intent["desde"] else None
    upper = time.fromisoformat(intent["hasta"]) if intent["hasta"] else None
    budget, passengers = intent["tarifa_maxima_cop"], intent["pasajeros"] or 1
    if trace is not None:
        trace.consulta_bd = ConsultaBD(origen_presente=True, destino_presente=True, fecha=day.isoformat() if day else None)
        trace.filtros_memoria = FiltrosMemoria(desde=intent["desde"], hasta=intent["hasta"],
            pasajeros_minimos=passengers if passengers <= 100 else None,
            tarifa_maxima_cop=budget if budget is not None and budget <= 1_000_000 else None)
    try:
        rows = await despacho.buscar_viajes(session, origin, destination, day)
    except SQLAlchemyError:
        if trace is not None:
            trace.motivo = "base_datos"
        raise unavailable() from None
    if trace is not None:
        trace.candidatos = len(rows)
    selected = []
    for row in rows:
        if (row.origen.casefold(), row.destino.casefold()) != (origin.casefold(), destination.casefold()):
            continue
        departure = row.fecha_hora_salida.astimezone(BOGOTA).time()
        if ((lower and departure < lower) or (upper and departure > upper)
                or row.sillas_disponibles < passengers or (budget is not None and row.tarifa_base > budget)):
            continue
        selected.append(ViajeAsistente.model_validate(row))
        if len(selected) == 8:
            break
    route = f"{origin} → {destination}" + (f" · {day.isoformat()}" if day else "")
    if not selected:
        return answer("viajes", f"No encontré salidas que cumplan la búsqueda: {route}.")
    return answer("viajes", f"Salidas consultadas: {route}. Precio por pasaje; la disponibilidad puede cambiar.", selected)
