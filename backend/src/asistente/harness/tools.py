"""Closed registry of read-only tools, called only by the orchestrator."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from asistente.router import BOGOTA, ViajeAsistente
from compartido.config import settings
from despacho import service as despacho

from .contracts import Plan, Policy


@dataclass
class TripResults:
    candidates: int
    cards: list[ViajeAsistente]


async def cities(session: AsyncSession) -> list[str]:
    return [row.nombre for row in await despacho.listar_ciudades(session, True)]


async def trips(session: AsyncSession, plan: Plan) -> TripResults:
    # The typed plan has passed verification; repeat bounds that must hold on public cards.
    rows = await despacho.buscar_viajes(session, plan.origen, plan.destino, plan.fecha)
    minimum = max(plan.grupo or 1, plan.cupo or 1)
    cards = []
    for row in rows:
        departure = row.fecha_hora_salida.astimezone(BOGOTA)
        if (row.origen, row.destino) != (plan.origen, plan.destino):
            continue
        if (plan.fecha and departure.date() != plan.fecha
                or plan.desde and departure.time() < plan.desde
                or plan.hasta and departure.time() > plan.hasta
                or row.sillas_disponibles < minimum
                or plan.presupuesto is not None and row.tarifa_base > plan.presupuesto):
            continue
        cards.append(ViajeAsistente.model_validate(row))
        if len(cards) == 8:
            break
    return TripResults(len(rows), cards)


def policy(topic: Policy) -> str:
    return {
        "reserva": f"Una reserva temporal dura {settings.reservation_minutes} minutos. El asistente no crea reservas.",
        "cancelacion": "El reembolso depende de la antelación y de las condiciones del pasaje. Consultá la gestión de tu pasaje; este asistente no cancela ni calcula una devolución individual.",
        "disponibilidad": "La disponibilidad refleja el momento de la búsqueda y puede cambiar. Consultar no reserva sillas.",
    }[topic]


TOOLS = {"validar_ciudades": cities, "buscar_viajes": trips, "consultar_politica": policy}
