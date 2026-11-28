"""Pruebas de integración contra PostgreSQL 18 real (testcontainers).

Requieren Docker. Se marcan con ``integration`` y se pueden omitir con:

    pytest -m "not integration"
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep

import psycopg
import pytest
from psycopg import sql

from helpers import PostgresContainer, run_alembic

TABLAS = 17


@pytest.mark.integration
def test_0002_preserva_filas_y_admite_contratos_nuevos() -> None:
    with PostgresContainer("postgres:18-alpine") as postgres:
        url = postgres.get_connection_url(driver=None)
        async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        run_alembic(async_url, "upgrade 0001_esquema_inicial")
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("INSERT INTO ciudad (nombre, departamento) VALUES ('Origen', 'D')")
            conn.execute(
                "INSERT INTO usuario (nombre, correo, password_hash, telefono) "
                "VALUES ('U', 'u@example.com', '$2b$legacy', '555')"
            )

        run_alembic(async_url, "upgrade head")
        with psycopg.connect(url, autocommit=True) as conn:
            assert conn.execute(
                "SELECT nombre, departamento, codigo_dane, latitud, longitud FROM ciudad"
            ).fetchone() == ("Origen", "D", None, None, None)
            assert conn.execute(
                "SELECT password_hash, telefono, proveedor_auth, google_sub, "
                "documento_cifrado, telefono_cifrado, documento_hash FROM usuario"
            ).fetchone() == ("$2b$legacy", "555", "local", None, None, None, None)

            # Los códigos son cadenas de cinco dígitos; el ejemplo no es parte del catálogo.
            conn.execute(
                "INSERT INTO ciudad (nombre, departamento, codigo_dane, latitud, longitud) "
                "VALUES ('Prueba', 'D', '00001', 0, 0)"
            )
            with pytest.raises(psycopg.errors.UniqueViolation):
                conn.execute("INSERT INTO ciudad (nombre, departamento, codigo_dane) "
                             "VALUES ('Duplicado', 'D', '00001')")
            for code, lat, lon in [("1234", None, None), (None, 0, None),
                                   (None, 91, 0), (None, 0, -181)]:
                with pytest.raises(psycopg.errors.CheckViolation):
                    conn.execute(
                        "INSERT INTO ciudad (nombre, departamento, codigo_dane, latitud, longitud) "
                        "VALUES ('Inválida', 'D', %s, %s, %s)", (code, lat, lon),
                    )
            assert conn.execute("SELECT count(*) FROM ciudad").fetchone() == (2,)

            conn.execute(
                "INSERT INTO usuario (nombre, correo, proveedor_auth, google_sub) "
                "VALUES ('G', 'g@example.com', 'google', 'subject-1')"
            )
            assert conn.execute("SELECT password_hash FROM usuario WHERE google_sub IS NOT NULL").fetchone() == (None,)
            with pytest.raises(psycopg.errors.UniqueViolation):
                conn.execute("INSERT INTO usuario (nombre, correo, proveedor_auth, google_sub) "
                             "VALUES ('D', 'd@example.com', 'google', 'subject-1')")
            for provider, subject, password in [("local", None, None), ("local", "sub", "hash"),
                                                ("google", None, None), ("other", None, "hash")]:
                with pytest.raises(psycopg.errors.CheckViolation):
                    conn.execute(
                        "INSERT INTO usuario (nombre, correo, proveedor_auth, google_sub, password_hash) "
                        "VALUES ('I', 'i@example.com', %s, %s, %s)", (provider, subject, password),
                    )
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute("UPDATE usuario SET telefono_cifrado = %s WHERE telefono IS NOT NULL", (b"cipher",))
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute("UPDATE usuario SET documento_hash = %s WHERE google_sub IS NOT NULL", (b"x" * 32,))
            assert conn.execute("SELECT count(*) FROM usuario").fetchone() == (2,)

        with pytest.raises(AssertionError, match="0002: existen identidades Google o datos cifrados"):
            run_alembic(async_url, "downgrade 0001_esquema_inicial")
        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0002_contratos_equipo",)
            assert conn.execute("SELECT google_sub FROM usuario WHERE correo = 'g@example.com'").fetchone() == ("subject-1",)


@pytest.mark.integration
@pytest.mark.parametrize(
    "municipio",
    [("00001", None, None), (None, 0.0, 0.0)],
    ids=["codigo_sin_coordenadas", "coordenadas_sin_codigo"],
)
def test_0002_rechaza_downgrade_que_perderia_catalogo(municipio) -> None:
    with PostgresContainer("postgres:18-alpine") as postgres:
        url = postgres.get_connection_url(driver=None)
        async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        run_alembic(async_url, "upgrade head")
        columns = "id_ciudad, nombre, departamento, codigo_dane, latitud, longitud"
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO ciudad (nombre, departamento, codigo_dane, latitud, longitud) "
                "VALUES ('Prueba', 'D', %s, %s, %s)", municipio,
            )
            conn.execute("INSERT INTO ciudad (nombre, departamento) VALUES ('Legada', 'D')")
            before = conn.execute(f"SELECT {columns} FROM ciudad ORDER BY id_ciudad").fetchall()
            assert len(before) == 2

        with pytest.raises(AssertionError, match="0002: existen códigos DANE o coordenadas"):
            run_alembic(async_url, "downgrade 0001_esquema_inicial")

        with psycopg.connect(url) as conn:
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0002_contratos_equipo",)
            assert conn.execute(f"SELECT {columns} FROM ciudad ORDER BY id_ciudad").fetchall() == before


@pytest.mark.integration
@pytest.mark.parametrize("isolation", ["repeatable read", "read committed"])
@pytest.mark.parametrize("table", ["ciudad", "usuario"])
def test_0002_preserva_escritura_concurrente_al_bajar(table: str, isolation: str) -> None:
    with PostgresContainer("postgres:18-alpine") as postgres:
        url = postgres.get_connection_url(driver=None)
        async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        run_alembic(async_url, "upgrade head")
        with psycopg.connect(url, autocommit=True) as setup:
            database = sql.Identifier(setup.info.dbname)
            setup.execute(sql.SQL("ALTER DATABASE {} SET default_transaction_isolation TO {}").format(
                database, sql.Literal(isolation),
            ))
            setup.execute(sql.SQL("ALTER DATABASE {} SET statement_timeout TO '20s'").format(database))
            setup.execute("INSERT INTO ciudad (nombre, departamento) VALUES ('Prueba', 'D')")
            setup.execute(
                "INSERT INTO usuario (nombre, correo, password_hash) VALUES ('U', 'u@example.com', 'x')"
            )

        if table == "ciudad":
            column, value, stored = "codigo_dane", "00001", "00001"
            guard = "0002: existen códigos DANE o coordenadas"
        else:
            column, value, stored = "telefono_cifrado", b"cipher", r"\x636970686572"
            guard = "0002: existen identidades Google o datos cifrados"

        with psycopg.connect(url, autocommit=True) as observer, ThreadPoolExecutor(max_workers=1) as worker:
            assert observer.execute("SHOW default_transaction_isolation").fetchone() == (isolation,)
            server_version, = observer.execute("SHOW server_version").fetchone()
            # Resolve el OID antes de que el downgrade pueda bloquear la tabla.
            relation, = observer.execute("SELECT to_regclass(%s)::oid", (table,)).fetchone()
            with psycopg.connect(url) as writer:
                writer.execute(
                    sql.SQL("UPDATE {} SET {} = %s").format(sql.Identifier(table), sql.Identifier(column)),
                    (value,),
                )
                migration = worker.submit(run_alembic, async_url, "downgrade 0001_esquema_inicial")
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
                    assert monotonic() < deadline, "el downgrade no esperó un bloqueo ni terminó"
                    sleep(0.02)
                writer.commit()

            error = migration.exception(timeout=25)
            revision, = observer.execute("SELECT version_num FROM alembic_version").fetchone()
            # to_jsonb también permite observar la pérdida de la columna en la versión defectuosa.
            actual, = observer.execute(
                sql.SQL("SELECT to_jsonb(t) ->> %s FROM {} AS t").format(sql.Identifier(table)), (column,),
            ).fetchone()
            assert (error is not None, revision, actual) == (True, "0002_contratos_equipo", stored), (
                f"PostgreSQL {server_version}, {isolation}, espera de AccessExclusiveLock={waiting}"
            )
            if isolation == "read committed":
                assert waiting
            else:
                guard = "0002: downgrade requiere READ COMMITTED"
            assert isinstance(error, AssertionError) and guard in str(error)


@pytest.fixture(scope="module")
def postgres_0002_url():
    with PostgresContainer("postgres:18-alpine") as postgres:
        url = postgres.get_connection_url(driver=None)
        run_alembic(url.replace("postgresql://", "postgresql+asyncpg://", 1), "upgrade head")
        yield url


@pytest.mark.integration
@pytest.mark.parametrize(
    ("column", "constraint", "value"),
    [
        ("google_sub", "ck_usuario_proveedor_auth", " \t\n\v\f\r"),
        ("google_sub", "ck_usuario_proveedor_auth", "\u00a0\u202f\u3000"),
        ("documento_cifrado", "ck_usuario_documento_cifrado", b""),
        ("telefono_cifrado", "ck_usuario_telefono_cifrado", b""),
    ],
    ids=["sub_ascii", "sub_unicode", "documento_vacio", "telefono_vacio"],
)
def test_0002_rechaza_datos_de_seguridad_vacios(
    postgres_0002_url: str, column: str, constraint: str, value: str | bytes,
) -> None:
    with psycopg.connect(postgres_0002_url) as conn:
        row = conn.execute(
            "INSERT INTO usuario (nombre, correo, proveedor_auth, google_sub, "
            "documento_cifrado, documento_hash, telefono_cifrado) "
            "VALUES ('Prueba', 'prueba@example.com', 'google', 'subject-1', %s, %s, %s) "
            "RETURNING id_usuario",
            (b"documento", b"x" * 32, b"telefono"),
        ).fetchone()
        snapshot = (
            "SELECT google_sub, documento_cifrado, documento_hash, telefono_cifrado, telefono "
            "FROM usuario WHERE id_usuario = %s"
        )
        before = conn.execute(snapshot, row).fetchone()
        assert before == ("subject-1", b"documento", b"x" * 32, b"telefono", None)
        with pytest.raises(psycopg.errors.CheckViolation) as err, conn.transaction():
            conn.execute(
                sql.SQL("UPDATE usuario SET {} = %s WHERE id_usuario = %s").format(sql.Identifier(column)),
                (value, row[0]),
            )
        assert err.value.sqlstate == "23514"
        assert err.value.diag.constraint_name == constraint
        assert conn.execute(snapshot, row).fetchone() == before
        conn.rollback()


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
            cur.execute("INSERT INTO ciudad (nombre, departamento) VALUES ('Legada', 'D')")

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
            cur.execute(
                "TRUNCATE cancelacion, transaccion_pago, datos_pse, datos_tarjeta, "
                "pago, tiquete, reserva_silla, pasajero, compra, viaje, silla_bus, "
                "bus, conductor, ruta, ciudad, token_recuperacion, usuario "
                "RESTART IDENTITY CASCADE"
            )

            now = datetime.now(UTC).replace(microsecond=0)
            cur.execute(
                "INSERT INTO ciudad (nombre, departamento) VALUES ('Origen','D'),"
                "('Destino','D') RETURNING id_ciudad"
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
                    "fecha_hora_salida, fecha_hora_llegada, precio_pasaje, estado) "
                    "VALUES (%s, %s, %s, %s, %s, 1000, %s) RETURNING id_viaje",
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
