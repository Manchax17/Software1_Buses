"""Conciliación Wompi contra PostgreSQL real y compras HTTP."""

import asyncio

import pytest
from sqlalchemy import func, select

from compartido.enums import EstadoCompra
from pagos.wompi_client import Transaction
from pagos.wompi_intents import iniciar_intento
from pagos.wompi_models import (
    WompiIncidencia,
    WompiIntento,
    WompiObligacionReembolso,
    WompiTransaccion,
)
from usuarios.models import Usuario
from ventas.models import Compra, Tiquete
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


async def test_cobros_aprobados_simultaneos_con_ids_distintos(db, api, fleet):
    """Dos cobros aprobados de la misma referencia en paralelo: una sola emisión."""
    from pagos.wompi_settlement import conciliar

    purchase, reference, amount = await start(db, api, fleet)
    first = Transaction("first", reference, "APPROVED", amount, "COP")
    second = Transaction("second", reference, "APPROVED", amount, "COP")
    # Sesiones independientes: cada llamada abre y cierra la suya.
    resultados = await asyncio.gather(conciliar(db, first), conciliar(db, second))
    # Una llamada emite y la otra registra el cobro extra; ninguna falla.
    assert sorted(resultados) == ["COBRO_ADICIONAL", "EMITIDO"]
    extra_id = "first" if resultados[0] == "COBRO_ADICIONAL" else "second"
    order = body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))
    assert (order["estado"], order["reservas"][0]["estado"]) == ("PAGADA", "CONFIRMADA")
    assert len(body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))) == 1
    async with db() as session:
        filas = (await session.scalars(select(WompiTransaccion))).all()
        por_externo = {fila.id_externo: fila for fila in filas}
        assert set(por_externo) == {"first", "second"}
        # Cada fila conserva el importe y la moneda observados en el proveedor.
        assert sorted((f.monto_centavos, f.moneda, f.estado) for f in filas) == [
            (amount, "COP", "APROBADO"), (amount, "COP", "APROBADO")]
        assert await session.scalar(select(func.count()).select_from(Tiquete).where(
            Tiquete.id_compra == purchase)) == 1
        (incidencia,) = (await session.scalars(select(WompiIncidencia))).all()
        (obligacion,) = (await session.scalars(select(WompiObligacionReembolso))).all()
        extra = por_externo[extra_id]
        assert incidencia.id_transaccion == extra.id_transaccion
        assert incidencia.motivo == "Cobro aprobado adicional sobre la misma referencia"
        assert (obligacion.id_transaccion, obligacion.monto_centavos, obligacion.estado) == (
            extra.id_transaccion, amount, "PENDIENTE")
        intent = await session.scalar(select(WompiIntento))
        assert (intent.estado_financiero, intent.estado_operativo) == ("APROBADO", "EMITIDO")
        compra = await session.get(Compra, purchase)
        assert compra.estado == EstadoCompra.PAGADA


async def test_cobros_aprobados_simultaneos_con_el_mismo_id(db, api, fleet):
    """El mismo cobro conciliado dos veces en paralelo: una fila y una emisión."""
    from pagos.wompi_settlement import conciliar

    purchase, reference, amount = await start(db, api, fleet)
    mismo = Transaction("same", reference, "APPROVED", amount, "COP")
    resultados = await asyncio.gather(conciliar(db, mismo), conciliar(db, mismo))
    assert sorted(resultados) == ["EMITIDO", "REPETIDA"]
    order = body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))
    assert (order["estado"], order["reservas"][0]["estado"]) == ("PAGADA", "CONFIRMADA")
    assert len(body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))) == 1
    async with db() as session:
        (fila,) = (await session.scalars(select(WompiTransaccion))).all()
        assert (fila.id_externo, fila.estado, fila.monto_centavos, fila.moneda) == (
            "same", "APROBADO", amount, "COP")
        assert await session.scalar(select(func.count()).select_from(Tiquete).where(
            Tiquete.id_compra == purchase)) == 1
        # El mismo cobro no es un cobro adicional: sin incidencia ni obligación.
        assert await session.scalar(select(func.count()).select_from(WompiIncidencia)) == 0
        assert await session.scalar(select(func.count()).select_from(WompiObligacionReembolso)) == 0
        intent = await session.scalar(select(WompiIntento))
        assert (intent.estado_financiero, intent.estado_operativo, intent.abierto) == (
            "APROBADO", "EMITIDO", False)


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
