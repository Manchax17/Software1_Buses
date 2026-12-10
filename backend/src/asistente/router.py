"""Prototipo local: intérprete acotado y búsqueda exclusivamente de lectura."""

from datetime import date, datetime, time
from decimal import Decimal
from http.client import HTTPException as HTTPClientError
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from asistente import local_enabled
from asistente.contrato import validate_intent
from asistente.ollama import interpret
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


class ViajeAsistente(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_viaje: int
    origen: str
    destino: str
    fecha_hora_salida: datetime
    tarifa_base: Decimal
    sillas_disponibles: int


class Respuesta(BaseModel):
    mensaje: str
    viajes: list[ViajeAsistente] = Field(default_factory=list)


_MISSING = {
    "origen": "la ciudad de salida", "destino": "la ciudad de llegada", "fecha": "la fecha",
    "desde": "la hora mínima", "hasta": "la hora máxima", "pasajeros": "cuántas personas viajan",
    "tarifa_maxima_cop": "el presupuesto por pasaje", "politica": "qué política querés consultar",
}


@router.post("/consulta", response_model=Respuesta, summary="Interpretar una consulta local de sólo lectura")
async def consultar(data: Consulta, session: Annotated[AsyncSession, Depends(get_session)]) -> Respuesta:
    if not local_enabled(settings.environment):
        raise HTTPException(404, "Asistente no disponible")
    try:
        raw = await interpret(data.consulta, data.historial, datetime.now(BOGOTA).date().isoformat())
        intent = validate_intent(raw)
    except (OSError, HTTPClientError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "El asistente no está disponible. Podés buscar viajes directamente.") from None

    kind = intent["intencion"]
    if kind == "fuera_de_dominio":
        return Respuesta(mensaje="Puedo consultar viajes, horarios, tarifas, disponibilidad y políticas. No puedo hacer compras ni cancelaciones.")
    if kind == "aclaracion":
        fields = ", ".join(_MISSING[key] for key in intent["faltantes"])
        return Respuesta(mensaje=f"Para ayudarte, indicame {fields}.")
    if kind == "consultar_politicas":
        policy = {
            "reserva": f"Una reserva temporal dura {settings.reservation_minutes} minutos. El asistente no crea reservas.",
            "cancelacion": "El cálculo depende del tiempo hasta la salida: más de 24 h, 90 %; desde 2 h hasta 24 h, 50 %; con menos de 2 h o después de la salida, 0 %. Esto no confirma una devolución.",
            "disponibilidad": "Las sillas consultadas reflejan el estado al buscar y pueden cambiar. Consultarlas no reserva un asiento.",
        }
        return Respuesta(mensaje=policy[intent["politica"]])

    origin, destination = intent["origen"].strip(), intent["destino"].strip()
    if any(ch in origin + destination for ch in ("%", "_", "\\", "\x00")):
        return Respuesta(mensaje="Indicame la ciudad de salida y la ciudad de llegada por nombre.")
    day = date.fromisoformat(intent["fecha"]) if intent["fecha"] else None
    rows = await despacho.buscar_viajes(session, origin, destination, day)
    lower = time.fromisoformat(intent["desde"]) if intent["desde"] else None
    upper = time.fromisoformat(intent["hasta"]) if intent["hasta"] else None
    budget, passengers = intent["tarifa_maxima_cop"], intent["pasajeros"] or 1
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
        return Respuesta(mensaje=f"No encontré salidas que cumplan la búsqueda: {route}.")
    return Respuesta(mensaje=f"Salidas consultadas: {route}. Precio por pasaje; la disponibilidad puede cambiar.", viajes=selected)
