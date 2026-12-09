"""Matriz comercial HTTP/SQL sobre PostgreSQL 18; sin pasarelas ni scheduler."""

import asyncio
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy import event, func, select, update
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from cancelaciones import service as cancelaciones
from compartido import utils
from compartido.database import get_session
from despacho import repository as despacho
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from main import app
from pagos import service as pagos
from pagos.models import TransaccionPago
from usuarios.models import Usuario
from ventas import service as ventas
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete

# Los helpers de sesión se importan aquí: el fixture ``fleet`` los usa en tiempo de
# recolección y el fixture del contenedor los importa aparte para no tocar Docker antes.
from helpers import cabecera_de_sesion, sesion_de_prueba  # noqa: E402

pytestmark = pytest.mark.integration
TARIFA = "42750.35"
ADMIN_URL = "/api/admin/viajes"
PUBLIC_URL = "/api/viajes"
OCUPADA = "Una o más sillas ya están reservadas u ocupadas"


@pytest.fixture(scope="module")
def postgres18(tmp_path_factory):
    """Migrar una plantilla; cada caso obtiene su propia BD con commits reales."""
    local = "unix:///var/run/docker.sock"
    identity = f"trip_{uuid4().hex}"
    with pytest.MonkeyPatch.context() as env:
        for name in ("DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "DOCKER_TLS"):
            env.delenv(name, raising=False)
        env.setenv("DOCKER_HOST", local)
        env.setenv("DOCKER_CONFIG", str(tmp_path_factory.mktemp("trip-docker-config")))
        env.setenv("TESTCONTAINERS_HOST_OVERRIDE", "127.0.0.1")
        from helpers import BACKEND_DIR, PostgresContainer

        container = PostgresContainer(
            "postgres:18-alpine", username=identity, password=uuid4().hex,
            dbname=identity,
        ).with_name(identity)
        # El mapeo SDK admite IP + puerto efímero; with_bind_ports sólo admite el puerto.
        container.ports[str(5432)] = ("127.0.0.1", None)
        with container as postgres:
            port = int(postgres.get_exposed_port(5432))
            wrapped = postgres.get_wrapped_container()
            wrapped.reload()
            assert wrapped.attrs["NetworkSettings"]["Ports"]["5432/tcp"] == [
                {"HostIp": "127.0.0.1", "HostPort": str(port)}
            ]
            url = URL.create(
                "postgresql+asyncpg", username=identity, password=postgres.password,
                host="127.0.0.1", port=port, database=identity,
            )
            env.setenv("ALEMBIC_DATABASE_URL", url.render_as_string(hide_password=False))
            command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
            yield url


@pytest.fixture
async def db(postgres18):
    name = f"case_{uuid4().hex}"
    template = postgres18.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(template, autocommit=True) as conn:
        assert 180000 <= conn.info.server_version < 190000
        assert conn.info.dbname == postgres18.database
        conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
            sql.Identifier(name), sql.Identifier(postgres18.database),
        ))
    engine = create_async_engine(postgres18.set(database=name), poolclass=NullPool)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    finally:
        await engine.dispose()


@pytest.fixture
async def api(db, monkeypatch):
    async def isolated_session():
        async with db() as session:
            yield session

    # ASGITransport no inicia el lifespan. Autenticación, routers y transacciones son reales.
    monkeypatch.setitem(app.dependency_overrides, get_session, isolated_session)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
def now(monkeypatch):
    reference = datetime.now(UTC).replace(microsecond=0)
    for module in (utils, pagos, cancelaciones):
        monkeypatch.setattr(module, "utc_now", lambda: reference)
    monkeypatch.setattr(ventas, "datetime", SimpleNamespace(now=lambda tz: reference.astimezone(tz)))
    return reference


@pytest.fixture
async def fleet(db, now):
    async with db() as session, session.begin():
        origin, destination = Ciudad(nombre="Pamplona"), Ciudad(nombre="Cúcuta")
        coach = Bus(placa="T3-001", capacidad=5, sillas=[SillaBus(numero=str(n)) for n in range(1, 6)])
        driver = Conductor(documento="10001", nombre="Conductor T3", licencia="C2-T3")
        users = [Usuario(nombre=role, correo=f"t3-{i}@example.test", password_hash="fixture", rol=role)
                 for i, role in enumerate(("CLIENTE", "CLIENTE", "ADMINISTRADOR"))]
        session.add_all([origin, destination, coach, driver, *users])
        await session.flush()
        sesiones = [sesion_de_prueba(usuario.id_usuario) for usuario in users]
        session.add_all(sesiones)
        routes = [Ruta(id_origen=a.id_ciudad, id_destino=b.id_ciudad, distancia_km=100,
                       duracion_estimada_min=60, tarifa_base=Decimal(TARIFA))
                  for a, b in ((origin, destination), (destination, origin))]
        session.add_all(routes)
    headers = [cabecera_de_sesion(sesion) for sesion in sesiones]

    async def trip(departure=None, *, state="PROGRAMADO", reverse=False):
        departure = departure if departure is not None else now + timedelta(days=3)
        async with db() as session, session.begin():
            row = Viaje(id_ruta=routes[reverse].id_ruta, id_bus=coach.id_bus,
                        id_conductor=driver.id_conductor, estado=state,
                        fecha_hora_salida=departure, fecha_hora_llegada=departure + timedelta(minutes=1))
            session.add(row)
        return row.id_viaje

    seats = [seat.id_silla for seat in coach.sillas]

    async def disable_after(enabled):
        async with db() as session, session.begin():
            await session.execute(update(SillaBus).where(SillaBus.id_silla.in_(seats[enabled:]))
                                  .values(estado="INHABILITADA"))

    return SimpleNamespace(trip=trip, seats=seats, disable_after=disable_after,
                           buyer=headers[0], other=headers[1], admin=headers[2])


def body(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def conflict(response, detail):
    assert body(response, 409) == {"code": "conflicto", "detail": detail}


async def buy(api, headers, trip, seats, **extra):
    return await api.post("/api/compras", headers=headers, json={
        "id_viaje": trip,
        "pasajeros": [{"id_silla": seat, "nombre": "Pasajero T3", "documento": f"1000{seat}", "precio": "0.01"}
                      for seat in seats],
        **extra,
    })


async def pay(api, headers, purchase, *, token="tok_simulado_t3"):
    return await api.post("/api/pagos/simulado", headers=headers, json={
        "id_compra": purchase, "metodo": "TARJETA",
        "tarjeta": {"token_tarjeta": token, "ultimos4": "4242", "franquicia": "VISA"},
    })


async def listings(api, fleet, public, admin):
    for path, headers, expected in ((PUBLIC_URL, {}, public), (ADMIN_URL, fleet.admin, admin)):
        rows = body(await api.get(path, headers=headers))
        assert [(r["id_viaje"], r["sillas_disponibles"]) for r in rows] == expected


async def maps(api, db, fleet, trip, *statuses):
    expected = list(zip(fleet.seats, statuses, strict=True))
    detail = body(await api.get(f"{PUBLIC_URL}/{trip}"))
    assert [(s["id_silla"], s["estado"]) for s in detail["sillas"]] == expected
    assert detail["sillas_disponibles"] == statuses.count("LIBRE")
    async with db() as session:
        assert await despacho.count_disponibles(session, trip) == detail["sillas_disponibles"]
        sales_map = await ventas.consultar_disponibilidad(session, trip)
        assert [(s.id_silla, s.estado) for s in sales_map] == expected


async def counts(db):
    async with db() as session:
        return tuple([await session.scalar(select(func.count()).select_from(model))
                      for model in (Compra, Pasajero, ReservaSilla, Tiquete)])


async def age_hold(db, purchase, expiry, **extra):
    async with db() as session, session.begin():
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == purchase).values(
            fecha_hora_reserva=expiry - timedelta(minutes=10), fecha_hora_expiracion=expiry, **extra,
        ))


async def test_bus_compartido_con_venta_parcial_total_y_sillas_inhabilitadas(api, db, fleet, now):
    await fleet.disable_after(2)
    a = await fleet.trip()
    b = await fleet.trip(now + timedelta(days=4))
    await listings(api, fleet, [(a, 2), (b, 2)], [(a, 2), (b, 2)])
    await maps(api, db, fleet, a, "LIBRE", "LIBRE", *["INHABILITADA"] * 3)
    for n, seat in enumerate(fleet.seats[:2], start=1):
        purchase = body(await buy(api, fleet.buyer, a, [seat]), 201)["id_compra"]
        assert body(await pay(api, fleet.buyer, purchase), 201)["estado"] == "APROBADO"
        assert body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))["reservas"][0]["estado"] == "CONFIRMADA"
        await listings(api, fleet, ([(a, 1)] if n == 1 else []) + [(b, 2)], [(a, 2 - n), (b, 2)])
        await maps(api, db, fleet, a, *["OCUPADA"] * n, *["LIBRE"] * (2 - n), *["INHABILITADA"] * 3)
        await maps(api, db, fleet, b, "LIBRE", "LIBRE", *["INHABILITADA"] * 3)
    assert {(t["id_silla"], t["estado"]) for t in body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))} == {
        (seat, "VENDIDO") for seat in fleet.seats[:2]
    }
    conflict(await buy(api, fleet.other, a, fleet.seats[:1]), OCUPADA)
    conflict(await buy(api, fleet.other, b, fleet.seats[2:3]),
             "Las sillas deben estar habilitadas y pertenecer al bus del viaje")
    assert await counts(db) == (2, 2, 2, 2)


@pytest.mark.parametrize("seconds", [-1, 0], ids=["vencida", "igual-al-corte"])
async def test_lleno_por_reserva_vuelve_al_catalogo_y_admite_recompra(api, db, fleet, now, seconds):
    await fleet.disable_after(1)
    trip = await fleet.trip()
    first = body(await buy(api, fleet.buyer, trip, fleet.seats[:1]), 201)["id_compra"]
    await listings(api, fleet, [], [(trip, 0)])
    await maps(api, db, fleet, trip, "RESERVADA", *["INHABILITADA"] * 4)
    conflict(await buy(api, fleet.other, trip, fleet.seats[:1]), OCUPADA)
    assert await counts(db) == (1, 1, 1, 0)
    await age_hold(db, first, now + timedelta(seconds=seconds))
    await listings(api, fleet, [(trip, 1)], [(trip, 1)])
    await maps(api, db, fleet, trip, "LIBRE", *["INHABILITADA"] * 4)
    second = body(await buy(api, fleet.other, trip, fleet.seats[:1]), 201)["id_compra"]
    assert second != first
    conflict(await pay(api, fleet.buyer, first), "La compra no está pendiente de pago")
    old = body(await api.get(f"/api/compras/{first}", headers=fleet.buyer))
    assert (old["estado"], old["reservas"][0]["estado"]) == ("EXPIRADA", "EXPIRADA")
    assert body(await api.get("/api/mis-tiquetes", headers=fleet.buyer)) == []
    await maps(api, db, fleet, trip, "RESERVADA", *["INHABILITADA"] * 4)
    assert body(await pay(api, fleet.other, second), 201)["estado"] == "APROBADO"
    (ticket,) = body(await api.get("/api/mis-tiquetes", headers=fleet.other))
    assert (ticket["id_compra"], ticket["id_silla"], ticket["estado"]) == (second, fleet.seats[0], "VENDIDO")
    assert await counts(db) == (2, 2, 2, 1)
    await maps(api, db, fleet, trip, "OCUPADA", *["INHABILITADA"] * 4)


async def test_confirmada_sin_tiquete_se_muestra_ocupada_aun_despues_del_corte(api, db, fleet, now):
    await fleet.disable_after(1)
    trip = await fleet.trip()
    purchase = body(await buy(api, fleet.buyer, trip, fleet.seats[:1]), 201)["id_compra"]
    await age_hold(db, purchase, now - timedelta(minutes=1), estado="CONFIRMADA")
    await maps(api, db, fleet, trip, "OCUPADA", *["INHABILITADA"] * 4)
    await listings(api, fleet, [], [(trip, 0)])
    conflict(await buy(api, fleet.other, trip, fleet.seats[:1]), OCUPADA)
    assert await counts(db) == (1, 1, 1, 0)


@pytest.mark.parametrize(("hours", "fail"), [(2, False), (24, False), (24, True)],
                         ids=["justo-2h", "justo-24h", "rollback-reembolso"])
async def test_cancelacion_real_libera_y_conserva_historial(api, db, fleet, now, monkeypatch, hours, fail):
    await fleet.disable_after(1)
    trip = await fleet.trip(now + timedelta(hours=hours))
    purchase = body(await buy(api, fleet.buyer, trip, fleet.seats[:1]), 201)["id_compra"]
    assert body(await pay(api, fleet.buyer, purchase), 201)["estado"] == "APROBADO"
    (ticket,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    assert ticket["estado"] == "VENDIDO"
    await listings(api, fleet, [], [(trip, 0)])
    path = f"/api/cancelaciones/{ticket['id_tiquete']}"
    if fail:
        # Abortar la transacción con el NOT NULL real de transaccion_pago.
        monkeypatch.setattr(cancelaciones, "_referencia_reembolso", lambda: None)
        conflict(await api.post(path, headers=fleet.buyer), "El tiquete ya fue cancelado")
        assert body(await api.get("/api/mis-tiquetes", headers=fleet.buyer)) == [ticket]
        order = body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))
        assert (order["estado"], order["reservas"][0]["estado"]) == ("PAGADA", "CONFIRMADA")
        await listings(api, fleet, [], [(trip, 0)])
        await maps(api, db, fleet, trip, "OCUPADA", *["INHABILITADA"] * 4)
        assert await counts(db) == (1, 1, 1, 1)
        async with db() as session:
            assert await session.scalar(select(func.count()).select_from(TransaccionPago)) == 1
        return
    cancelled = body(await api.post(path, headers=fleet.buyer), 201)
    assert (cancelled["estado"], cancelled["porcentaje_reembolso"], cancelled["monto_reembolso"]) == (
        "PROCESADA", "50.00", "21375.18",
    )
    conflict(await api.post(path, headers=fleet.buyer), "El tiquete no está vigente para cancelación")
    (history,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    assert (history["id_tiquete"], history["id_compra"], history["estado"], history["fecha_cancelacion"],
            history["porcentaje_reembolso"], history["monto_reembolso"]) == (
        ticket["id_tiquete"], purchase, "CANCELADO", cancelled["fecha_hora"], "50.00", "21375.18",
    )
    order = body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))
    assert (order["estado"], order["reservas"][0]["estado"]) == ("PAGADA", "LIBERADA")
    async with db() as session:
        entries = await session.execute(select(TransaccionPago.tipo, TransaccionPago.monto, TransaccionPago.estado))
        assert set(entries.all()) == {("PAGO", Decimal(TARIFA), "APROBADA"),
                                      ("REEMBOLSO", Decimal("21375.18"), "APROBADA")}
    await listings(api, fleet, [(trip, 1)], [(trip, 1)])
    await maps(api, db, fleet, trip, "LIBRE", *["INHABILITADA"] * 4)
    assert body(await buy(api, fleet.other, trip, fleet.seats[:1]), 201)["estado"] == "PENDIENTE_PAGO"
    assert await counts(db) == (2, 2, 2, 1)


async def test_cancelacion_concurrente_no_libera_la_silla_antes_del_commit(api, db, fleet, monkeypatch):
    trip = await fleet.trip()
    seats = fleet.seats[:1]
    first = body(await buy(api, fleet.buyer, trip, seats), 201)["id_compra"]
    assert body(await pay(api, fleet.buyer, first), 201)["estado"] == "APROBADO"
    (ticket,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    path = f"/api/cancelaciones/{ticket['id_tiquete']}"

    locked, release = asyncio.Event(), asyncio.Event()
    get_confirmed = cancelaciones.repository.get_reserva_confirmada

    async def hold_reservation_lock(*args, **kwargs):
        reserva = await get_confirmed(*args, **kwargs)
        assert reserva is not None
        locked.set()
        await release.wait()
        return reserva

    monkeypatch.setattr(cancelaciones.repository, "get_reserva_confirmada", hold_reservation_lock)
    async with asyncio.timeout(15), asyncio.TaskGroup() as group:
        cancellation = group.create_task(api.post(path, headers=fleet.buyer))
        await locked.wait()
        try:
            conflict(await buy(api, fleet.other, trip, seats), OCUPADA)
            assert await counts(db) == (1, 1, 1, 1)
        finally:
            release.set()

    assert body(cancellation.result(), 201)["estado"] == "PROCESADA"
    second = body(await buy(api, fleet.other, trip, seats), 201)["id_compra"]
    assert body(await pay(api, fleet.other, second), 201)["estado"] == "APROBADO"
    (old_ticket,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    (new_ticket,) = body(await api.get("/api/mis-tiquetes", headers=fleet.other))
    assert (old_ticket["id_tiquete"], old_ticket["estado"]) == (ticket["id_tiquete"], "CANCELADO")
    assert (new_ticket["id_compra"], new_ticket["id_silla"], new_ticket["estado"]) == (second, seats[0], "VENDIDO")
    old_order = body(await api.get(f"/api/compras/{first}", headers=fleet.buyer))
    assert old_order["reservas"][0]["estado"] == "LIBERADA"
    assert await counts(db) == (2, 2, 2, 2)


@pytest.mark.parametrize("expired", [False, True], ids=["rechazado", "vencido-al-pagar"])
async def test_pago_sin_exito_no_emite_ni_deja_ocupacion(api, db, fleet, now, expired):
    await fleet.disable_after(1)
    trip = await fleet.trip()
    purchase = body(await buy(api, fleet.buyer, trip, fleet.seats[:1]), 201)["id_compra"]
    if expired:
        await age_hold(db, purchase, now)
        conflict(await pay(api, fleet.buyer, purchase), "La reserva venció antes de completar el pago")
        response = await api.get(f"/api/pagos/{purchase}", headers=fleet.buyer)
        assert body(response, 404) == {"code": "no_encontrado", "detail": "La compra no tiene un pago registrado"}
    else:
        rejected = body(await pay(api, fleet.buyer, purchase, token="tok_RECHAZADO"), 201)
        assert rejected["estado"] == "RECHAZADO"
        assert body(await api.get(f"/api/pagos/{purchase}", headers=fleet.buyer)) == rejected
    old = body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))
    assert (old["estado"], old["reservas"][0]["estado"]) == (
        ("EXPIRADA", "EXPIRADA") if expired else ("RECHAZADA", "LIBERADA")
    )
    await listings(api, fleet, [(trip, 1)], [(trip, 1)])
    await maps(api, db, fleet, trip, "LIBRE", *["INHABILITADA"] * 4)
    assert body(await api.get("/api/mis-tiquetes", headers=fleet.buyer)) == []
    assert body(await buy(api, fleet.other, trip, fleet.seats[:1]), 201)["estado"] == "PENDIENTE_PAGO"
    assert await counts(db) == (2, 2, 2, 0)


async def test_admin_y_limite_estricto_de_salida(api, db, fleet, now):
    expected = [(-60, "PROGRAMADO"), (0, "PROGRAMADO"), (1, "PROGRAMADO"),
                (60, "CANCELADO"), (120, "EN_CURSO"), (180, "FINALIZADO")]
    trips = [await fleet.trip(now + timedelta(minutes=offset), state=state) for offset, state in expected]
    public = body(await api.get(PUBLIC_URL))
    assert [(row["id_viaje"], row["estado"], row["sillas_disponibles"]) for row in public] == [
        (trips[2], "PROGRAMADO", 5)
    ]
    assert body(await api.get(ADMIN_URL), 401) == {"code": "no_autenticado", "detail": "Se requiere iniciar sesión"}
    assert body(await api.get(ADMIN_URL, headers=fleet.buyer), 403) == {
        "code": "sin_permiso", "detail": "Se requiere rol de administrador"
    }
    admin = body(await api.get(ADMIN_URL, headers=fleet.admin))
    assert [(r["id_viaje"], r["estado"], r["sillas_disponibles"]) for r in admin] == [
        (trip, state, 5) for trip, (_, state) in zip(trips, expected, strict=True)
    ]
    for trip, (offset, state) in zip(trips, expected, strict=True):
        if state != "PROGRAMADO" or offset <= 0:
            conflict(await buy(api, fleet.buyer, trip, fleet.seats[:1]),
                     "El viaje ya inició" if state == "PROGRAMADO" else "El viaje debe estar PROGRAMADO")
    assert await counts(db) == (0, 0, 0, 0)


async def test_filtro_bogota_incluye_medianoche_y_ordena_por_salida(api, fleet, now):
    bogota = ZoneInfo("America/Bogota")
    day = now.astimezone(bogota).date() + timedelta(days=3)
    midnight = datetime.combine(day, time(), tzinfo=bogota)
    late = await fleet.trip(midnight + timedelta(hours=12))
    previous = await fleet.trip(midnight - timedelta(minutes=1))
    start = await fleet.trip(midnight)
    reverse = await fleet.trip(midnight + timedelta(hours=1), reverse=True)
    next_day = await fleet.trip(midnight + timedelta(days=1))
    days = [(day - timedelta(days=1), [previous]), (day, [start, late]), (day + timedelta(days=1), [next_day])]
    for date, ids in days:
        params = {"fecha": date.isoformat(), "origen": " pamPLo ", "destino": " Cúc "}
        result = body(await api.get(PUBLIC_URL, params=params))
        assert [row["id_viaje"] for row in result] == ids
    unfiltered = body(await api.get(PUBLIC_URL, params={"fecha": day.isoformat()}))
    assert [row["id_viaje"] for row in unfiltered] == [start, reverse, late]


@pytest.mark.parametrize(("quantity", "total"), [(1, TARIFA), (5, "213751.75")])
async def test_tarifa_decimal_y_total_calculado_en_servidor(api, db, fleet, quantity, total):
    trip = await fleet.trip()
    (listing,) = body(await api.get(PUBLIC_URL))
    detail = body(await api.get(f"{PUBLIC_URL}/{trip}"))
    assert listing["tarifa_base"] == detail["tarifa_base"] == TARIFA
    seats = fleet.seats[:quantity]
    response = body(await buy(api, fleet.buyer, trip, seats, total="0.01", tarifa_base="0.01", precio="0.01"), 201)
    assert (response["total"], response["estado"], response["id_viaje"]) == (total, "PENDIENTE_PAGO", trip)
    assert [(r["id_silla"], r["estado"]) for r in response["reservas"]] == [(seat, "ACTIVA") for seat in seats]
    assert len(response["pasajeros"]) == quantity
    path = f"/api/compras/{response['id_compra']}"
    assert body(await api.get(path, headers=fleet.buyer)) == response
    assert await counts(db) == (1, quantity, quantity, 0)


async def test_dos_compras_concurrentes_en_conexiones_distintas_confirman_solo_una(api, db, fleet):
    trip = await fleet.trip()
    seen = set()
    competing = asyncio.Event()

    def capture(connection, cursor, statement, parameters, context, executemany):
        if "FROM viaje" in statement and ("FOR UPDATE" in statement or "FOR NO KEY UPDATE" in statement):
            seen.add(connection.connection.driver_connection.get_server_pid())
            if len(seen) == 2:
                competing.set()

    async with asyncio.timeout(15), asyncio.TaskGroup() as group:
        async with db() as gate, gate.begin():
            await gate.execute(select(Viaje.id_viaje).where(Viaje.id_viaje == trip).with_for_update())
            engine = gate.bind.sync_engine
            event.listen(engine, "before_cursor_execute", capture)
            try:
                attempts = [group.create_task(buy(api, headers, trip, fleet.seats[:1]))
                            for headers in (fleet.buyer, fleet.other)]
                await competing.wait()
            finally:
                event.remove(engine, "before_cursor_execute", capture)

    assert len(seen) == 2
    results = [attempt.result() for attempt in attempts]
    assert sorted(result.status_code for result in results) == [201, 409]
    (winner, loser) = sorted(results, key=lambda result: result.status_code)
    conflict(loser, OCUPADA)
    won = winner.json()
    headers = fleet.buyer if winner is results[0] else fleet.other
    assert body(await api.get(f"/api/compras/{won['id_compra']}", headers=headers)) == won
    assert await counts(db) == (1, 1, 1, 0)
    await maps(api, db, fleet, trip, "RESERVADA", *["LIBRE"] * 4)


async def test_pago_en_curso_al_vencer_reserva_gana_a_recompra_sin_interbloqueo(api, db, fleet, now, monkeypatch):
    trip = await fleet.trip()
    seats = fleet.seats[:1]
    order = body(await buy(api, fleet.buyer, trip, seats), 201)
    purchase = order["id_compra"]
    expiry = now + timedelta(seconds=1)
    await age_hold(db, purchase, expiry)
    gateway_entered, release_gateway, reclaim_lock = (asyncio.Event() for _ in range(3))
    gateway_calls = 0
    sqlstates = []

    async def simulated_gateway(_):
        nonlocal gateway_calls
        gateway_calls += 1
        gateway_entered.set()
        await release_gateway.wait()
        return True

    def observe_reclaim(connection, cursor, statement, parameters, context, executemany):
        # Para solicitar este bloqueo, la recompra ya bloqueó el viaje y la silla.
        if "FROM compra" in statement and "FOR UPDATE" in statement:
            reclaim_lock.set()

    def observe_db_error(context):
        sqlstates.append(getattr(context.original_exception, "sqlstate", None))

    monkeypatch.setattr(pagos, "_simular_pasarela", simulated_gateway)
    engine = db.kw["bind"].sync_engine
    # Observar el contrato HTTP aunque PostgreSQL aborte cualquiera de las dos transacciones.
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        event.listen(engine, "handle_error", observe_db_error)
        try:
            async with asyncio.timeout(15), asyncio.TaskGroup() as group:
                payment = group.create_task(pay(http, fleet.buyer, purchase))
                await gateway_entered.wait()
                after_expiry = expiry + timedelta(seconds=1)
                monkeypatch.setattr(pagos, "utc_now", lambda: after_expiry)
                monkeypatch.setattr(ventas, "datetime", SimpleNamespace(now=lambda tz: after_expiry.astimezone(tz)))
                event.listen(engine, "before_cursor_execute", observe_reclaim)
                try:
                    replacement = group.create_task(buy(http, fleet.other, trip, seats))
                    await reclaim_lock.wait()
                    release_gateway.set()
                finally:
                    event.remove(engine, "before_cursor_execute", observe_reclaim)
        finally:
            event.remove(engine, "handle_error", observe_db_error)

    paid, reclaimed = payment.result(), replacement.result()
    committed = await counts(db)
    assert (paid.status_code, reclaimed.status_code) == (201, 409), (
        f"Pago {paid.status_code}, recompra {reclaimed.status_code}; "
        f"SQLSTATE={sqlstates}; compras/pasajeros/reservas/tiquetes={committed}"
    )
    conflict(reclaimed, OCUPADA)
    assert body(paid, 201)["estado"] == "APROBADO"
    assert gateway_calls == 1
    assert committed == (1, 1, 1, 1)
    saved = body(await api.get(f"/api/compras/{purchase}", headers=fleet.buyer))
    assert saved["estado"] == "PAGADA"
    assert [(hold["id_silla"], hold["estado"]) for hold in saved["reservas"]] == [(seats[0], "CONFIRMADA")]
    (ticket,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    assert (ticket["id_compra"], ticket["id_viaje"], ticket["id_silla"], ticket["estado"]) == (
        purchase, trip, seats[0], "VENDIDO",
    )
    assert body(await api.get("/api/mis-tiquetes", headers=fleet.other)) == []
    async with db() as session:
        entries = await session.execute(select(TransaccionPago.tipo, TransaccionPago.estado))
        assert entries.all() == [("PAGO", "APROBADA")]
