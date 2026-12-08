"""Public seed guard contract, without real dotenv, credentials, or PostgreSQL."""

import argparse
import asyncio
import io
import sys
import warnings
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from seed_guard import SeedError, read_password, run_cli, seed_context


IDENTITY = "SELECT current_database()"
HEADS = "SELECT version_num FROM public.alembic_version"
ADVISORY = "SELECT pg_catalog.pg_try_advisory_xact_lock(:lock_key)"
TABLES = "LOCK TABLE public.ciudad, public.viaje IN SHARE ROW EXCLUSIVE MODE NOWAIT"
TARGET = "postgresql+asyncpg://isolated-seeds:5433/transporte_demo"


@pytest.fixture
def workspace():
    with TemporaryDirectory() as directory:
        yield Path(directory)


@pytest.fixture
def target(monkeypatch, workspace):
    cwd = workspace / "cwd"
    cwd.mkdir()
    with monkeypatch.context() as patch:
        patch.chdir(cwd)
        config = import_module("compartido.config")
    monkeypatch.setenv("SEED_DB_MODE", "academica")
    monkeypatch.setenv("SEED_DB_HOST", "isolated-seeds")
    monkeypatch.setenv("SEED_DB_NAME", "transporte_demo")
    settings = SimpleNamespace(
        async_database_url=TARGET, environment="testing", scheduler_enabled=False,
        model_fields_set={"database_url", "environment", "scheduler_enabled"},
    )
    monkeypatch.setattr(config, "settings", settings)
    # Compute expectations from the files too, so adding a new migration does
    # not invalidate tests. An alternate graph below protects against a pin.
    migration_path = Path(__file__).resolve().parents[1] / "alembic"
    heads = ScriptDirectory(str(migration_path)).get_heads()
    return settings, heads


@pytest.mark.parametrize("explicit", [{}, {"environment": "test"}, {
    "database_url": "postgresql+asyncpg://localhost/transporte_db",
}])
def test_implicit_application_target_is_not_authorized(explicit, monkeypatch, workspace, capsys):
    from compartido import config

    monkeypatch.chdir(workspace)
    for name in ("DATABASE_URL", "DATABASE_HOST", "ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SEED_DB_MODE", "operativa")
    monkeypatch.setenv("SEED_DB_HOST", "localhost")
    monkeypatch.setenv("SEED_DB_NAME", "transporte_db")
    monkeypatch.setattr(config, "settings", config.Settings(_env_file=None, scheduler_enabled=False, **explicit))

    async def validate_target(args):
        from seed_guard import _validated_url

        _validated_url(args.confirmar_base, academic=False)

    assert run_cli(validate_target, argparse.Namespace(confirmar_base="transporte_db")) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Error de semilla: Defina explícitamente DATABASE_URL y ENVIRONMENT.\n"


@pytest.fixture
def database(target, monkeypatch):
    settings, heads = target
    calls = []
    db = ModuleType("compartido.database")
    db.calls = calls
    db.identity = "transporte_demo"
    db.heads = heads
    db.advisory = True
    db.failure_at = None
    db.failure = None
    db.bind = SimpleNamespace(
        url=make_url(settings.async_database_url), echo=True,
        sync_engine=SimpleNamespace(hide_parameters=False),
    )

    class Session:
        bind = db.bind

        async def execute(self, statement, params=None):
            sql = str(statement)
            calls.append((sql, params))
            assert self.bind.echo is False
            assert self.bind.sync_engine.hide_parameters is True
            if sql == db.failure_at:
                raise db.failure
            if sql == HEADS:
                return SimpleNamespace(scalars=lambda: db.heads)
            return None

        async def scalar(self, statement, params=None):
            await self.execute(statement, params)
            return {IDENTITY: db.identity, ADVISORY: db.advisory}[str(statement)]

    @asynccontextmanager
    async def begin():
        calls.append(("begin", None))
        try:
            yield Session()
        except BaseException:
            calls.append(("rollback", None))
            raise
        else:
            calls.append(("commit", None))

    async def dispose_engine():
        db.disposal_loop = asyncio.get_running_loop()
        calls.append(("dispose", None))

    db.SessionFactory = SimpleNamespace(begin=begin)
    db.dispose_engine = dispose_engine
    monkeypatch.setitem(sys.modules, db.__name__, db)
    return db


def cli(capsys, *, name="transporte_demo", academic=True, dry_run=False,
        tables=("viaje", "ciudad", "viaje"), fixture=None, deployed_demo=False):
    args = argparse.Namespace(confirmar_base=name)

    async def seed(options):
        async with seed_context(options.confirmar_base, academic=academic, dry_run=dry_run,
                                tables=tables, deployed_demo=deployed_demo) as session:
            if fixture is not None:
                await fixture(session)
        return 0

    code = run_cli(seed, args)
    return code, *capsys.readouterr()


@pytest.mark.parametrize(("key", "value"), [
    ("SEED_DB_MODE", None), ("SEED_DB_MODE", "ACADEMICA"),
    ("SEED_DB_MODE", "operativa"), ("SEED_DB_HOST", None),
    ("SEED_DB_HOST", "wrong-host"), ("SEED_DB_NAME", None),
    ("SEED_DB_NAME", "wrong_database"),
])
def test_requires_matching_explicit_seed_metadata(key, value, database, monkeypatch, capsys):
    if value is None:
        monkeypatch.delenv(key)
    else:
        monkeypatch.setenv(key, value)
    assert cli(capsys) == (
        1, "", "Error de semilla: El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, "
        "SEED_DB_NAME y --confirmar-base.\n",
    )
    assert database.calls == [("dispose", None)]


@pytest.mark.parametrize(("options", "detail"), [
    ({"name": "other"}, "El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, "
     "SEED_DB_NAME y --confirmar-base."),
    ({"tables": ("usuario; SELECT 1",)}, "La lista de tablas de semilla no es válida."),
    ({"tables": ("token_recuperacion",)}, "La lista de tablas de semilla no es válida."),
    ({"tables": ()}, "La lista de tablas de semilla no es válida."),
])
def test_rejects_confirmation_or_unsupported_lock_before_transaction(database, capsys, options, detail):
    assert cli(capsys, **options) == (1, "", f"Error de semilla: {detail}\n")
    assert database.calls == [("dispose", None)]


@pytest.mark.parametrize("environment", ["staging-unknown", ""])
def test_rejects_unknown_app_environment(target, database, capsys, environment):
    target[0].environment = environment
    assert cli(capsys) == (1, "", "Error de semilla: El entorno no está permitido para semillas.\n")
    assert database.calls == [("dispose", None)]


def test_rejects_scheduler_even_in_dry_run(target, database, capsys):
    target[0].scheduler_enabled = True
    assert cli(capsys, dry_run=True) == (
        1, "", "Error de semilla: Se requiere SCHEDULER_ENABLED=false.\n",
    )
    assert database.calls == [("dispose", None)]


@pytest.mark.parametrize(("raw_url", "host"), [
    ("sqlite:///:memory:", "isolated-seeds"),
    ("postgresql+asyncpg://isolated-seeds:invalid/transporte_demo", "isolated-seeds"),
    (TARGET + "?host=other:5432&host=isolated-seeds:5433", "isolated-seeds"),
    (TARGET + "?database=otra", "isolated-seeds"),
    (TARGET + "?", "isolated-seeds"),
    ("postgresql+asyncpg://first,second/transporte_demo", "first,second"),
    ("postgresql+asyncpg:///transporte_demo", "isolated-seeds"),
])
def test_rejects_unsupported_url_before_transaction(raw_url, host, target, database, monkeypatch, capsys):
    target[0].async_database_url = raw_url
    monkeypatch.setenv("SEED_DB_HOST", host)
    assert cli(capsys) == (
        1, "", "Error de semilla: Se requiere una URL PostgreSQL asyncpg de un solo host sin parámetros.\n",
    )
    assert database.calls == [("dispose", None)]


@pytest.mark.parametrize("academic", [True, False])
def test_demo_database_is_exclusive_to_academic_mode(academic, target, database, monkeypatch, capsys):
    name = "otra_base" if academic else "transporte_demo"
    monkeypatch.setenv("SEED_DB_MODE", "academica" if academic else "operativa")
    monkeypatch.setenv("SEED_DB_NAME", name)
    target[0].async_database_url = TARGET.replace("transporte_demo", name)
    assert cli(capsys, academic=academic, name=name) == (
        1, "", "Error de semilla: transporte_demo es exclusiva y obligatoria para el modo académico.\n",
    )
    assert database.calls == [("dispose", None)]


@pytest.mark.parametrize("environment", ["local", "test", "development", "production"])
def test_operational_targets_use_effective_host_override(environment, monkeypatch, database, capsys):
    config = import_module("compartido.config")
    settings = config.Settings(
        _env_file=None, database_url="postgresql://original-host/bootstrap_db",
        database_host="isolated-seeds", environment=environment, scheduler_enabled=False,
    )
    monkeypatch.setattr(config, "settings", settings)
    monkeypatch.setenv("SEED_DB_MODE", "operativa")
    monkeypatch.setenv("SEED_DB_NAME", "bootstrap_db")
    database.identity = "bootstrap_db"
    database.bind.url = make_url(settings.async_database_url)
    assert cli(capsys, name="bootstrap_db", academic=False, dry_run=True) == (0, "", "")


def test_dry_run_first_statement_is_read_only_and_does_not_lock(database, capsys):
    assert cli(capsys, dry_run=True, tables=()) == (0, "", "")
    assert database.calls == [(sql, None) for sql in (
        "begin", "SET TRANSACTION READ ONLY", "SET LOCAL search_path TO public",
        IDENTITY, HEADS, "commit", "dispose",
    )]


def test_write_locks_before_fixture_and_disposes_on_the_same_loop(database, capsys):
    async def fixture(session):
        database.work_loop = asyncio.get_running_loop()
        await session.execute("fixture")

    assert cli(capsys, fixture=fixture) == (0, "", "")
    assert [sql for sql, _ in database.calls] == [
        "begin", "SET LOCAL search_path TO public", IDENTITY, ADVISORY, HEADS, TABLES,
        "fixture", "commit", "dispose",
    ]
    assert isinstance(database.calls[3][1]["lock_key"], int)
    assert database.work_loop is database.disposal_loop


def test_rejects_session_bound_to_another_url(database, capsys):
    database.bind.url = make_url(TARGET.replace("isolated-seeds", "other-host"))
    assert cli(capsys) == (
        1, "", "Error de semilla: La sesión no está vinculada a la URL PostgreSQL validada.\n",
    )
    assert database.calls == [(sql, None) for sql in ("begin", "rollback", "dispose")]


@pytest.mark.parametrize(("field", "value", "last_sql", "detail"), [
    ("identity", "otra", IDENTITY, "La base PostgreSQL conectada no coincide con --confirmar-base."),
    ("heads", [], HEADS, "Las migraciones de PostgreSQL no están al día con los heads de Alembic."),
    ("heads", ["unknown-revision"], HEADS, "Las migraciones de PostgreSQL no están al día con los heads de Alembic."),
    ("advisory", False, ADVISORY, "Hay otra semilla en ejecución; no se aplicaron cambios."),
])
def test_rejected_db_checks_roll_back_without_running_fixture(database, capsys, field, value, last_sql, detail):
    setattr(database, field, value)

    async def fixture(session):
        pytest.fail("Se alcanzó la escritura de fixtures")

    assert cli(capsys, fixture=fixture) == (1, "", f"Error de semilla: {detail}\n")
    assert [sql for sql, _ in database.calls][-3:] == [last_sql, "rollback", "dispose"]


def test_checks_all_heads_from_migration_files(database, monkeypatch, workspace, capsys):
    seed_guard = import_module("seed_guard")
    versions = workspace / "alembic" / "versions"
    versions.mkdir(parents=True)
    for head in ("test_branch_a", "test_branch_b"):
        (versions / f"{head}.py").write_text(f"revision = {head!r}\ndown_revision = None\n")
    monkeypatch.setattr(seed_guard, "__file__", str(workspace / "scripts" / "seed_guard.py"))
    database.heads = ["test_branch_b", "test_branch_a"]
    assert cli(capsys, dry_run=True) == (0, "", "")
    database.heads = ["test_branch_a"]
    assert cli(capsys, dry_run=True) == (
        1, "", "Error de semilla: Las migraciones de PostgreSQL no están al día con los heads de Alembic.\n",
    )


@pytest.mark.parametrize(("statement", "sqlstate", "detail"), [
    (IDENTITY, "08001", "No se pudo verificar la conexión a PostgreSQL."),
    (HEADS, "42P01", "No se pudo verificar alembic_version; compruebe las migraciones."),
    (TABLES, "55P03", "Hay actividad concurrente en las tablas de semilla; no se aplicaron cambios."),
    ("fixture", "23505", "Falló la transacción de semilla en PostgreSQL."),
])
def test_database_errors_are_controlled_and_rollback(database, capsys, statement, sqlstate, detail):
    class FakeDriverError(Exception):
        pass

    error = FakeDriverError("synthetic-driver-diagnostic")
    error.sqlstate = sqlstate
    database.failure_at = statement
    database.failure = DBAPIError(statement, {"token": "synthetic-sensitive-parameter"}, error)

    async def fixture(session):
        await session.execute("fixture")

    assert cli(capsys, fixture=fixture) == (1, "", f"Error de semilla: {detail}\n")
    assert [sql for sql, _ in database.calls][-3:] == [statement, "rollback", "dispose"]


def test_unexpected_cli_failure_does_not_render_exception(database, capsys):
    async def seed(_):
        raise ValueError("postgresql://redaction-canary@invalid/example")

    assert run_cli(seed, None) == 1
    assert capsys.readouterr() == ("", "Error de semilla: La operación no se pudo completar.\n")
    assert database.calls == [("dispose", None)]


@pytest.mark.parametrize("value", ["a" * 16, "é" * 36, "a" * 72, " " + "x" * 16 + " "])
def test_reads_password_from_stdin_verbatim_except_line_ending(value, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(value + "\r\n"))
    assert read_password(from_stdin=True) == value
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("value", ["", "a" * 15, "a" * 73, "é" * 37])
def test_rejects_missing_or_out_of_bounds_password(value, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(value + "\n"))
    with pytest.raises(SeedError) as info:
        read_password(from_stdin=True)
    assert str(info.value) == "La contraseña requiere al menos 16 caracteres y como máximo 72 bytes UTF-8."
    assert capsys.readouterr() == ("", "")


def test_stdin_flag_never_reads_a_terminal_that_could_echo(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    with pytest.raises(SeedError) as info:
        read_password(from_stdin=True)
    assert str(info.value) == "--password-stdin requiere una entrada no interactiva."
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("matches", [True, False])
def test_interactive_password_requires_getpass_confirmation(matches, monkeypatch, capsys):
    password = "a" * 20
    answers = iter((password, password if matches else "b" * 20))
    prompts = []

    def prompt(text):
        prompts.append(text)
        return next(answers)

    monkeypatch.setattr("getpass.getpass", prompt)
    if matches:
        assert read_password(from_stdin=False) == password
    else:
        with pytest.raises(SeedError) as info:
            read_password(from_stdin=False)
        assert str(info.value) == "Las contraseñas no coinciden."
    assert prompts == ["Contraseña: ", "Confirme la contraseña: "]
    assert capsys.readouterr() == ("", "")


def test_getpass_does_not_fall_back_to_echo(monkeypatch, capsys):
    from getpass import GetPassWarning

    def no_secret_terminal(_):
        warnings.warn("would echo", GetPassWarning)
        pytest.fail("GetPassWarning must prevent reading with echo")

    monkeypatch.setattr("getpass.getpass", no_secret_terminal)
    with pytest.raises(SeedError) as info:
        read_password(from_stdin=False)
    assert str(info.value) == "No se pudo leer una contraseña sin eco."
    assert capsys.readouterr() == ("", "")


# --- Modalidad demo-desplegada -------------------------------------------------

PROD_TARGET = TARGET.replace("transporte_demo", "transporte_prod")
MISSING_AUTH = "La modalidad desplegada requiere SEED_DEPLOYED_DEMO_AUTORIZADA=true."
WOMPI_NOT_SANDBOX = (
    "La modalidad desplegada exige WOMPI_ENVIRONMENT=sandbox cuando WOMPI_ENABLED=true."
)


@pytest.fixture
def deployed(target, database, monkeypatch):
    settings, _ = target
    monkeypatch.setenv("SEED_DB_MODE", "demo-desplegada")
    monkeypatch.setenv("SEED_DB_NAME", "transporte_prod")
    monkeypatch.setenv("SEED_DEPLOYED_DEMO_AUTORIZADA", "true")
    settings.async_database_url = PROD_TARGET
    database.identity = "transporte_prod"
    database.bind.url = make_url(PROD_TARGET)
    return settings, database


def cli_desplegada(capsys, **options):
    options.setdefault("name", "transporte_prod")
    options.setdefault("academic", False)
    options.setdefault("deployed_demo", True)
    options.setdefault("tables", ("ciudad", "ruta", "bus", "silla_bus", "conductor", "viaje"))
    return cli(capsys, **options)


@pytest.mark.parametrize("valor", [None, "", "false", "1", "autorizada"])
def test_desplegada_requires_its_own_authorization(valor, deployed, monkeypatch, capsys):
    if valor is None:
        monkeypatch.delenv("SEED_DEPLOYED_DEMO_AUTORIZADA")
    else:
        monkeypatch.setenv("SEED_DEPLOYED_DEMO_AUTORIZADA", valor)
    assert cli_desplegada(capsys) == (1, "", f"Error de semilla: {MISSING_AUTH}\n")
    assert deployed[1].calls == [("dispose", None)]


@pytest.mark.parametrize("valor", ["true", " TRUE ", "True"])
def test_desplegada_accepts_the_authorization_case_insensitively(valor, deployed, monkeypatch, capsys):
    monkeypatch.setenv("SEED_DEPLOYED_DEMO_AUTORIZADA", valor)
    assert cli_desplegada(capsys) == (0, "", "")
    assert deployed[1].calls[0] == ("begin", None)


@pytest.mark.parametrize("entorno", ["production", "prod", "local", ""])
def test_desplegada_rejects_wompi_outside_sandbox(entorno, deployed, capsys):
    settings, database = deployed
    settings.wompi_enabled = True
    settings.wompi_environment = entorno
    assert cli_desplegada(capsys) == (1, "", f"Error de semilla: {WOMPI_NOT_SANDBOX}\n")
    assert database.calls == [("dispose", None)]


def test_desplegada_accepts_wompi_enabled_in_sandbox(deployed, capsys):
    settings, _ = deployed
    settings.wompi_enabled = True
    settings.wompi_environment = " Sandbox "
    assert cli_desplegada(capsys) == (0, "", "")


def test_desplegada_ignores_wompi_when_disabled(deployed, capsys):
    settings, _ = deployed
    settings.wompi_enabled = False
    settings.wompi_environment = "production"
    assert cli_desplegada(capsys) == (0, "", "")


def test_desplegada_rejects_the_academic_database(deployed, monkeypatch, capsys):
    settings, database = deployed
    monkeypatch.setenv("SEED_DB_NAME", "transporte_demo")
    settings.async_database_url = TARGET
    database.identity = "transporte_demo"
    database.bind.url = make_url(TARGET)
    assert cli_desplegada(capsys, name="transporte_demo") == (
        1, "", "Error de semilla: transporte_demo es exclusiva y obligatoria para el modo académico.\n",
    )
    assert database.calls == [("dispose", None)]


@pytest.mark.parametrize(("key", "value"), [
    ("SEED_DB_MODE", "academica"), ("SEED_DB_MODE", "operativa"),
    ("SEED_DB_HOST", "otro-host"), ("SEED_DB_NAME", "otra_base"),
])
def test_desplegada_requires_matching_destination_metadata(key, value, deployed, monkeypatch, capsys):
    monkeypatch.setenv(key, value)
    assert cli_desplegada(capsys) == (
        1, "", "Error de semilla: El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, "
        "SEED_DB_NAME y --confirmar-base.\n",
    )
    assert deployed[1].calls == [("dispose", None)]


def test_desplegada_rejects_another_confirmation_name(deployed, capsys):
    assert cli_desplegada(capsys, name="transporte_prod_otra") == (
        1, "", "Error de semilla: El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, "
        "SEED_DB_NAME y --confirmar-base.\n",
    )
    assert deployed[1].calls == [("dispose", None)]


def test_desplegada_rejects_an_active_scheduler(deployed, capsys):
    settings, database = deployed
    settings.scheduler_enabled = True
    assert cli_desplegada(capsys, dry_run=True) == (
        1, "", "Error de semilla: Se requiere SCHEDULER_ENABLED=false.\n",
    )
    assert database.calls == [("dispose", None)]


def test_desplegada_dry_run_is_read_only(deployed, capsys):
    assert cli_desplegada(capsys, dry_run=True) == (0, "", "")
    consultas = [sql for sql, _ in deployed[1].calls]
    assert "SET TRANSACTION READ ONLY" in consultas
    assert not any(consulta.startswith("LOCK TABLE") for consulta in consultas)


def test_desplegada_authorization_does_not_unlock_the_academic_mode(target, database, monkeypatch, capsys):
    # Con la autorización desplegada presente, el modo académico sigue exigiendo
    # su propia metadata: SEED_DB_MODE=academica no acepta una base de producción.
    settings, _ = target
    monkeypatch.setenv("SEED_DEPLOYED_DEMO_AUTORIZADA", "true")
    settings.async_database_url = PROD_TARGET
    database.identity = "transporte_prod"
    database.bind.url = make_url(PROD_TARGET)
    assert cli(capsys, name="transporte_prod") == (
        1, "", "Error de semilla: El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, "
        "SEED_DB_NAME y --confirmar-base.\n",
    )
    assert database.calls == [("dispose", None)]


def test_academic_mode_is_unchanged_with_the_deployed_authorization(target, database, monkeypatch, capsys):
    monkeypatch.setenv("SEED_DEPLOYED_DEMO_AUTORIZADA", "true")
    assert cli(capsys) == (0, "", "")
    assert database.calls[0] == ("begin", None)


def test_modes_cannot_be_combined(target, database, capsys):
    assert cli(capsys, academic=True, deployed_demo=True) == (
        1, "", "Error de semilla: El modo académico y el modo desplegado no pueden combinarse.\n",
    )
    assert database.calls == [("dispose", None)]
