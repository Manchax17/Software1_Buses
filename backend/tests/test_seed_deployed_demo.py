"""Modo demo-desplegada de seed_prod sobre PostgreSQL 18 descartable y migrado.

Ninguna prueba toca AWS ni la base desplegada: el contenedor es descartable y
los datos financieros sólo se consultan para probar que la semilla no los crea.
"""

import asyncio
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import monotonic, sleep
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from psycopg import sql
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from compartido import utils
from compartido.database import get_session
from helpers import BACKEND_DIR, PostgresContainer, run_alembic
from main import app
from test_seed_prod import datos, error, ok, snapshot

pytestmark = pytest.mark.integration

BOGOTA = ZoneInfo("America/Bogota")
AHORA = "2026-11-20T12:00:00-05:00"
MADUREZ = "2026-12-10T12:00:00-05:00"
BASE = "transporte_prod_test"
DESPLEGADA = ("--modo", "demo-desplegada", "--confirmar-base", BASE, "--confirmar-demo-desplegada")
VENTANA = ("--fecha-inicio", "2026-12-01", "--dias", "31")
MISMATCH = "El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, SEED_DB_NAME y --confirmar-base."
FINANCIERAS = (
    "compra", "pasajero", "tiquete", "pago", "reserva_silla", "transaccion_pago",
    "datos_pse", "datos_tarjeta", "cancelacion", "wompi_intento", "wompi_transaccion",
    "wompi_incidencia", "wompi_obligacion_reembolso",
)


@pytest.fixture
def base():
    with PostgresContainer("postgres:18-alpine", dbname=BASE) as postgres:
        url = postgres.get_connection_url(driver=None)
        async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        run_alembic(async_url, "upgrade head")
        with psycopg.connect(url, autocommit=True) as conn:
            assert 180000 <= conn.info.server_version < 190000
            yield conn, async_url


def ejecutar(*args, url, entorno=None, entrada="", ahora=AHORA):
    env = os.environ.copy()
    nombre = urlsplit(url).path[1:]
    env.update(DATABASE_URL=url, ENVIRONMENT="prod", SCHEDULER_ENABLED="false",
               SEED_DB_MODE="demo-desplegada", SEED_DB_HOST=urlsplit(url).hostname,
               SEED_DB_NAME=nombre, SEED_DEPLOYED_DEMO_AUTORIZADA="true", WOMPI_ENABLED="false")
    env.update(entorno or {})
    return subprocess.run(
        [sys.executable, "-c", f"""
import runpy, sys
from datetime import datetime
from compartido import utils
utils.utc_now = lambda: datetime.fromisoformat({ahora!r})
sys.argv = ['scripts/seed_prod.py', *sys.argv[1:]]
runpy.run_path('scripts/seed_prod.py', run_name='__main__')
""", *args], cwd=BACKEND_DIR, env=env, input=entrada, capture_output=True, text=True, timeout=90,
    )


def usuarios_sinteticos(conn, cantidad=3):
    for indice in range(cantidad):
        conn.execute('''INSERT INTO usuario (nombre, correo, rol, estado, password_hash, google_sub)
            VALUES (%s, %s, %s, %s, %s, %s)''',
            (f"Cuenta Desplegada {indice}", f"desplegada-{indice}@ejemplo.com",
             "ADMINISTRADOR" if indice == 0 else "CLIENTE", "ACTIVO",
             "$2b$12$" + "x" * 53 if indice != 2 else None,
             "google-sintetico" if indice == 2 else None))


def contar(conn, tabla):
    return conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabla))).fetchone()[0]


def test_desplegada_exige_autorizacion_propia_y_confirmacion(base):
    conn, url = base
    inicial = snapshot(conn)
    for entorno in ({"SEED_DEPLOYED_DEMO_AUTORIZADA": ""}, {"SEED_DEPLOYED_DEMO_AUTORIZADA": "false"},
                    {"SEED_DEPLOYED_DEMO_AUTORIZADA": "1"}):
        error(ejecutar(*DESPLEGADA, *VENTANA, url=url, entorno=entorno),
              "La modalidad desplegada requiere SEED_DEPLOYED_DEMO_AUTORIZADA=true.")
        assert snapshot(conn) == inicial
    sin_confirmacion = (*DESPLEGADA[:-1], *VENTANA)
    rechazo = ejecutar(*sin_confirmacion, url=url)
    assert (rechazo.returncode, rechazo.stdout) == (2, "")
    assert rechazo.stderr.endswith(
        "seed_prod.py: error: el modo demo-desplegada requiere --confirmar-demo-desplegada\n")
    assert snapshot(conn) == inicial


def test_desplegada_rechaza_base_host_y_destino_incorrectos(base):
    conn, url = base
    inicial = snapshot(conn)
    for reemplazo, entorno in (
        (("--confirmar-base", "otra_base"), {}),
        ((), {"SEED_DB_HOST": "otro-host"}),
        ((), {"SEED_DB_NAME": "otra_base"}),
        ((), {"SEED_DB_MODE": "academica"}),
        ((), {"SEED_DB_MODE": "operativa"}),
    ):
        error(ejecutar(*DESPLEGADA, *VENTANA, *reemplazo, url=url, entorno=entorno), MISMATCH)
        assert snapshot(conn) == inicial
    # La base exclusiva del modo académico nunca es objetivo de esta modalidad.
    error(ejecutar(*DESPLEGADA, *VENTANA, "--confirmar-base", "transporte_demo", url=url), MISMATCH)
    assert snapshot(conn) == inicial


def test_desplegada_rechaza_scheduler_activo(base):
    conn, url = base
    inicial = snapshot(conn)
    error(ejecutar(*DESPLEGADA, *VENTANA, "--dry-run", url=url,
                   entorno={"SCHEDULER_ENABLED": "true"}), "Se requiere SCHEDULER_ENABLED=false.")
    assert snapshot(conn) == inicial


def test_desplegada_admite_wompi_sandbox_y_rechaza_pagos_reales(base):
    conn, url = base
    inicial = snapshot(conn)
    sandbox = {
        "WOMPI_ENABLED": "true", "WOMPI_ENVIRONMENT": "sandbox",
        "WOMPI_PUBLIC_KEY": "pub_test_sintetica", "WOMPI_PRIVATE_KEY": "prv_test_sintetica",
        "WOMPI_INTEGRITY_SECRET": "test_integrity_sintetica",
        "WOMPI_EVENTS_SECRET": "test_events_sintetica",
        "FRONTEND_URL": "https://portal.example.com",
    }
    ok(ejecutar(*DESPLEGADA, *VENTANA, "--dry-run", url=url, entorno=sandbox), "Simulación de solo lectura.")
    assert snapshot(conn) == inicial
    real = ejecutar(*DESPLEGADA, *VENTANA, "--dry-run", url=url,
                    entorno={**sandbox, "WOMPI_ENVIRONMENT": "production"})
    # Con pagos reales la configuración de la aplicación ni siquiera arranca:
    # la comprobación equivalente dentro de la guarda se cubre en las unitarias.
    assert (real.returncode, real.stdout) == (1, "")
    assert "Solo se permite Sandbox" in real.stderr
    assert "prv_test_sintetica" not in real.stderr and "test_integrity_sintetica" not in real.stderr
    assert snapshot(conn) == inicial


def test_desplegada_dry_run_no_escribe(base):
    conn, url = base
    usuarios_sinteticos(conn)
    inicial = snapshot(conn)
    ok(ejecutar(*DESPLEGADA, *VENTANA, "--dry-run", url=url),
       "Simulación de solo lectura.", "ciudades: previstos=6 reutilizados=0 omitidos=0",
       "rutas: previstos=10 reutilizados=0 omitidos=0", "buses: previstos=20 reutilizados=0 omitidos=0",
       "sillas: previstos=583 reutilizados=0 omitidos=0", "conductores: previstos=30 reutilizados=0 omitidos=0",
       "viajes: previstos=620 reutilizados=0 omitidos=0")
    assert snapshot(conn) == inicial


def test_desplegada_genera_el_calendario_y_conserva_usuarios(base):
    conn, url = base
    usuarios_sinteticos(conn)
    antes_usuarios = datos(conn)[0]
    ok(ejecutar(*DESPLEGADA, *VENTANA, url=url, ahora=MADUREZ),
       "viajes: creados=620 reutilizados=0 omitidos=0", "Errores: 0")
    assert (contar(conn, "ciudad"), contar(conn, "ruta"), contar(conn, "bus"),
            contar(conn, "silla_bus"), contar(conn, "conductor"), contar(conn, "viaje"),
            contar(conn, "usuario")) == (6, 10, 20, 583, 30, 620, 3)
    assert conn.execute("SELECT array_agg(DISTINCT capacidad ORDER BY capacidad) FROM bus").fetchone() == ([19, 30, 40],)
    assert datos(conn)[0] == antes_usuarios
    for tabla in FINANCIERAS:
        assert contar(conn, tabla) == 0, tabla
    corte = datetime.fromisoformat(MADUREZ)
    estados = {}
    for salida, llegada, estado in conn.execute("SELECT fecha_hora_salida, fecha_hora_llegada, estado FROM viaje"):
        esperado = ("FINALIZADO" if llegada <= corte else
                    "EN_CURSO" if salida <= corte else "PROGRAMADO")
        assert estado == esperado
        estados[estado] = estados.get(estado, 0) + 1
    assert set(estados) == {"FINALIZADO", "EN_CURSO", "PROGRAMADO"}
    assert estados["PROGRAMADO"] > 0
    dias = conn.execute("""SELECT min((fecha_hora_salida AT TIME ZONE 'America/Bogota')::date),
        max((fecha_hora_salida AT TIME ZONE 'America/Bogota')::date) FROM viaje""").fetchone()
    assert dias == (datetime(2026, 12, 1).date(), datetime(2026, 12, 31).date())


def test_desplegada_segunda_ejecucion_no_duplica(base):
    conn, url = base
    usuarios_sinteticos(conn)
    ok(ejecutar(*DESPLEGADA, *VENTANA, url=url), "viajes: creados=620 reutilizados=0 omitidos=0")
    esperado = snapshot(conn)
    ok(ejecutar(*DESPLEGADA, *VENTANA, url=url), "viajes: creados=0 reutilizados=620 omitidos=0")
    assert snapshot(conn) == esperado
    assert (contar(conn, "viaje"), contar(conn, "bus"), contar(conn, "conductor"), contar(conn, "ruta")) == (620, 20, 30, 10)


def test_desplegada_rechaza_recursos_incompatibles(base):
    conn, url = base
    conn.execute("INSERT INTO bus (placa, capacidad) VALUES ('D26-01', 30)")
    antes = snapshot(conn)
    error(ejecutar(*DESPLEGADA, *VENTANA, "--dry-run", url=url),
          "El bus D26-01 no coincide con la flota académica.")
    assert snapshot(conn) == antes
    conn.execute("UPDATE bus SET capacidad=19 WHERE placa='D26-01'")
    conn.execute('''INSERT INTO silla_bus (id_bus, numero) SELECT 1, lpad(n::text, 2, '0')
        FROM generate_series(1, 19) n''')
    conn.execute("UPDATE silla_bus SET estado='INHABILITADA' WHERE numero='01'")
    antes = snapshot(conn)
    error(ejecutar(*DESPLEGADA, *VENTANA, url=url), "El bus D26-01 no coincide con la flota académica.")
    assert snapshot(conn) == antes


def test_desplegada_rechaza_un_calendario_ajeno(base):
    conn, url = base
    ok(ejecutar(*DESPLEGADA, *VENTANA, url=url), "viajes: creados=620 reutilizados=0 omitidos=0")
    ajeno = conn.execute('''INSERT INTO viaje (id_ruta, id_bus, id_conductor, fecha_hora_salida, fecha_hora_llegada)
        SELECT 1, 1, 1, '2026-12-01T08:00+00', '2026-12-01T09:50+00' RETURNING id_viaje''').fetchone()[0]
    antes = snapshot(conn)
    error(ejecutar(*DESPLEGADA, *VENTANA, "--dry-run", url=url),
          f"La flota académica existente no acredita un calendario completo. Fecha: 2026-12-01. IDs ajenos: {ajeno}.")
    assert snapshot(conn) == antes


def test_desplegada_rollback_completo(base):
    conn, url = base
    usuarios_sinteticos(conn)
    conn.execute('''CREATE FUNCTION public.fallo() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'detalle-interno-no-publicar'; END $$''')
    conn.execute("CREATE TRIGGER fallo BEFORE INSERT ON viaje FOR EACH STATEMENT EXECUTE FUNCTION public.fallo()")
    antes = snapshot(conn)
    error(ejecutar(*DESPLEGADA, *VENTANA, url=url), "Falló la transacción de semilla en PostgreSQL.")
    assert datos(conn) == antes[0]
    assert (contar(conn, "ciudad"), contar(conn, "bus"), contar(conn, "viaje")) == (0, 0, 0)
    conn.execute("ALTER TABLE viaje DISABLE TRIGGER fallo")
    ok(ejecutar(*DESPLEGADA, *VENTANA, url=url), "viajes: creados=620 reutilizados=0 omitidos=0")


def test_desplegada_concurrente_no_duplica(base):
    conn, url = base
    conn.execute('''CREATE FUNCTION public.pausa() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN PERFORM pg_advisory_xact_lock(21934); RETURN NULL; END $$''')
    conn.execute("CREATE TRIGGER pausa BEFORE INSERT ON ciudad FOR EACH STATEMENT EXECUTE FUNCTION public.pausa()")
    inicial = snapshot(conn)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(21934)")
            primera = executor.submit(ejecutar, *DESPLEGADA, *VENTANA, url=url)
            limite = monotonic() + 20
            while not conn.execute('''SELECT EXISTS (SELECT 1 FROM pg_locks
                WHERE locktype='advisory' AND objid=21934 AND NOT granted)''').fetchone()[0]:
                assert monotonic() < limite, "La primera invocación no alcanzó el trigger de la prueba"
                sleep(0.05)
            error(ejecutar(*DESPLEGADA, *VENTANA, url=url),
                  "Hay otra semilla en ejecución; no se aplicaron cambios.")
            assert datos(conn) == inicial[0]
        ok(primera.result(timeout=90), "viajes: creados=620 reutilizados=0 omitidos=0")
    assert (contar(conn, "viaje"), contar(conn, "ciudad")) == (620, 6)
    ok(ejecutar(*DESPLEGADA, *VENTANA, url=url), "viajes: creados=0 reutilizados=620 omitidos=0")
    assert contar(conn, "viaje") == 620


async def consultas_api(async_url):
    engine = create_async_engine(async_url)
    sesiones = async_sessionmaker(engine)

    async def get_test_session():
        async with sesiones() as session:
            yield session

    app.dependency_overrides[get_session] = get_test_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            futuros = await client.get("/api/viajes", params={
                "origen": "Pamplona", "destino": "Cúcuta", "fecha": "2026-12-15"})
            assert futuros.status_code == 200, futuros.text
            viajes = futuros.json()
            assert len(viajes) == 4
            for viaje in viajes:
                assert (viaje["origen"], viaje["destino"], viaje["estado"]) == (
                    "Pamplona", "Cúcuta", "PROGRAMADO")
                assert viaje["sillas_disponibles"] == viaje["capacidad_bus"]
                assert datetime.fromisoformat(viaje["fecha_hora_salida"]).astimezone(BOGOTA).day == 15
                detalle = await client.get(f'/api/viajes/{viaje["id_viaje"]}')
                assert detalle.status_code == 200, detalle.text
                sillas = detalle.json()["sillas"]
                assert len(sillas) == viaje["capacidad_bus"]
                assert {silla["estado"] for silla in sillas} == {"LIBRE"}
            pasados = await client.get("/api/viajes", params={
                "origen": "Pamplona", "destino": "Cúcuta", "fecha": "2026-12-01"})
            assert pasados.status_code == 200
            assert pasados.json() == []
    finally:
        app.dependency_overrides.pop(get_session)
        await engine.dispose()


def test_desplegada_viajes_futuros_disponibles_en_la_api(base, monkeypatch):
    conn, url = base
    usuarios_sinteticos(conn)
    ok(ejecutar(*DESPLEGADA, *VENTANA, url=url, ahora=MADUREZ), "viajes: creados=620 reutilizados=0 omitidos=0")
    monkeypatch.setattr(utils, "utc_now", lambda: datetime.fromisoformat(MADUREZ).astimezone(UTC))
    asyncio.run(consultas_api(url))


def test_imagen_docker_copia_los_scripts_del_modo_desplegado():
    dockerfile = (BACKEND_DIR / "Dockerfile").read_text(encoding="utf-8")
    for script in ("seed_prod.py", "seed_guard.py", "seed_operativa.py"):
        assert script in dockerfile
