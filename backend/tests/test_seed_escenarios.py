"""El CLI público contra PostgreSQL 18 efímero; no usa la semilla T2."""

import json
import os
import select
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg.rows import dict_row
from sqlalchemy.engine import URL

from helpers import BACKEND_DIR, PostgresContainer

CLI = BACKEND_DIR / "scripts" / "seed_escenarios.py"
BASE = "transporte_demo"
BOGOTA = ZoneInfo("America/Bogota")
PRICE = Decimal("42750.35")
PASSWORD = "synthetic-" + uuid4().hex
TABLES = (
    "bus", "cancelacion", "ciudad", "compra", "conductor", "datos_pse", "datos_tarjeta",
    "pago", "pasajero", "reserva_silla", "ruta", "silla_bus", "tiquete", "transaccion_pago",
    "usuario", "viaje",
)


@pytest.fixture
def scratch():
    with TemporaryDirectory() as name:
        yield Path(name)


class ChildEnv(dict):
    def __repr__(self):
        return "<entorno aislado del subprocess>"


def runner_env(**explicit):
    inherited = {name: os.environ[name] for name in ("PATH", "LANG", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE")
                 if name in os.environ}
    return ChildEnv(inherited, **explicit)


def command(cwd, env, *args, password="", at=None):
    cli = [str(CLI)] if at is None else ["-c", """
import sys
from datetime import datetime
import seed_escenarios as seed
fixed = datetime.fromisoformat(sys.argv.pop(1))
seed.ahora_utc = lambda: fixed
raise SystemExit(seed.main())
""", at.isoformat()]
    result = subprocess.run(
        [sys.executable, *cli, *args], cwd=cwd, env=env, input=password,
        text=True, capture_output=True, timeout=30,
    )
    for value in (PASSWORD, env.get("DATABASE_URL"), "postgresql+asyncpg://", "$2b$"):
        if value:
            assert value not in result.stdout + result.stderr
    return result


def arguments(anchor, lot="clase-01"):
    return ("--confirmar-base", BASE, "--confirmar-demo-academica", "--lote", lot,
            "--fecha-demo", anchor.isoformat(timespec="minutes"))


def error(result, detail):
    assert (result.returncode, result.stdout, result.stderr) == (1, "", f"Error de semilla: {detail}\n")


def manifest(result):
    assert (result.returncode, result.stderr) == (0, "")
    document = json.loads(result.stdout)
    assert result.stdout.endswith("\n") and result.stdout.startswith("{")
    return document


def concurrent_seed(cwd, env, args, password, while_locked):
    ready, notify = os.pipe()
    code = """
import os, sys
import seed_escenarios as seed
notify = int(sys.argv.pop(1))
read_original = seed.read_password
def read(**kwargs):
    os.write(notify, b'1')
    os.close(notify)
    return read_original(**kwargs)
seed.read_password = read
raise SystemExit(seed.main())
"""
    invocation = [sys.executable, "-c", code, str(notify), *args, "--password-stdin"]
    try:
        with subprocess.Popen(invocation, cwd=cwd, env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, pass_fds=(notify,)) as runner:
            os.close(notify)
            notify = None
            try:
                assert select.select([ready], [], [], 15)[0] and os.read(ready, 1) == b"1"
                while_locked()
                stdout, stderr = runner.communicate(password + "\n", timeout=30)
            finally:
                if runner.poll() is None:
                    runner.kill()
        assert password not in stdout + stderr and env["DATABASE_URL"] not in stdout + stderr
        return manifest(subprocess.CompletedProcess(invocation, runner.returncode, stdout, stderr))
    finally:
        os.close(ready)
        if notify is not None:
            os.close(notify)


def test_help_and_explicit_demo_confirmation(scratch):
    env = runner_env(DATABASE_URL="postgresql+asyncpg://canary@127.0.0.1/transporte_demo",
                     ENVIRONMENT="test", SCHEDULER_ENABLED="false")
    result = command(scratch, env, "--help")
    assert (result.returncode, result.stderr) == (0, "")
    for name in ("--confirmar-base", "--confirmar-demo-academica", "--lote", "--fecha-demo",
                 "--activar-f", "--dry-run", "--password-stdin", "--manifiesto"):
        assert name in result.stdout
    args = arguments(datetime.now(BOGOTA).replace(tzinfo=None))
    result = command(scratch, env, *(arg for arg in args if arg != "--confirmar-demo-academica"))
    assert (result.returncode, result.stdout) == (2, "")
    assert "--confirmar-demo-academica" in result.stderr
    error(command(scratch, env, *args),
          "El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, SEED_DB_NAME y --confirmar-base.")
    for invalid in (args[:-1] + ("2030-01-01T13:00Z",), args[:-1] + ("2030-02-30",),
                    args + ("--password", PASSWORD), args + ("--dry-run", "--manifiesto", "unused.json")):
        result = command(scratch, env, *invalid)
        assert (result.returncode, result.stdout) == (2, "")
    assert not (scratch / "unused.json").exists()


@pytest.fixture
def isolated(scratch, monkeypatch):
    socket = "unix:///var/run/docker.sock"
    for name in ("DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH", "DOCKER_TLS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DOCKER_HOST", socket)
    monkeypatch.setenv("DOCKER_CONFIG", str(scratch))
    monkeypatch.setenv("TESTCONTAINERS_HOST_OVERRIDE", "127.0.0.1")
    identity = f"escenarios_{uuid4().hex}"
    container = PostgresContainer("postgres:18-alpine", username=identity, password=uuid4().hex,
                                  dbname=BASE).with_name(identity)
    container.ports["5432"] = ("127.0.0.1", None)
    with container as postgres:
        port = int(postgres.get_exposed_port(5432))
        wrapped = postgres.get_wrapped_container()
        wrapped.reload()
        assert wrapped.attrs["NetworkSettings"]["Ports"]["5432/tcp"] == [
            {"HostIp": "127.0.0.1", "HostPort": str(port)}
        ]
        url = URL.create("postgresql+asyncpg", username=identity, password=postgres.password,
                         host="127.0.0.1", port=port, database=BASE)
        async_url = url.render_as_string(hide_password=False)
        env = runner_env(DATABASE_URL=async_url, ALEMBIC_DATABASE_URL=async_url,
                         DATABASE_HOST="", ENVIRONMENT="test", SCHEDULER_ENABLED="false",
                         SEED_DB_MODE="academica", SEED_DB_HOST=url.host, SEED_DB_NAME=BASE)
        with psycopg.connect(url.set(drivername="postgresql").render_as_string(hide_password=False),
                             autocommit=True, row_factory=dict_row) as db:
            assert 180000 <= db.info.server_version < 190000 and db.info.dbname == BASE
            migration = subprocess.run(
                [sys.executable, "-m", "alembic", "-c", str(BACKEND_DIR / "alembic.ini"), "upgrade", "head"],
                cwd=scratch, env=env, capture_output=True, timeout=30,
            )
            assert migration.returncode == 0, "Alembic no pudo migrar la base PostgreSQL 18 aislada"
            yield db, env


def snapshot(db):
    return {name: db.execute(f"SELECT * FROM {name} ORDER BY 1").fetchall() for name in TABLES}


def counters(db):
    return db.execute("SELECT sequencename, last_value FROM pg_sequences ORDER BY 1").fetchall()


def bootstrap(db):
    for city in ("Pamplona", "Cúcuta"):
        db.execute("INSERT INTO ciudad (nombre) VALUES (%s)", (city,))
    db.execute("""INSERT INTO ruta (id_origen, id_destino, distancia_km, duracion_estimada_min, tarifa_base)
               SELECT o.id_ciudad, d.id_ciudad, 75, 120, %s FROM ciudad o, ciudad d
               WHERE o.nombre = 'Pamplona' AND d.nombre = 'Cúcuta'""", (PRICE,))
    db.execute("INSERT INTO bus (placa, capacidad) VALUES ('D26-01', 2)")
    db.execute("INSERT INTO silla_bus (id_bus, numero) SELECT id_bus, '01' FROM bus")
    db.execute("INSERT INTO silla_bus (id_bus, numero) SELECT id_bus, '02' FROM bus")
    db.execute("INSERT INTO conductor (documento, nombre, licencia) VALUES ('D26-01', 'Académico', 'D26-01')")
    db.execute("""INSERT INTO viaje (id_ruta, id_bus, id_conductor, fecha_hora_salida, fecha_hora_llegada)
               SELECT id_ruta, id_bus, id_conductor, now() + interval '3 days', now() + interval '74 hours'
               FROM ruta, bus, conductor""")
    db.execute("INSERT INTO usuario (nombre, correo, password_hash, rol) VALUES "
               "('Administrador académico', 'admin@example.com', 'synthetic-admin-hash', 'ADMINISTRADOR')")


@pytest.mark.integration
def test_atomic_scenarios_and_strict_lot_ownership(isolated, scratch):
    db, env = isolated
    anchor = datetime.now(BOGOTA).replace(tzinfo=None, second=0, microsecond=0)
    args = arguments(anchor)

    def run(*flags, base_args=args, password="", at=None):
        return command(scratch, env, *base_args, *flags, password=password, at=at)

    def unchanged(previous, sequences):
        assert snapshot(db) == previous
        assert counters(db) == sequences

    error(run("--dry-run"), "Se requiere la ruta activa Pamplona → Cúcuta.")
    bootstrap(db)
    before, sequences = snapshot(db), counters(db)
    bad = ("--confirmar-base", "otra_base", *args[2:])
    error(run("--dry-run", base_args=bad),
          "El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, SEED_DB_NAME y --confirmar-base.")
    error(run("--dry-run", base_args=arguments(anchor + timedelta(days=1))),
          "La hora actual no está en la ventana de demostración; elija otra --fecha-demo.")
    plan = manifest(run("--dry-run", "--password-stdin"))
    assert (plan["modo"], plan["lote"], plan["escenarios"]["F"]["estado"]) == ("plan", "clase-01", "NO_GENERADA")
    planned_f = manifest(run("--dry-run", "--activar-f"))["escenarios"]["F"]
    assert planned_f["estado"] == "POR_GENERAR" and planned_f["id_viaje"] is None and planned_f["minutos_vigencia"] == 10
    noon = anchor.replace(hour=12, minute=0, tzinfo=BOGOTA)
    date_plan = manifest(run("--dry-run", base_args=(*args[:-1], str(noon.date())), at=noon))
    assert date_plan["fecha_ancla"] == noon.isoformat(timespec="minutes")
    unchanged(before, sequences)

    db.execute("INSERT INTO usuario (nombre, correo, password_hash) VALUES "
               "('Ajeno', 'cliente@example.com', 'synthetic-foreign-hash')")
    foreign, foreign_sequences = snapshot(db), counters(db)
    error(run("--dry-run"), "La base contiene datos ajenos a la preparación académica.")
    unchanged(foreign, foreign_sequences)
    db.execute("UPDATE usuario SET correo = %s WHERE correo = 'cliente@example.com'", (plan["cuentas"]["base"],))
    collision, collision_sequences = snapshot(db), counters(db)
    error(run("--dry-run"), "Se detectó deriva en el lote; no se modificó. Use un lote nuevo.")
    unchanged(collision, collision_sequences)
    db.execute("UPDATE usuario SET rol = 'ADMINISTRADOR', correo = 'cliente@example.com' WHERE correo = %s",
               (plan["cuentas"]["base"],))
    db.execute("INSERT INTO bus (placa, capacidad) VALUES ('DEMO-ESC-ABCDEF', 20)")
    collision, collision_sequences = snapshot(db), counters(db)
    error(run("--dry-run"), "La base contiene datos ajenos a la preparación académica.")
    unchanged(collision, collision_sequences)
    db.execute("UPDATE bus SET placa = 'ACA-02' WHERE placa = 'DEMO-ESC-ABCDEF'")
    db.execute("INSERT INTO silla_bus (id_bus, numero) SELECT id_bus, lpad(n::text, 2, '0') "
               "FROM bus, generate_series(1,20) n WHERE placa = 'ACA-02'")
    before = snapshot(db)

    with db.transaction():
        db.execute("LOCK TABLE cancelacion IN ROW EXCLUSIVE MODE")
        error(run("--password-stdin"),
              "Hay actividad concurrente en las tablas de semilla; no se aplicaron cambios.")
    assert snapshot(db) == before

    # Fallo después de todos los flushes y de producir el JSON local, al confirmar SQL.
    db.execute("""CREATE FUNCTION fallo_semilla() RETURNS trigger LANGUAGE plpgsql AS $$
               BEGIN RAISE EXCEPTION 'diagnóstico privado que no se debe imprimir'; END $$""")
    db.execute("""CREATE CONSTRAINT TRIGGER fallo_semilla AFTER INSERT ON tiquete
               DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fallo_semilla()""")
    target = scratch / "manifiesto.json"
    error(run("--password-stdin", "--manifiesto", str(target), password=PASSWORD + "\n"),
          "Falló la transacción de semilla en PostgreSQL.")
    assert snapshot(db) == before and not target.exists()
    db.execute("ALTER TABLE tiquete DISABLE TRIGGER fallo_semilla")

    done = manifest(run("--password-stdin", password=PASSWORD + "\n"))
    assert done["modo"] == "creado"
    assert done["escenarios"]["F"] == {"estado": "NO_GENERADA", "accion": "Ejecutar --activar-f justo antes de la demostración."}
    assert done["fecha_ancla"] == anchor.replace(tzinfo=BOGOTA).isoformat(timespec="minutes")
    assert len(set(done["cuentas"].values())) == 2
    assert all(correo.endswith("@example.com") for correo in done["cuentas"].values())
    current, sequences = snapshot(db), counters(db)
    assert all(row in current[table] for table in TABLES for row in before[table])
    check_matrix(db, done, anchor.replace(tzinfo=BOGOTA))

    repeated = manifest(run("--password-stdin"))  # stdin vacío: no debe solicitarse
    assert repeated == {**done, "modo": "reutilizado"}
    unchanged(current, sequences)
    error(run("--dry-run", base_args=arguments(anchor + timedelta(minutes=1))),
          "La fecha ancla no coincide con la registrada para este lote.")
    unchanged(current, sequences)

    result = run("--activar-f", "--manifiesto", str(target))  # reutiliza cuentas sin contraseña
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    activated = json.loads(target.read_text())
    assert PASSWORD not in target.read_text() and "$2b$" not in target.read_text()
    f = activated["escenarios"]["F"]
    assert f["estado"] == "ACTIVA" and f["ocupacion"] == {"libres": 19, "reservadas": 1, "vendidas": 0}
    row = db.execute("SELECT * FROM reserva_silla WHERE id_viaje = %s", (f["id_viaje"],)).fetchone()
    assert row["estado"] == "ACTIVA"
    assert row["fecha_hora_expiracion"] - row["fecha_hora_reserva"] == timedelta(minutes=10)
    assert row["fecha_hora_reserva"] <= datetime.now(UTC) < row["fecha_hora_expiracion"]
    assert datetime.fromisoformat(f["expira_en"]) == row["fecha_hora_expiracion"]
    current, sequences = snapshot(db), counters(db)
    assert manifest(run("--activar-f"))["escenarios"]["F"] == f
    expired = manifest(run("--activar-f", at=row["fecha_hora_expiracion"]))["escenarios"]["F"]
    assert expired == {**f, "estado": "VENCIDA_SIN_PROCESAR", "ocupacion": {"libres": 20, "reservadas": 0, "vendidas": 0}}
    stale = manifest(run(at=anchor.replace(tzinfo=BOGOTA) + timedelta(hours=24)))["escenarios"]
    assert all(not stale[key]["cotizacion"]["vigente"] and stale[key]["cotizacion"]["porcentaje"] is None for key in "IJK")
    unchanged(current, sequences)

    # La API opera los fixtures reales y deja deriva; el seed no la deshace ni adopta el historial.
    admin = db.execute("SELECT id_usuario FROM usuario WHERE correo = 'admin@example.com'").fetchone()["id_usuario"]
    api = subprocess.run([sys.executable, str(Path(__file__).with_name("test_seed_escenarios_http.py"))],
                         cwd=scratch, env=env, text=True, capture_output=True, timeout=30,
                         input=json.dumps({"password": PASSWORD, "manifiesto": activated, "id_admin": admin}))
    assert PASSWORD not in api.stdout + api.stderr and env["DATABASE_URL"] not in api.stdout + api.stderr
    assert (api.returncode, api.stdout, api.stderr) == (0, "", "")
    drifted, sequences = snapshot(db), counters(db)
    assert current["viaje"] == drifted["viaje"]  # O no inserta viajes inválidos.
    p = activated["escenarios"]["P"]
    assert sum(t["estado"] == "VENDIDO" for t in drifted["tiquete"] if t["id_viaje"] == p["id_viaje"]) == 1
    tickets = {key: activated["escenarios"][key]["ids_tiquete"][0] for key in "IKL"}
    assert {c["id_tiquete"]: c["monto_reembolso"] for c in drifted["cancelacion"] if c["id_tiquete"] in tickets.values()} == {
        tickets["I"]: Decimal("38475.32"), tickets["K"]: Decimal("0.00"), tickets["L"]: Decimal("38475.32"),
    }
    assert [tx["monto"] for tx in drifted["transaccion_pago"] if tx["tipo"] == "REEMBOLSO"] == [Decimal("38475.32")] * 3
    error(run("--dry-run"), "Se detectó deriva en el lote; no se modificó. Use un lote nuevo.")
    error(run("--password-stdin"), "Se detectó deriva en el lote; no se modificó. Use un lote nuevo.")
    unchanged(drifted, sequences)
    another_args = arguments(anchor, "clase-02")

    def check_locked():
        error(run("--password-stdin", base_args=another_args), "Hay otra semilla en ejecución; no se aplicaron cambios.")
        unchanged(drifted, sequences)

    another = concurrent_seed(scratch, env, (*another_args, "--activar-f"), PASSWORD + "x", check_locked)
    assert another["lote"] == "clase-02" and another["cuentas"] != done["cuentas"]
    assert another["escenarios"]["F"]["estado"] == "ACTIVA"
    new = snapshot(db)
    assert all(row in new[table] for table in TABLES for row in drifted[table])


def check_matrix(db, output, anchor):
    cases = output["escenarios"]
    assert set(cases) == set("ABCDEFGHIJKLMNOP")
    departures = {}
    for letter in "ABCDEGHIJKLMN":
        case = cases[letter]
        trip = db.execute("SELECT * FROM viaje WHERE id_viaje = %s", (case["id_viaje"],)).fetchone()
        departures[letter] = trip["fecha_hora_salida"].astimezone(BOGOTA)
        assert trip["fecha_hora_llegada"] - trip["fecha_hora_salida"] == timedelta(hours=2)
        assert case["tarifa"] == str(PRICE)
        bus = db.execute("SELECT * FROM bus WHERE id_bus = %s", (trip["id_bus"],)).fetchone()
        assert bus["placa"].startswith("DEMO-ESC-") and bus["capacidad"] == 20
        seats = db.execute("SELECT * FROM silla_bus WHERE id_bus = %s", (trip["id_bus"],)).fetchall()
        assert len(seats) == 20 and all(s["estado"] == "HABILITADA" for s in seats)
        bought = db.execute("SELECT * FROM tiquete WHERE id_viaje = %s", (case["id_viaje"],)).fetchall()
        sold = sum(t["estado"] == "VENDIDO" for t in bought)
        assert sold == {"B": 8, "C": 18, "D": 20, "I": 1, "J": 1, "K": 1}.get(letter, 0)
        assert case["ocupacion"] == {"libres": 20 - sold, "reservadas": 0, "vendidas": sold}
        assert set(case["ids_tiquete"]) == {t["id_tiquete"] for t in bought}
        sales = []
        for cid in case["ids_compra"]:
            purchase = db.execute("SELECT * FROM compra WHERE id_compra = %s", (cid,)).fetchone()
            assert purchase["estado"] == {"G": "PENDIENTE_PAGO", "H": "RECHAZADA"}.get(letter, "PAGADA")
            rs = db.execute("SELECT * FROM reserva_silla WHERE id_compra = %s", (cid,)).fetchall()
            assert all(r["estado"] == {"G": "ACTIVA", "H": "LIBERADA", "L": "LIBERADA"}.get(letter, "CONFIRMADA") for r in rs)
            assert all(r["fecha_hora_reserva"] == purchase["fecha_hora"] and
                       r["fecha_hora_expiracion"] - r["fecha_hora_reserva"] == timedelta(minutes=10) for r in rs)
            assert purchase["total"] == PRICE * len(rs)
            assert all(p["documento"].startswith("DEMO-ESC-") for p in db.execute(
                "SELECT * FROM pasajero WHERE id_compra = %s", (cid,)).fetchall())
            pay = db.execute("SELECT * FROM pago WHERE id_compra = %s", (cid,)).fetchone()
            if letter == "G":
                assert pay is None and rs[0]["fecha_hora_expiracion"] < datetime.now(UTC)
                continue
            assert pay["monto"] == purchase["total"]
            assert purchase["fecha_hora"] <= pay["fecha_hora"] < rs[0]["fecha_hora_expiracion"]
            assert pay["estado"] == ("RECHAZADO" if letter == "H" else "APROBADO")
            tx = db.execute("SELECT * FROM transaccion_pago WHERE id_pago = %s ORDER BY id_transaccion",
                            (pay["id_pago"],)).fetchall()
            assert (tx[0]["tipo"], tx[0]["monto"], tx[0]["estado"], tx[0]["fecha_hora"]) == (
                "PAGO", pay["monto"], "RECHAZADA" if letter == "H" else "APROBADA", pay["fecha_hora"])
            assert len(tx) == (2 if letter == "L" else 1)
            sales.append(len(rs))
            if letter == "L":
                assert len(bought) == 1 and bought[0]["estado"] == "CANCELADO"
                cancel = db.execute("SELECT * FROM cancelacion WHERE id_tiquete = %s",
                                    (bought[0]["id_tiquete"],)).fetchone()
                assert pay["fecha_hora"] == bought[0]["emitido_en"] < cancel["fecha_hora"] < datetime.now(UTC)
                assert cancel["porcentaje_reembolso"] == 90 and cancel["estado"] == "PROCESADA"
                assert tx[1]["tipo"] == "REEMBOLSO" and tx[1]["monto"] == cancel["monto_reembolso"] == Decimal("38475.32")
        if letter in "BCD":
            assert sorted(sales) == {"B": [3, 5], "C": [3, 5, 5, 5], "D": [5, 5, 5, 5]}[letter]
    assert len({departures[c].date() for c in "ABCD"}) == 1 and departures["A"].date() > anchor.date()
    assert cases["D"]["id_bus"] == cases["E"]["id_bus"] and departures["E"] >= departures["D"] + timedelta(hours=2)
    for key, offset, rate in (("I", 48, 90), ("J", 8, 50), ("K", 1.5, 0)):
        assert departures[key] == anchor + timedelta(hours=offset)
        assert cases[key]["cotizacion"]["porcentaje"] == rate
    assert cases["M"]["estado"] == "CANCELADO" and cases["N"]["estado"] == "FINALIZADO"
    assert departures["N"] + timedelta(hours=2) < datetime.now(BOGOTA)
    assert all(cases[c]["estado"] == "SOLO_ACCION" for c in "OP")
    assert cases["P"]["id_viaje"] == cases["A"]["id_viaje"]
