"""Pruebas de integración contra PostgreSQL 18 real (testcontainers).

Requieren Docker. Se marcan con ``integration`` y se pueden omitir con:

    pytest -m "not integration"
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from os import environ
from subprocess import run
from sys import executable
from time import monotonic, sleep

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import CheckConstraint

from helpers import BACKEND_DIR, PostgresContainer, run_alembic
from usuarios.models import Usuario

TABLAS = 23  # incluye 'sesion' (0007_sesiones_y_bloqueo)


REVISION_0002 = "0002_contratos_equipo"
REVISION_0003 = "0003_limpieza_diagrama"
REVISION_0004 = "0004_google_identity"
GUARD_HASH = "0003: existen usuarios sin hash de contraseña"
GUARD_USUARIO = "0003: existen valores de autenticación externa o seguridad de cuenta"
GUARD_CIUDAD = "0003: existen códigos DANE o coordenadas"
GUARD_ISOLATION = "0003: upgrade requiere READ COMMITTED"


@pytest.fixture
def postgres_urls():
    with PostgresContainer("postgres:18-alpine") as postgres:
        url = postgres.get_connection_url(driver=None)
        yield url, url.replace("postgresql://", "postgresql+asyncpg://", 1)


def _columns(conn, table):
    return dict(conn.execute(
        "SELECT column_name, is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = %s", (table,),
    ).fetchall())


def _snapshot(conn):
    return (
        conn.execute("SELECT version_num FROM alembic_version").fetchall(),
        conn.execute("SELECT to_jsonb(t) FROM usuario t ORDER BY id_usuario").fetchall(),
        conn.execute("SELECT to_jsonb(t) FROM ciudad t ORDER BY id_ciudad").fetchall(),
        _columns(conn, "usuario"),
        _columns(conn, "ciudad"),
        conn.execute("SELECT last_value, is_called FROM usuario_id_usuario_seq").fetchone(),
        conn.execute("SELECT last_value, is_called FROM ciudad_id_ciudad_seq").fetchone(),
    )


@pytest.mark.integration
def test_seed_dev_solo_guarda_datos_del_diagrama(postgres_urls):
    url, async_url = postgres_urls
    run_alembic(async_url, "upgrade head")
    result = run(
        [executable, "-B", "scripts/seed_dev.py"],
        cwd=BACKEND_DIR,
        env={
            "DATABASE_URL": async_url,
            "ALEMBIC_DATABASE_URL": async_url,
            "PYTHONPATH": environ.get("PYTHONPATH", ""),
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert (result.returncode, result.stderr) == (0, "")
    lines = result.stdout.splitlines()
    assert len(lines) == 3
    assert lines[0] == "Semillas de desarrollo aplicadas."
    assert lines[1].startswith("Administrador: ")
    assert lines[2].startswith("Cliente: ")

    tables = {
        "ciudad": (4, {"departamento", "estado"}),
        "usuario": (2, {"telefono", "creado_en", "actualizado_en"}),
        "ruta": (4, set()),
        "bus": (2, {"modelo"}),
        "conductor": (2, {"telefono"}),
        "silla_bus": (40, {"ubicacion"}),
        "viaje": (3, {"precio_pasaje", "creado_en"}),
    }
    with psycopg.connect(url, autocommit=True) as conn:
        counts = {
            table: conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))).fetchone()[0]
            for table in tables
        }
        assert counts == {table: count for table, (count, _) in tables.items()}
        obsolete_columns = {
            table: sorted(removed & _columns(conn, table).keys())
            for table, (_, removed) in tables.items()
            if removed & _columns(conn, table).keys()
        }
        assert obsolete_columns == {}
        assert conn.execute(
            "SELECT count(*) FROM viaje JOIN ruta USING (id_ruta) WHERE ruta.tarifa_base > 0"
        ).fetchone() == (3,)


def _schema_snapshot(conn):
    tables = ("usuario", "ciudad", "bus", "conductor", "silla_bus", "viaje")
    return (
        conn.execute(
            "SELECT table_name, column_name, is_nullable, column_default, udt_name, "
            "character_maximum_length, numeric_precision, numeric_scale "
            "FROM information_schema.columns WHERE table_schema = 'public' AND table_name = ANY(%s) "
            "ORDER BY table_name, column_name", (list(tables),),
        ).fetchall(),
        conn.execute(
            "SELECT conrelid::regclass::text AS tabla, conname, pg_get_constraintdef(oid) "
            "FROM pg_constraint WHERE conrelid::regclass::text = ANY(%s) ORDER BY tabla, conname",
            (list(tables),),
        ).fetchall(),
    )


@pytest.mark.integration
def test_0003_retira_campos_vacios_y_restablece_0002_sin_perder_filas(postgres_urls):
    url, async_url = postgres_urls
    run_alembic(async_url, "upgrade 0001_esquema_inicial")
    with psycopg.connect(url, autocommit=True) as conn:
        bus = conn.execute("INSERT INTO bus (placa, capacidad) VALUES ('BUS-001', 10) "
                           "RETURNING id_bus, placa, capacidad, estado").fetchone()
        run_alembic(async_url, f"upgrade {REVISION_0002}")
        historical = _snapshot(conn)
        schema_0002 = _schema_snapshot(conn)
        assert historical[0] == [(REVISION_0002,)]
        assert historical[3]["password_hash"] == "YES"

        run_alembic(async_url, f"upgrade {REVISION_0003}")
        assert _snapshot(conn)[0] == [(REVISION_0003,)]
        assert _columns(conn, "usuario")["password_hash"] == "NO"
        assert _columns(conn, "ciudad") == {"id_ciudad": "NO", "nombre": "NO"}
        assert conn.execute("SELECT id_bus, placa, capacidad, estado FROM bus").fetchone() == bus

        run_alembic(async_url, f"downgrade {REVISION_0002}")
        assert _snapshot(conn) == historical
        assert _schema_snapshot(conn) == schema_0002
        assert conn.execute("SELECT id_bus, placa, capacidad, estado, modelo FROM bus").fetchone() == (*bus, None)
        run_alembic(async_url, "downgrade 0001_esquema_inicial")
        assert _snapshot(conn)[0] == [("0001_esquema_inicial",)]


@pytest.mark.integration
def test_0003_no_inventa_valores_requeridos_al_bajar(postgres_urls):
    url, async_url = postgres_urls
    run_alembic(async_url, f"upgrade {REVISION_0003}")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("INSERT INTO ciudad (nombre) VALUES ('Origen')")
        conn.execute("INSERT INTO usuario (nombre, correo, password_hash) VALUES ('U', 'u@example.com', 'hash')")
        with pytest.raises(psycopg.errors.NotNullViolation) as err:
            conn.execute("UPDATE usuario SET password_hash = NULL")
        assert err.value.diag.column_name == "password_hash"
        before = _snapshot(conn), _schema_snapshot(conn)
        with pytest.raises(AssertionError, match="0003: downgrade requiere usuario, ciudad y viaje sin filas"):
            run_alembic(async_url, f"downgrade {REVISION_0002}")
        assert (_snapshot(conn), _schema_snapshot(conn)) == before


@pytest.mark.integration
@pytest.mark.parametrize(("table", "insert"), [
    ("usuario", "INSERT INTO usuario (nombre, correo, password_hash, telefono) "
                "VALUES ('U', 'u@example.com', 'hash', '555')"),
    ("ciudad", "INSERT INTO ciudad (nombre, departamento) VALUES ('Origen', 'D')"),
    ("bus", "INSERT INTO bus (placa, capacidad, modelo) VALUES ('BUS-001', 10, 'Modelo')"),
    ("conductor", "INSERT INTO conductor (documento, nombre, licencia, telefono) "
                  "VALUES ('1090', 'Conductor', 'C2-1', '555')"),
    ("silla_bus", "INSERT INTO silla_bus (id_bus, numero, ubicacion) VALUES (1, '01', 'VENTANA')"),
    ("viaje", "INSERT INTO viaje (id_ruta, id_bus, id_conductor, fecha_hora_salida, "
              "fecha_hora_llegada, precio_pasaje) VALUES (1, 1, 1, now(), now() + interval '1 hour', 5000)"),
])
def test_0003_no_descarta_datos_de_productos_legados(postgres_urls, table, insert):
    url, async_url = postgres_urls
    run_alembic(async_url, f"upgrade {REVISION_0002}")
    with psycopg.connect(url, autocommit=True) as conn:
        if table in {"silla_bus", "viaje"}:
            conn.execute("INSERT INTO bus (placa, capacidad) VALUES ('BUS-001', 10)")
        if table == "viaje":
            # Permite aislar la guarda del viaje, sin disparar antes la guarda de ciudad.
            conn.execute("ALTER TABLE ciudad ALTER COLUMN departamento DROP NOT NULL, "
                         "ALTER COLUMN estado DROP NOT NULL")
            conn.execute("INSERT INTO ciudad (nombre, departamento, estado) "
                         "VALUES ('Origen', NULL, NULL), ('Destino', NULL, NULL)")
            conn.execute("INSERT INTO ruta (id_origen, id_destino, distancia_km, "
                         "duracion_estimada_min, tarifa_base) VALUES (1, 2, 10, 60, 1000)")
            conn.execute("INSERT INTO conductor (documento, nombre, licencia) VALUES ('1090', 'Conductor', 'C2-1')")
        conn.execute(insert)
        rows_query = sql.SQL("SELECT to_jsonb(t) FROM {} t").format(sql.Identifier(table))
        before = _snapshot(conn), _schema_snapshot(conn), conn.execute(rows_query).fetchall()
        with pytest.raises(AssertionError, match=f"0003: {table} contiene datos fuera del diagrama"):
            run_alembic(async_url, f"upgrade {REVISION_0003}")
        assert (_snapshot(conn), _schema_snapshot(conn), conn.execute(rows_query).fetchall()) == before


@pytest.mark.integration
def test_0003_rechaza_cada_valor_obsoleto_y_hash_ausente(postgres_urls):
    url, async_url = postgres_urls
    run_alembic(async_url, f"upgrade {REVISION_0002}")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("INSERT INTO ciudad (nombre, departamento) VALUES ('Origen', 'D')")
        conn.execute("INSERT INTO usuario (nombre, correo, password_hash) VALUES ('U', 'u@example.com', 'hash')")
        cases = [
            ("UPDATE ciudad SET codigo_dane = '00001'", GUARD_CIUDAD),
            ("UPDATE ciudad SET latitud = 0, longitud = 0", GUARD_CIUDAD),
            ("UPDATE usuario SET proveedor_auth = 'google', google_sub = 'g'", GUARD_USUARIO),
            ("UPDATE usuario SET proveedor_auth = 'google', google_sub = 'g', password_hash = NULL", GUARD_HASH),
            ("UPDATE usuario SET documento_cifrado = decode('01', 'hex'), documento_hash = "
             "decode(repeat('ff', 32), 'hex')", GUARD_USUARIO),
            ("UPDATE usuario SET telefono_cifrado = decode('01', 'hex')", GUARD_USUARIO),
        ]
        # Un esquema estampado puede no tener todas las restricciones de 0002.
        # Los guardas deben verificar los valores, no confiar en tales restricciones.
        drift_cases = [
            ("ALTER TABLE usuario DROP CONSTRAINT ck_usuario_proveedor_auth",
             "UPDATE usuario SET proveedor_auth = 'otro'", GUARD_USUARIO),
            ("ALTER TABLE usuario DROP CONSTRAINT ck_usuario_documento_cifrado",
             "UPDATE usuario SET documento_hash = decode(repeat('ff', 32), 'hex')", GUARD_USUARIO),
        ]

        def check_rejection(change, guard):
            conn.execute(change)
            before = _snapshot(conn)
            with pytest.raises(AssertionError, match=guard):
                run_alembic(async_url, f"upgrade {REVISION_0003}")
            assert _snapshot(conn) == before
            conn.execute("UPDATE ciudad SET codigo_dane = NULL, latitud = NULL, longitud = NULL")
            conn.execute(
                "UPDATE usuario SET proveedor_auth = 'local', google_sub = NULL, password_hash = 'hash', "
                "documento_cifrado = NULL, documento_hash = NULL, telefono_cifrado = NULL"
            )

        for change, guard in cases:
            check_rejection(change, guard)
        for drop, change, guard in drift_cases:
            conn.execute(drop)
            check_rejection(change, guard)


@pytest.mark.integration
@pytest.mark.parametrize("isolation", ["repeatable read", "read committed"])
@pytest.mark.parametrize("table", ["ciudad", "usuario"])
def test_0003_preserva_escritura_concurrente_al_subir(postgres_urls, table, isolation):
    url, async_url = postgres_urls
    run_alembic(async_url, f"upgrade {REVISION_0002}")
    with psycopg.connect(url, autocommit=True) as setup:
        database = sql.Identifier(setup.info.dbname)
        setup.execute(sql.SQL("ALTER DATABASE {} SET default_transaction_isolation TO {}").format(
            database, sql.Literal(isolation),
        ))
        setup.execute(sql.SQL("ALTER DATABASE {} SET statement_timeout TO '20s'").format(database))
        setup.execute("INSERT INTO ciudad (nombre, departamento) VALUES ('Prueba', 'D')")
        setup.execute("INSERT INTO usuario (nombre, correo, password_hash) VALUES ('U', 'u@example.com', 'x')")

    if table == "ciudad":
        column, value, stored, guard = "codigo_dane", "00001", "00001", GUARD_CIUDAD
    else:
        column, value, stored, guard = "telefono_cifrado", b"cipher", r"\x636970686572", GUARD_USUARIO

    with psycopg.connect(url, autocommit=True) as observer, ThreadPoolExecutor(max_workers=1) as worker:
        assert observer.execute("SHOW default_transaction_isolation").fetchone() == (isolation,)
        relation, = observer.execute("SELECT to_regclass(%s)::oid", (table,)).fetchone()
        before = _snapshot(observer)
        with psycopg.connect(url) as writer:
            writer.execute(
                sql.SQL("UPDATE {} SET {} = %s").format(sql.Identifier(table), sql.Identifier(column)),
                (value,),
            )
            migration = worker.submit(run_alembic, async_url, f"upgrade {REVISION_0003}")
            deadline = monotonic() + 10
            while True:
                waiting, = observer.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_locks "
                    "WHERE locktype = 'relation' AND relation = %s AND mode = 'AccessExclusiveLock' "
                    "AND NOT granted AND database = (SELECT oid FROM pg_database "
                    "WHERE datname = current_database()))", (relation,),
                ).fetchone()
                if waiting or migration.done():
                    break
                assert monotonic() < deadline, "0003 no esperó un bloqueo ni terminó"
                sleep(0.02)
            writer.commit()

        error = migration.exception(timeout=25)
        assert waiting is (isolation == "read committed")
        expected_guard = guard if waiting else GUARD_ISOLATION
        assert isinstance(error, AssertionError) and expected_guard in str(error)
        rows = before[2] if table == "ciudad" else before[1]
        rows[0][0][column] = stored
        assert _snapshot(observer) == before


@pytest.mark.integration
def test_0004_conserva_cuentas_locales_y_protege_la_identidad_google(postgres_urls):
    url, async_url = postgres_urls
    run_alembic(async_url, f"upgrade {REVISION_0003}")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("INSERT INTO usuario (nombre, correo, password_hash) VALUES ('Local', 'local@example.com', 'hash')")
        local = conn.execute("SELECT * FROM usuario").fetchone()
        run_alembic(async_url, f"upgrade {REVISION_0004}")
        assert _snapshot(conn)[0] == [(REVISION_0004,)]
        assert conn.execute("SELECT * FROM usuario").fetchone() == (*local, None)
        # 0004 y el modelo aplican el convenio ck_<tabla>_<nombre> al mismo
        # nombre ya prefijado. Conservamos el nombre físico histórico: cambiar
        # solo 0004 dejaría divergentes las bases ya migradas y su downgrade.
        nombre = "ck_usuario_ck_usuario_metodo_autenticacion"
        assert nombre in {
            restriccion.name for restriccion in Usuario.__table__.constraints
            if isinstance(restriccion, CheckConstraint)
        }
        assert conn.execute(
            "SELECT convalidated FROM pg_constraint "
            "WHERE conrelid = 'public.usuario'::regclass AND contype = 'c' AND conname = %s",
            (nombre,),
        ).fetchone() == (True,)
        insert = "INSERT INTO usuario (nombre, correo, password_hash, google_sub) VALUES ('Google', %s, %s, %s)"
        conn.execute(insert, ("google@example.com", None, "google-id"))
        for password_hash, subject in ((None, None), ("hash", "otro-google-id"), (None, "")):
            with pytest.raises(psycopg.errors.CheckViolation) as error:
                conn.execute(insert, ("otro@example.com", password_hash, subject))
            assert error.value.diag.constraint_name == nombre
        with pytest.raises(psycopg.errors.UniqueViolation) as error:
            conn.execute(insert, ("otro@example.com", None, "google-id"))
        assert error.value.diag.constraint_name == "uq_usuario_google_sub"
        for subject in ("otro-google-id", None):
            with pytest.raises(psycopg.errors.CheckViolation, match="identidad de Google es inmutable"):
                conn.execute("UPDATE usuario SET google_sub = %s WHERE correo = 'google@example.com'", (subject,))
        before = _snapshot(conn)
        with pytest.raises(AssertionError, match="0004: downgrade descartaría identidades de Google"):
            run_alembic(async_url, f"downgrade {REVISION_0003}")
        assert _snapshot(conn) == before
        conn.execute("DELETE FROM usuario WHERE google_sub IS NOT NULL")
        run_alembic(async_url, f"downgrade {REVISION_0003}")
        assert _snapshot(conn)[0] == [(REVISION_0003,)]
        assert _columns(conn, "usuario")["password_hash"] == "NO"
        assert conn.execute("SELECT * FROM usuario").fetchone() == local


@pytest.mark.integration
def test_migracion_ciclo_y_restricciones_en_postgresql_18() -> None:
    with PostgresContainer("postgres:18-alpine") as postgres:
        host = postgres.get_container_host_ip()
        port = postgres.get_exposed_port(5432)
        user = postgres.username
        password = postgres.password
        dbname = postgres.dbname

        async_url = (
            f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{dbname}"
        )
        dsn = (
            f"host={host} port={port} dbname={dbname} "
            f"user={user} password={password}"
        )

        run_alembic(async_url, "upgrade head")

        with psycopg.connect(dsn, autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
            )
            assert cur.fetchone()[0] == TABLAS

            cur.execute(
                "SELECT count(*) FROM pg_constraint "
                "WHERE conrelid = 'viaje'::regclass AND contype = 'x'"
            )
            assert cur.fetchone()[0] == 2

            cur.execute(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename = 'reserva_silla' "
                "AND indexname = 'uq_reserva_silla_activa_confirmada'"
            )
            assert cur.fetchone() is not None

        run_alembic(async_url, "downgrade base")
        with psycopg.connect(dsn, autocommit=True) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
            )
            assert cur.fetchone()[0] == 0
            # btree_gist no debe eliminarse en el downgrade.
            cur.execute("SELECT count(*) FROM pg_extension WHERE extname = 'btree_gist'")
            assert cur.fetchone()[0] == 1

        run_alembic(async_url, "upgrade head")

        with psycopg.connect(dsn, autocommit=True) as conn:
            cur = conn.cursor()
            now = datetime.now(UTC).replace(microsecond=0)
            cur.execute(
                "INSERT INTO ciudad (nombre) VALUES ('Origen'), ('Destino') RETURNING id_ciudad"
            )
            origen, destino = [row[0] for row in cur.fetchall()]
            cur.execute(
                "INSERT INTO ruta (id_origen, id_destino, distancia_km, "
                "duracion_estimada_min, tarifa_base) "
                "VALUES (%s, %s, 10, 60, 1000) RETURNING id_ruta",
                (origen, destino),
            )
            ruta = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO bus (placa, capacidad) VALUES ('TST-001', 10) "
                "RETURNING id_bus"
            )
            bus1 = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO bus (placa, capacidad) VALUES ('TST-002', 10) "
                "RETURNING id_bus"
            )
            bus2 = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO conductor (documento, nombre, licencia) "
                "VALUES ('1090', 'Conductor', 'C2-1') RETURNING id_conductor"
            )
            conductor = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO silla_bus (id_bus, numero) VALUES (%s, '01') "
                "RETURNING id_silla",
                (bus1,),
            )
            silla = cur.fetchone()[0]

            def add_viaje(
                start: datetime,
                end: datetime,
                *,
                bus_id: int | None = None,
                conductor_id: int | None = None,
                estado: str = "PROGRAMADO",
            ) -> int:
                cur.execute(
                    "INSERT INTO viaje (id_ruta, id_bus, id_conductor, "
                    "fecha_hora_salida, fecha_hora_llegada, estado) "
                    "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id_viaje",
                    (
                        ruta,
                        bus_id or bus1,
                        conductor_id or conductor,
                        start,
                        end,
                        estado,
                    ),
                )
                return cur.fetchone()[0]

            viaje1 = add_viaje(now + timedelta(days=1), now + timedelta(days=1, hours=2))

            with pytest.raises(psycopg.errors.ExclusionViolation) as exc_bus:
                add_viaje(
                    now + timedelta(days=1, minutes=30),
                    now + timedelta(days=1, hours=3),
                )
            assert exc_bus.value.sqlstate == "23P01"

            with pytest.raises(psycopg.errors.ExclusionViolation) as exc_conductor:
                add_viaje(
                    now + timedelta(days=1, minutes=30),
                    now + timedelta(days=1, hours=3),
                    bus_id=bus2,
                )
            assert exc_conductor.value.sqlstate == "23P01"

            # Intervalos contiguos [salida, llegada) no chocan.
            viaje2 = add_viaje(
                now + timedelta(days=1, hours=2), now + timedelta(days=1, hours=4)
            )
            assert viaje2 > 0

            # Estados fuera del predicado no chocan.
            viaje3 = add_viaje(
                now + timedelta(days=1, minutes=10),
                now + timedelta(days=1, hours=1),
                bus_id=bus2,
                estado="CANCELADO",
            )
            assert viaje3 > 0

            cur.execute(
                "INSERT INTO usuario (nombre, correo, password_hash) "
                "VALUES ('U', 'u@example.com', 'x') RETURNING id_usuario"
            )
            user_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO compra (id_usuario, total) VALUES (%s, 1000) "
                "RETURNING id_compra",
                (user_id,),
            )
            compra = cur.fetchone()[0]

            cur.execute(
                "INSERT INTO reserva_silla (id_compra, id_viaje, id_silla, "
                "fecha_hora_expiracion, estado) "
                "VALUES (%s, %s, %s, %s, 'ACTIVA')",
                (compra, viaje1, silla, now + timedelta(minutes=10)),
            )
            with pytest.raises(psycopg.errors.UniqueViolation) as exc_reserva:
                cur.execute(
                    "INSERT INTO reserva_silla (id_compra, id_viaje, id_silla, "
                    "fecha_hora_expiracion, estado) "
                    "VALUES (%s, %s, %s, %s, 'CONFIRMADA')",
                    (compra, viaje1, silla, now + timedelta(minutes=10)),
                )
            assert exc_reserva.value.sqlstate == "23505"

            # Una reserva liberada no compite con el índice parcial.
            cur.execute(
                "INSERT INTO reserva_silla (id_compra, id_viaje, id_silla, "
                "fecha_hora_expiracion, estado) "
                "VALUES (%s, %s, %s, %s, 'LIBERADA')",
                (compra, viaje1, silla, now + timedelta(minutes=10)),
            )

            # El índice parcial de tiquetes vendidos también protege la silla.
            cur.execute(
                "INSERT INTO pasajero (id_compra, nombre, documento) "
                "VALUES (%s, 'Pasajero', '123') RETURNING id_pasajero",
                (compra,),
            )
            pasajero = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO tiquete (codigo_tiquete, id_compra, id_viaje, "
                "id_pasajero, id_silla, precio, estado) "
                "VALUES ('T-1', %s, %s, %s, %s, 1000, 'VENDIDO')",
                (compra, viaje1, pasajero, silla),
            )
            with pytest.raises(psycopg.errors.UniqueViolation) as exc_tiquete:
                cur.execute(
                    "INSERT INTO tiquete (codigo_tiquete, id_compra, id_viaje, "
                    "id_pasajero, id_silla, precio, estado) "
                    "VALUES ('T-2', %s, %s, %s, %s, 1000, 'VENDIDO')",
                    (compra, viaje1, pasajero, silla),
                )
            assert exc_tiquete.value.sqlstate == "23505"

            cur.execute(
                "INSERT INTO tiquete (codigo_tiquete, id_compra, id_viaje, "
                "id_pasajero, id_silla, precio, estado) "
                "VALUES ('T-3', %s, %s, %s, %s, 1000, 'CANCELADO')",
                (compra, viaje1, pasajero, silla),
            )
