"""Opt-in web seam and bounded, single-call assistant orchestration."""

import asyncio
from contextlib import contextmanager
from datetime import datetime
import os
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from asistente import local_enabled
from asistente.diagnostico import diagnostico_local
from asistente.router import BOGOTA, _ERROR, _NO_ACTION, _SCOPE, _explicit_outcome
from asistente.voz.router import response_ticket
from compartido.config import settings
from compartido.database import get_session

from .contracts import Answer, Proposal, Stage, State, TipoRespuesta, Trace, Turn
from .providers import InferenceBusy, InferenceUnavailable, InvalidProposal, generate, profile
from .resolution import FIELDS, resolve
from .tools import TOOLS

router = APIRouter(prefix="/asistente/harness", tags=["asistente local"])
BUDGET_SECONDS = 12
LABEL = {"origen": "la ciudad de salida", "destino": "la ciudad de destino", "fecha": "la fecha de salida",
         "horario": "el horario de salida", "grupo": "cuántas personas viajan", "cupo": "el mínimo de sillas libres",
         "presupuesto": "el tope por pasaje", "llegada": "la hora de llegada", "otra": "la condición adicional"}


def today():
    return datetime.now(BOGOTA).date()


@contextmanager
def timed(trace: Trace, stage: Stage):
    start = monotonic()
    try:
        yield
    finally:
        trace.componentes_ms[stage] = round((monotonic() - start) * 1000)


def clarification(state: State) -> str:
    unsupported = [LABEL[key] for key, value in state.pendientes.items() if value == "no_aplicable"]
    if unsupported:
        return "Todavía no puedo aplicar esta condición: " + ", ".join(unsupported) + ". No hice una búsqueda más amplia."
    return "Para hacer la búsqueda, aclará " + ", ".join(LABEL[key] for key in state.pendientes) + "."


@router.post("/consulta", response_model=Answer, response_model_exclude_unset=True,
             summary="Consultar el asistente local con verificación de restricciones")
async def consult(data: Turn, request: Request, session: Annotated[AsyncSession, Depends(get_session)]) -> Answer:
    if not local_enabled(settings.environment) or os.getenv("ASISTENTE_IA_HARNESS_LOCAL") != "1":
        raise HTTPException(404, "Asistente no disponible")
    show = diagnostico_local(request, settings.environment, data.diagnostico, 0) is not None
    trace = Trace(inferencias=0, componentes_ms={}, herramientas=[])
    deadline = monotonic() + BUDGET_SECONDS

    def answer(kind: TipoRespuesta, message: str, state: State | None = None, cards=None) -> Answer:
        with timed(trace, "presentacion"):
            trace.resultados = len(cards or [])
            result = Answer(tipo=kind, mensaje=message, viajes=cards or [], estado=state)
        if show:
            result.diagnostico = trace
        if ticket := response_ticket(request, message, cards):
            result.voz_token = ticket
        return result

    try:
        async with asyncio.timeout(BUDGET_SECONDS):
            explicit = _explicit_outcome(data.consulta)
            if explicit in {"no_autorizada", "fuera_de_dominio"}:
                trace.motivo = explicit
                return answer(explicit, _NO_ACTION if explicit == "no_autorizada" else _SCOPE)
            reference = today()
            selected = profile()
            trace.modelo = selected.name
            with timed(trace, "interpretacion"):
                trace.inferencias = 1
                proposal = Proposal.model_validate(await generate(selected, data.consulta, deadline - monotonic()))
            trace.intencion_propuesta = proposal.intencion
            if proposal.intencion in {"no_autorizada", "fuera_de_dominio"}:
                trace.motivo = proposal.intencion
                return answer(proposal.intencion, _NO_ACTION if proposal.intencion == "no_autorizada" else _SCOPE)
            if proposal.intencion == "consultar_politicas":
                if proposal.politica is None:
                    return answer("aclaracion", "¿Qué política querés consultar: reservas, cancelaciones o disponibilidad?")
                trace.validacion = "aceptada"
                trace.herramientas.append("consultar_politica")
                with timed(trace, "ejecucion"):
                    message = TOOLS["consultar_politica"](proposal.politica)
                trace.transicion = "cambio_intencion" if data.estado else "nueva"
                return answer("politica", message)
            with timed(trace, "resolucion"):
                trace.herramientas.append("validar_ciudades")
                cities = await TOOLS["validar_ciudades"](session)
                state, trace.transicion = resolve(data.consulta, reference, proposal, cities, data.estado)
            with timed(trace, "verificacion"):
                plan = state.plan
                filter_names = [name for name, fields in FIELDS.items() if any(getattr(plan, f) is not None for f in fields)]
                trace.restricciones = dict.fromkeys(filter_names, "reconocida") | state.pendientes
                if state.pendientes:
                    trace.validacion, trace.motivo = "rechazada", "restricciones_pendientes"
                else:
                    trace.validacion, trace.filtros = "aceptada", filter_names
            if state.pendientes:
                return answer("aclaracion", clarification(state), state)
            with timed(trace, "ejecucion"):
                trace.herramientas.append("buscar_viajes")
                results = await TOOLS["buscar_viajes"](session, plan)
                trace.candidatos = results.candidates
            message = ("Estas salidas cumplen los filtros. La disponibilidad puede cambiar." if results.cards
                       else "No encontré salidas que cumplan los filtros de la búsqueda.")
            return answer("viajes", message, state, results.cards)
    except InvalidProposal:
        trace.motivo = "propuesta_invalida"
    except ValidationError:
        trace.motivo = "propuesta_invalida"
    except TimeoutError:
        trace.motivo = "presupuesto_tiempo"
    except InferenceBusy:
        trace.inferencias = 0
        trace.motivo = "inferencia_ocupada"
    except (InferenceUnavailable, OSError):
        trace.motivo = "inferencia_no_disponible"
    except SQLAlchemyError:
        trace.motivo = "base_datos"
    details = {"mensaje": _ERROR}
    if show:
        details["diagnostico"] = trace.model_dump()
    if ticket := response_ticket(request, _ERROR, []):
        details["voz_token"] = ticket
    raise HTTPException(503, details if len(details) > 1 else _ERROR)
