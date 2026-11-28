"""Pruebas de integración contra PostgreSQL 18 real (testcontainers).

Requieren Docker. Se marcan con ``integration`` y se pueden omitir con:

    pytest -m "not integration"
"""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from helpers import PostgresContainer, run_alembic

TABLAS = 17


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
