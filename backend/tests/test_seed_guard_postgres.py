"""Pruebas del contrato de seed_context sobre PostgreSQL 18, sin simular SQL."""

import subprocess
import sys

import psycopg
import pytest
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from helpers import BACKEND_DIR
from test_seed_escenarios import BASE, counters, isolated, runner_env, scratch, snapshot  # noqa: F401

PROBE = """
import sys

sys.path.insert(0, sys.argv.pop(1))
from seed_guard import run_cli, seed_context
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def redirect_connection(other_database):
    # Sólo la conexión física va a otra base; la URL del motor sigue siendo
    # la validada por la guarda. SELECT current_database() no se intercepta.
    import asyncpg
    from sqlalchemy.ext.asyncio import create_async_engine
    from compartido import database

    url = database.engine.url

    async def connect():
        return await asyncpg.connect(host=url.host, port=url.port, user=url.username,
                                     password=url.password, database=other_database)

    database.engine = create_async_engine(url, async_creator=connect)
    database.SessionFactory.configure(bind=database.engine)


async def probe(args):
    base, action, *redirect = args
    if redirect:
        redirect_connection(redirect[0])
    async with seed_context(base, academic=True, dry_run=action == 'read-only', tables=('ciudad',)) as session:
        try:
            key = await session.scalar(text("INSERT INTO ciudad (nombre) VALUES ('Ciudad DEMO') RETURNING id_ciudad"))
            print(f'INSERT: {key}')
            if action == 'rollback':
                await session.execute(text('SELECT 1 / 0'))
        except DBAPIError as exc:
            print(f'SQLSTATE: {exc.orig.sqlstate}')
            raise


raise SystemExit(run_cli(probe, sys.argv[1:]))
"""
TRANSACTION_ERROR = "Falló la transacción de semilla en PostgreSQL."


def run_child(cwd, env, *args, stdin=""):
    result = subprocess.run([sys.executable, *map(str, args)], cwd=cwd, env=env, input=stdin,
                            encoding="utf-8", errors="replace", capture_output=True, timeout=20)
    url = make_url(env["DATABASE_URL"])
    secrets = (url.username, url.password, stdin.strip(), "postgresql://", "postgresql+asyncpg://", "$2b$")
    if any(value and value in stream for value in secrets for stream in (result.stdout, result.stderr)):
        pytest.fail("El proceso hijo mostró datos de conexión o credenciales.", pytrace=False)
    return result


def expect_result(result, code, stdout="", stderr=""):
    assert result.returncode == code
    # No vuelque la salida del proceso hijo en un fallo de comparación.
    if result.stdout != stdout:
        pytest.fail("stdout no coincide con la salida pública esperada", pytrace=False)
    if result.stderr != stderr:
        pytest.fail("stderr no coincide con el diagnóstico público esperado", pytrace=False)


def probe(cwd, env, action, *redirect):
    return run_child(cwd, env, "-c", PROBE, BACKEND_DIR / "scripts", BASE, action, *redirect)


def rejected(result, detail, stdout=""):
    expect_result(result, 1, stdout, f"Error de semilla: {detail}\n")


def open_observer(env, database=BASE):
    url = make_url(env["DATABASE_URL"]).set(drivername="postgresql", database=database)
    return psycopg.connect(url.render_as_string(hide_password=False), autocommit=True, row_factory=dict_row)


def state(db):
    return snapshot(db), counters(db), db.execute("SELECT version_num FROM alembic_version").fetchall()


def migrate(cwd, env, direction, revision):
    result = run_child(cwd, env, "-m", "alembic", "-c", BACKEND_DIR / "alembic.ini", direction, revision)
    assert result.returncode == 0, "No se pudo migrar el PostgreSQL 18 aislado"


@pytest.mark.integration
def test_dry_run_rechaza_insert_con_sqlstate_25006(isolated, scratch):
    db, env = isolated
    before = state(db)
    rejected(probe(scratch, env, "read-only"), TRANSACTION_ERROR, "SQLSTATE: 25006\n")
    assert state(db) == before
    expect_result(probe(scratch, env, "write"), 0, "INSERT: 1\n")  # El mismo INSERT sí era legítimo.
    assert db.execute("SELECT id_ciudad, nombre FROM ciudad").fetchall() == [{"id_ciudad": 1, "nombre": "Ciudad DEMO"}]


@pytest.mark.integration
def test_lock_asesor_y_nowait_ante_un_escritor_externo(isolated, scratch):
    db, env = isolated
    db.execute("INSERT INTO ciudad (nombre) VALUES ('Ciudad previa DEMO')")
    before = state(db)
    with open_observer(env) as writer:
        # Sólo el lock asesor; el escritor no tiene ningún lock de tablas.
        with writer.transaction():
            writer.execute("SELECT pg_advisory_xact_lock(%s)", (int.from_bytes(b"BUS-SEED", "big"),))
            rejected(probe(scratch, env, "write"), "Hay otra semilla en ejecución; no se aplicaron cambios.")
            assert state(db) == before

        with writer.transaction(force_rollback=True):
            # Un UPDATE normal mantiene ROW EXCLUSIVE y no pide el lock asesor.
            writer.execute("UPDATE ciudad SET nombre = 'Cambio externo DEMO' WHERE id_ciudad = 1")
            rejected(probe(scratch, env, "write"),
                     "Hay actividad concurrente en las tablas de semilla; no se aplicaron cambios.")
            assert state(db) == before  # La semilla respondió antes de liberar al escritor.
    assert state(db) == before
    expect_result(probe(scratch, env, "write"), 0, "INSERT: 2\n")


@pytest.mark.integration
def test_rollback_despues_de_un_insert_real(isolated, scratch):
    db, env = isolated
    rows, sequences, version = state(db)
    rejected(probe(scratch, env, "rollback"), TRANSACTION_ERROR, "INSERT: 1\nSQLSTATE: 22012\n")
    assert snapshot(db) == rows
    assert db.execute("SELECT version_num FROM alembic_version").fetchall() == version
    # nextval no es transaccional: sólo avanzó la secuencia de la fila revertida.
    assert counters(db) == [dict(row, last_value=1) if row["sequencename"] == "ciudad_id_ciudad_seq" else row
                            for row in sequences]
    expect_result(probe(scratch, env, "write"), 0, "INSERT: 2\n")
    assert db.execute("SELECT id_ciudad FROM ciudad").fetchall() == [{"id_ciudad": 2}]


@pytest.mark.integration
def test_rechaza_la_base_real_distinta_aunque_este_migrada(isolated, scratch):
    db, env = isolated
    other = "seed_guard_other"
    db.execute("CREATE DATABASE seed_guard_other")
    other_url = make_url(env["DATABASE_URL"]).set(database=other).render_as_string(hide_password=False)
    migrate(scratch, runner_env(DATABASE_URL=other_url, ALEMBIC_DATABASE_URL=other_url), "upgrade", "head")
    with open_observer(env, other) as actual:
        assert actual.execute("SELECT current_database() AS nombre").fetchone() == {"nombre": other}
        primary, alternate = state(db), state(actual)
        assert primary[2] == alternate[2] and primary[2]
        rejected(probe(scratch, env, "write", other), "La base PostgreSQL conectada no coincide con --confirmar-base.")
        assert state(db) == primary and state(actual) == alternate


@pytest.mark.integration
def test_rechaza_migracion_atrasada_sin_intentar_escrituras(isolated, scratch):
    db, env = isolated
    head = state(db)[2]
    migrate(scratch, env, "downgrade", "-1")
    before = state(db)
    assert before[2] and before[2] != head
    rejected(probe(scratch, env, "write"), "Las migraciones de PostgreSQL no están al día con los heads de Alembic.")
    assert state(db) == before
    migrate(scratch, env, "upgrade", "head")
    expect_result(probe(scratch, env, "write"), 0, "INSERT: 1\n")
