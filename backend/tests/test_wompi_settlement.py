"""Conciliación Wompi contra PostgreSQL real y compras HTTP."""

import pytest
from sqlalchemy import func, select

from pagos.wompi_client import Transaction
from pagos.wompi_intents import iniciar_intento
from pagos.wompi_models import WompiIncidencia, WompiObligacionReembolso, WompiTransaccion
from usuarios.models import Usuario
from ventas.models import Compra
from test_trip_availability_postgres import postgres18, db, api, now, fleet, buy, body, age_hold

pytestmark = pytest.mark.integration


async def start(db, api, fleet):
    trip = await fleet.trip()
    purchase = body(await buy(api, fleet.buyer, trip, fleet.seats[:1]), 201)["id_compra"]
    async with db() as session:
        order = await session.get(Compra, purchase)
        user = await session.get(Usuario, order.id_usuario)
        intent = await iniciar_intento(session, user, purchase)
        return purchase, intent.referencia, intent.monto_centavos


async def test_approved_repeated_and_second_charge(db, api, fleet):
    from pagos.wompi_settlement import conciliar

    purchase, reference, amount = await start(db, api, fleet)
    first = Transaction("first", reference, "APPROVED", amount, "COP")
    await conciliar(db, first)
    await conciliar(db, first)
    await conciliar(db, Transaction("second", reference, "APPROVED", amount, "COP"))
    order = body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))
    assert (order["estado"], order["reservas"][0]["estado"]) == ("PAGADA", "CONFIRMADA")
    assert len(body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))) == 1
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 2
        assert await session.scalar(select(func.count()).select_from(WompiIncidencia)) == 1
        obligations = (await session.scalars(select(WompiObligacionReembolso))).all()
        assert len(obligations) == 1
        assert (obligations[0].monto_centavos, obligations[0].estado) == (amount, "PENDIENTE")


async def test_approved_after_expiry_records_obligation_without_tickets(db, api, fleet, now):
    from pagos.wompi_settlement import conciliar

    purchase, reference, amount = await start(db, api, fleet)
    await age_hold(db, purchase, now)
    await conciliar(db, Transaction("late", reference, "APPROVED", amount, "COP"))
    await conciliar(db, Transaction("late", reference, "APPROVED", amount, "COP"))
    assert body(await api.get("/api/mis-tiquetes", headers=fleet.buyer)) == []
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 1
        assert await session.scalar(select(func.count()).select_from(WompiIncidencia)) == 1
        obligations = (await session.scalars(select(WompiObligacionReembolso))).all()
        assert len(obligations) == 1
        assert (obligations[0].monto_centavos, obligations[0].estado) == (amount, "PENDIENTE")
