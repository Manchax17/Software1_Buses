"""Regresión de migración Wompi en PostgreSQL 18 aislado."""

import asyncio
from datetime import timedelta
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError

from compartido.exceptions import ConflictError, PermissionError
from pagos.wompi_models import WompiIntento, WompiTransaccion
from usuarios.models import Usuario
from ventas.models import Compra, ReservaSilla, Tiquete
from test_trip_availability_postgres import postgres18, db, api, now, fleet, buy, pay

import psycopg
import pytest
from sqlalchemy.engine import URL

from helpers import BACKEND_DIR, PostgresContainer, run_alembic


def cabeza_de_migraciones() -> str:
    """Revisión cabeza real del árbol de migraciones, sin fijarla a mano."""

    return ScriptDirectory.from_config(
        Config(str(BACKEND_DIR / "alembic.ini"))
    ).get_current_head()


@pytest.mark.integration
def test_upgrade_preserva_usuario_y_registra_tablas_wompi(monkeypatch, tmp_path):
    for key in ("DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "DOCKER_TLS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DOCKER_HOST", "unix:///var/run/docker.sock")
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path))
    monkeypatch.setenv("TESTCONTAINERS_HOST_OVERRIDE", "127.0.0.1")
    identity = f"wompi_{uuid4().hex}"
    container = PostgresContainer(
        "postgres:18-alpine", username=identity, password=uuid4().hex, dbname=identity
    ).with_name(identity)
    container.ports[str(5432)] = ("127.0.0.1", None)
    with container as postgres:
        port = int(postgres.get_exposed_port(5432))
        url = URL.create(
            "postgresql+asyncpg", username=identity, password=postgres.password,
            host="127.0.0.1", port=port, database=identity,
        )
        async_url = url.render_as_string(hide_password=False)
        dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
        run_alembic(async_url, "upgrade 0004_google_identity")
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("INSERT INTO usuario (nombre, correo, password_hash) VALUES ('Local', 'local@example.com', 'hash')")
            before = conn.execute("SELECT * FROM usuario").fetchall()
            run_alembic(async_url, "upgrade head")
            despues = conn.execute("SELECT * FROM usuario").fetchall()
            # Las migraciones posteriores sólo pueden añadir columnas al final
            # (0007 añade las de bloqueo): los valores ya existentes no cambian.
            assert [fila[: len(before[0])] for fila in despues] == before
            # Y las columnas nuevas traen su valor por defecto, sin tocar las previas.
            assert despues[0][len(before[0]):] == (0, None, 0, None)
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == cabeza_de_migraciones()
            tables = {row[0] for row in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
            )}
            assert {"wompi_intento", "wompi_transaccion", "wompi_incidencia", "wompi_obligacion_reembolso"} <= tables
            user_id = conn.execute("SELECT id_usuario FROM usuario").fetchone()[0]
            compra_id = conn.execute(
                "INSERT INTO compra (id_usuario, total) VALUES (%s, 1000.25) RETURNING id_compra", (user_id,)
            ).fetchone()[0]
            intento_id = conn.execute(
                "INSERT INTO wompi_intento (id_compra, referencia, monto_centavos) "
                "VALUES (%s, 'SANDBOX-1', 100025) RETURNING id_intento", (compra_id,)
            ).fetchone()[0]
            for external, state in (("external-1", "RECHAZADO"), ("external-2", "APROBADO")):
                conn.execute(
                    "INSERT INTO wompi_transaccion (id_intento, id_externo, estado) VALUES (%s, %s, %s)",
                    (intento_id, external, state),
                )
            assert conn.execute("SELECT count(*) FROM wompi_transaccion WHERE id_intento = %s", (intento_id,)).fetchone() == (2,)
            other_compra_id = conn.execute(
                "INSERT INTO compra (id_usuario, total) VALUES (%s, 1000.25) RETURNING id_compra", (user_id,)
            ).fetchone()[0]
            other_id = conn.execute(
                "INSERT INTO wompi_intento (id_compra, referencia, monto_centavos, abierto) "
                "VALUES (%s, 'SANDBOX-OTHER', 100025, false) RETURNING id_intento", (other_compra_id,)
            ).fetchone()[0]
            transaction_id = conn.execute(
                "SELECT id_transaccion FROM wompi_transaccion WHERE id_externo = 'external-2'"
            ).fetchone()[0]
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                conn.execute(
                    "INSERT INTO wompi_obligacion_reembolso (id_intento, id_transaccion, monto_centavos) "
                    "VALUES (%s, %s, 100025)", (other_id, transaction_id)
                )
            with pytest.raises(psycopg.errors.UniqueViolation):
                conn.execute("INSERT INTO wompi_intento (id_compra, referencia, monto_centavos) VALUES (%s, 'SANDBOX-2', 100025)", (compra_id,))
            with pytest.raises(psycopg.errors.UniqueViolation):
                conn.execute("INSERT INTO wompi_transaccion (id_intento, id_externo) VALUES (%s, 'external-1')", (intento_id,))
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute("INSERT INTO wompi_intento (id_compra, referencia, monto_centavos, abierto) VALUES (%s, 'SANDBOX-3', 0, false)", (compra_id,))
            with pytest.raises(AssertionError, match="downgrade descartaría datos financieros Wompi"):
                run_alembic(async_url, "downgrade 0004_google_identity")
            assert conn.execute("SELECT count(*) FROM wompi_transaccion WHERE id_intento = %s", (intento_id,)).fetchone() == (2,)


@pytest.mark.integration
async def test_external_id_128_y_limite_129(db, api, fleet):
    from pagos.wompi_intents import iniciar_intento
    trip = await fleet.trip()
    compra_id = (await buy(api, fleet.buyer, trip, fleet.seats[:1])).json()["id_compra"]
    async with db() as session:
        compra = await session.get(Compra, compra_id)
        user = await session.get(Usuario, compra.id_usuario)
        intento = await iniciar_intento(session, user, compra_id)
        intent_id = intento.id_intento
        session.add(WompiTransaccion(id_intento=intent_id, id_externo="A" * 128))
        await session.commit()
        assert (await session.scalar(select(WompiTransaccion.id_externo))) == "A" * 128
        session.add(WompiTransaccion(id_intento=intent_id, id_externo="B" * 129))
        with pytest.raises(DBAPIError) as error:
            await session.commit()
        assert getattr(error.value.orig, "sqlstate", None) == "22001"
        await session.rollback()
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 1


@pytest.mark.integration
async def test_transaccion_conserva_importe_y_moneda_observados(db, api, fleet):
    from pagos.wompi_intents import iniciar_intento
    trip = await fleet.trip()
    compra_id = (await buy(api, fleet.buyer, trip, fleet.seats[:1])).json()["id_compra"]
    async with db() as session:
        compra = await session.get(Compra, compra_id)
        user = await session.get(Usuario, compra.id_usuario)
        intento = await iniciar_intento(session, user, compra_id)
        intent_id = intento.id_intento
        session.add(WompiTransaccion(id_intento=intent_id, id_externo="observado", monto_centavos=99, moneda="USD"))
        await session.commit()
        transaction = await session.scalar(select(WompiTransaccion).where(WompiTransaccion.id_externo == "observado"))
        assert (transaction.monto_centavos, transaction.moneda) == (99, "USD")
        assert (intento.monto_centavos, intento.moneda, intento.estado_financiero) == (4275035, "COP", "PENDIENTE")
        for cents, currency in ((0, "COP"), (-1, "COP"), (1, "US"), (1, "usd"), (None, "COP"), (1, None)):
            session.add(WompiTransaccion(id_intento=intent_id, id_externo=f"bad-{cents}-{currency}", monto_centavos=cents, moneda=currency))
            with pytest.raises(DBAPIError) as error:
                await session.commit()
            assert getattr(error.value.orig, "sqlstate", None) == "23514"
            await session.rollback()
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 1


@pytest.mark.integration
@pytest.mark.parametrize("financial", ["PENDIENTE", "APROBADO", "CONCILIACION_MANUAL"])
async def test_intento_cerrado_financiero_bloquea_otro(db, api, fleet, financial):
    from pagos.wompi_intents import iniciar_intento
    trip = await fleet.trip()
    compra_id = (await buy(api, fleet.buyer, trip, fleet.seats[:1])).json()["id_compra"]
    async with db() as session:
        compra = await session.get(Compra, compra_id)
        user = await session.get(Usuario, compra.id_usuario)
        intento = await iniciar_intento(session, user, compra_id)
        intent_id = intento.id_intento
        session.add(WompiIntento(id_compra=compra_id, referencia="closed-duplicate", monto_centavos=1,
                                 abierto=False, estado_financiero=financial))
        with pytest.raises(DBAPIError) as error:
            await session.commit()
        assert getattr(error.value.orig, "sqlstate", None) == "23505"
        await session.rollback()
        await session.execute(update(WompiIntento).where(WompiIntento.id_intento == intent_id)
                              .values(abierto=False, estado_financiero=financial))
        await session.commit()
        session.add(WompiIntento(id_compra=compra_id, referencia="new-open", monto_centavos=1))
        with pytest.raises(DBAPIError) as error:
            await session.commit()
        assert getattr(error.value.orig, "sqlstate", None) == "23505"
        await session.rollback()
        assert await session.scalar(select(func.count()).select_from(WompiIntento)) == 1


@pytest.mark.integration
@pytest.mark.parametrize("financial", ["PENDIENTE", "APROBADO", "CONCILIACION_MANUAL"])
async def test_inicio_rechaza_intento_cerrado_incierto(db, api, fleet, financial):
    from pagos.wompi_intents import iniciar_intento
    trip = await fleet.trip()
    compra_id = (await buy(api, fleet.buyer, trip, fleet.seats[:1])).json()["id_compra"]
    async with db() as session:
        compra = await session.get(Compra, compra_id)
        user = await session.get(Usuario, compra.id_usuario)
        owner_id = user.id_usuario
        intento = await iniciar_intento(session, user, compra_id)
        await session.execute(update(WompiIntento).where(WompiIntento.id_intento == intento.id_intento)
                              .values(abierto=False, estado_financiero=financial))
        await session.commit()
        user = await session.get(Usuario, owner_id)
        with pytest.raises(ConflictError):
            await iniciar_intento(session, user, compra_id)
        assert await session.scalar(select(func.count()).select_from(WompiIntento)) == 1


@pytest.mark.integration
async def test_inicio_concurrente_y_rechazo_de_transaccion_no_libera(db, api, fleet):
    from pagos.wompi_intents import iniciar_intento
    trip = await fleet.trip()
    compra_id = (await buy(api, fleet.buyer, trip, fleet.seats[:1])).json()["id_compra"]

    async def start():
        async with db() as session:
            compra = await session.get(Compra, compra_id)
            user = await session.get(Usuario, compra.id_usuario)
            intent = await iniciar_intento(session, user, compra_id)
            return intent.id_intento, intent.referencia, intent.monto_centavos

    results = await asyncio.gather(start(), start())
    assert results[0] == results[1]
    intent_id, referencia, cents = results[0]
    assert referencia.startswith("WOMPI-") and cents == 4275035
    async with db() as session:
        session.add(WompiTransaccion(id_intento=intent_id, id_externo="declined-id", estado="RECHAZADO"))
        await session.commit()
    assert await start() == results[0]
    response = await pay(api, fleet.buyer, compra_id)
    assert response.status_code == 409
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiIntento)) == 1
        assert await session.scalar(select(func.count()).select_from(Tiquete)) == 0
        await session.execute(update(WompiIntento).where(WompiIntento.id_intento == intent_id).values(estado_financiero="APROBADO"))
        await session.commit()
    with pytest.raises(ConflictError):
        await start()


@pytest.mark.integration
async def test_inicio_propietario_y_reserva_vencida(db, api, fleet, now):
    from pagos.wompi_intents import iniciar_intento
    trip = await fleet.trip()
    compra_id = (await buy(api, fleet.buyer, trip, fleet.seats[:1])).json()["id_compra"]
    async with db() as session:
        compra = await session.get(Compra, compra_id)
        owner_id = compra.id_usuario
        other = await session.scalar(select(Usuario).where(Usuario.id_usuario != owner_id).order_by(Usuario.id_usuario))
        with pytest.raises(PermissionError):
            await iniciar_intento(session, other, compra_id)
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == compra_id).values(fecha_hora_reserva=now-timedelta(minutes=20), fecha_hora_expiracion=now-timedelta(minutes=10)))
        await session.commit()
        user = await session.get(Usuario, owner_id)
        with pytest.raises(ConflictError):
            await iniciar_intento(session, user, compra_id)
        assert await session.scalar(select(func.count()).select_from(WompiIntento)) == 0


@pytest.mark.integration
async def test_carrera_simulador_e_inicio_no_confirma_ambos(db, api, fleet):
    from pagos.wompi_intents import iniciar_intento
    trip = await fleet.trip()
    compra_id = (await buy(api, fleet.buyer, trip, fleet.seats[:1])).json()["id_compra"]
    async def start():
        async with db() as session:
            compra = await session.get(Compra, compra_id)
            user = await session.get(Usuario, compra.id_usuario)
            try:
                return await iniciar_intento(session, user, compra_id)
            except ConflictError:
                return None
    intent, response = await asyncio.gather(start(), pay(api, fleet.buyer, compra_id))
    assert (intent is not None, response.status_code) in ((True, 409), (False, 201))
    async with db() as session:
        intents = await session.scalar(select(func.count()).select_from(WompiIntento))
        tickets = await session.scalar(select(func.count()).select_from(Tiquete))
        assert (intents, tickets) in ((1, 0), (0, 1))
