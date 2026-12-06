"""Semilla operativa a través del CLI y del API que consume el frontend."""

import asyncio
import os
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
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

pytestmark = pytest.mark.integration
BASE = "semilla_test"
BOGOTA = ZoneInfo("America/Bogota")
CORTE = datetime(2026, 12, 4, 0, 30, tzinfo=BOGOTA)
FRECUENCIAS = {"Cúcuta": 4, "Bucaramanga": 3, "Bogotá": 1, "Málaga": 1, "Chinácota": 1}
TARIFAS = {"Cúcuta": 30000, "Bucaramanga": 55000, "Bogotá": 130000, "Málaga": 45000, "Chinácota": 22000}
TABLAS = ("ciudad", "ruta", "bus", "conductor", "silla_bus", "viaje", "usuario", "compra", "pasajero", "reserva_silla", "tiquete", "pago")


@pytest.fixture
def base_operativa():
    with PostgresContainer("postgres:18-alpine", dbname=BASE) as postgres:
        url = postgres.get_connection_url(driver=None)
        async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        run_alembic(async_url, "upgrade head")
        yield url, async_url


def ejecutar(async_url, *args, ahora=CORTE, entorno="test"):
    # Inyectar el reloj sin agregar flags de prueba al CLI público.
    valor = ahora.isoformat()
    return subprocess.run(
        [sys.executable, "-c", f"""
import runpy, sys
from datetime import datetime
from compartido import utils
utils.utc_now = lambda: datetime.fromisoformat({valor!r})
sys.argv = ['scripts/seed_dev.py', *sys.argv[1:]]
runpy.run_path('scripts/seed_dev.py', run_name='__main__')
""", *args],
        cwd=BACKEND_DIR, capture_output=True, text=True, timeout=30,
        env={**os.environ, "DATABASE_URL": async_url, "ENVIRONMENT": entorno,
             "PYTHONPATH": str(BACKEND_DIR / "src")},
    )


def conteos(conn):
    return tuple(conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabla))).fetchone()[0]
                 for tabla in TABLAS)


async def consultas_http(async_url):
    engine = create_async_engine(async_url)
    sesiones = async_sessionmaker(engine)

    async def get_test_session():
        async with sesiones() as session:
            yield session

    app.dependency_overrides[get_session] = get_test_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for dia in (1, 15, 24, 31):
                for ciudad, cantidad in FRECUENCIAS.items():
                    for origen, destino in (("Pamplona", ciudad), (ciudad, "Pamplona")):
                        res = await client.get("/api/viajes", params={
                            "origen": origen, "destino": destino, "fecha": f"2026-12-{dia:02d}",
                        })
                        assert res.status_code == 200, res.text
                        viajes = res.json()
                        assert len(viajes) == (0 if dia == 1 else cantidad)
                        for viaje in viajes:
                            assert (viaje["origen"], viaje["destino"], viaje["estado"]) == (origen, destino, "PROGRAMADO")
                            assert viaje["sillas_disponibles"] == viaje["capacidad_bus"]
                            assert datetime.fromisoformat(viaje["fecha_hora_salida"]).astimezone(BOGOTA).day == dia
                            detalle = await client.get(f'/api/viajes/{viaje["id_viaje"]}')
                            assert detalle.status_code == 200, detalle.text
                            sillas = detalle.json()["sillas"]
                            assert len(sillas) == len({silla["numero"] for silla in sillas}) == viaje["capacidad_bus"]
                            assert {silla["estado"] for silla in sillas} == {"LIBRE"}
    finally:
        app.dependency_overrides.pop(get_session)
        await engine.dispose()


def test_diciembre_con_semilla_previa(base_operativa, monkeypatch):
    url, async_url = base_operativa
    anterior = ejecutar(async_url, ahora=datetime(2026, 11, 20, 12, tzinfo=BOGOTA))
    assert (anterior.returncode, anterior.stderr) == (0, "")
    assert anterior.stdout == (
        "Semillas de desarrollo aplicadas.\n"
        "Administrador: admin@transporte.edu.co / Admin123*\n"
        "Cliente:       cliente@transporte.edu.co / Cliente123*\n"
    )
    args = ("--diciembre-2026", "--confirmar-base", BASE)
    primera = ejecutar(async_url, *args)
    assert (primera.returncode, primera.stderr) == (0, ""), primera.stdout
    segunda = ejecutar(async_url, *args)
    assert (segunda.returncode, segunda.stderr) == (0, ""), segunda.stdout
    with psycopg.connect(url, autocommit=True) as conn:
        assert conteos(conn) == (7, 12, 22, 32, 623, 623, 2, 0, 0, 0, 0, 0)
        viajes = conn.execute("""
            SELECT o.nombre, d.nombre, v.id_bus, v.id_conductor, fecha_hora_salida,
                   fecha_hora_llegada, v.estado, r.tarifa_base, r.duracion_estimada_min
              FROM viaje v JOIN ruta r USING (id_ruta) JOIN ciudad o ON o.id_ciudad = r.id_origen
              JOIN ciudad d ON d.id_ciudad = r.id_destino
              JOIN bus b ON b.id_bus = v.id_bus WHERE b.placa LIKE 'D26-%' ORDER BY fecha_hora_salida
        """).fetchall()
        assert conn.execute("""
            SELECT array_agg(DISTINCT capacidad ORDER BY capacidad), count(*)
              FROM bus WHERE placa LIKE 'D26-%'
        """).fetchone() == ([19, 30, 40], 20)
        assert conn.execute("""
            SELECT count(*) FROM bus b WHERE placa LIKE 'D26-%' AND capacidad <> (
                SELECT count(*) FROM silla_bus s WHERE s.id_bus = b.id_bus AND estado = 'HABILITADA')
        """).fetchone() == (0,)
    assert "viajes: creados=620 reutilizados=0 omitidos=0 actualizados=0" in primera.stdout
    assert "viajes: creados=0 reutilizados=620 omitidos=0 actualizados=0" in segunda.stdout
    assert primera.stdout.endswith("Errores: 0\n") and segunda.stdout.endswith("Errores: 0\n")
    assert len(viajes) == len({(o, d, salida, bus) for o, d, bus, _, salida, *_ in viajes}) == 620
    assert len({v[2] for v in viajes}) == 20 and len({v[3] for v in viajes}) == 30
    esperados = Counter({(dia, o, d): cantidad for dia in range(1, 32) for ciudad, cantidad in FRECUENCIAS.items()
                        for o, d in (("Pamplona", ciudad), (ciudad, "Pamplona"))})
    assert Counter((salida.astimezone(BOGOTA).day, o, d) for o, d, _, _, salida, *_ in viajes) == esperados
    agenda = {}
    for origen, destino, bus, conductor, salida, llegada, estado, tarifa, duracion in viajes:
        sede = destino if origen == "Pamplona" else origen
        previa = {("Pamplona", "Cúcuta"): (25000, 110), ("Bucaramanga", "Pamplona"): (45000, 210)}
        minutos = {"Cúcuta": 120, "Bucaramanga": 210, "Bogotá": 660, "Málaga": 240, "Chinácota": 90}
        assert (tarifa, duracion) == previa.get((origen, destino), (TARIFAS[sede], minutos[sede]))
        assert llegada - salida == timedelta(minutes=duracion)
        assert estado == ("PROGRAMADO" if salida > CORTE else "FINALIZADO" if llegada <= CORTE else "EN_CURSO")
        for recurso in (("bus", bus), ("conductor", conductor)):
            if recurso in agenda:
                ciudad, disponible = agenda[recurso]
                assert origen == ciudad and salida >= disponible
            agenda[recurso] = destino, llegada + timedelta(hours=1)
    assert any(v[4].astimezone(BOGOTA).date() < v[5].astimezone(BOGOTA).date() for v in viajes)
    assert {viaje[6] for viaje in viajes} == {"PROGRAMADO", "EN_CURSO", "FINALIZADO"}
    monkeypatch.setattr(utils, "utc_now", lambda: CORTE.astimezone(UTC))
    asyncio.run(consultas_http(async_url))

    fin = ejecutar(async_url, *args, ahora=datetime(2027, 1, 2, 12, tzinfo=BOGOTA))
    vigentes = sum(v[6] != "FINALIZADO" for v in viajes)
    assert (fin.returncode, fin.stderr) == (0, "")
    assert f"viajes: creados=0 reutilizados={620 - vigentes} omitidos=0 actualizados={vigentes}\n" in fin.stdout
    with psycopg.connect(url) as conn:
        assert conteos(conn) == (7, 12, 22, 32, 623, 623, 2, 0, 0, 0, 0, 0)
        assert conn.execute("""
            SELECT v.estado, count(*) FROM viaje v JOIN bus b USING (id_bus)
             WHERE b.placa LIKE 'D26-%' GROUP BY v.estado
        """).fetchall() == [("FINALIZADO", 620)]


def test_destino_explicito_y_rechazo_sin_filas_parciales(base_operativa):
    url, async_url = base_operativa
    with psycopg.connect(url, autocommit=True) as conn:
        inicial = conteos(conn)
        for entorno, destino in (("test", "otra_test"), ("production", BASE)):
            res = ejecutar(async_url, "--diciembre-2026", "--confirmar-base", destino, entorno=entorno)
            assert (res.returncode, res.stdout, res.stderr) == (
                1, "", "Error de semilla (1 error): se requiere PostgreSQL local de desarrollo/pruebas y confirmar su nombre (_dev o _test).\n"
            )
            assert conteos(conn) == inicial
        conn.execute("INSERT INTO bus (placa, capacidad) VALUES ('D26-01', 1)")
        antes = conteos(conn)
        res = ejecutar(async_url, "--diciembre-2026", "--confirmar-base", BASE)
        assert (res.returncode, res.stdout, res.stderr) == (
            1, "", "Error de semilla (1 error): el bus D26-01 no coincide con la flota de demostración.\n"
        )
        assert conteos(conn) == antes
        assert conn.execute("SELECT placa, capacidad FROM bus").fetchall() == [("D26-01", 1)]

        with conn.transaction():
            conn.execute("LOCK TABLE viaje IN ROW EXCLUSIVE MODE")
            res = ejecutar(async_url, "--diciembre-2026", "--confirmar-base", BASE)
            assert (res.returncode, res.stdout, res.stderr) == (
                1, "", "Error de semilla (1 error): hay una escritura concurrente en viajes; no se aplicó la semilla.\n"
            )
            assert conteos(conn) == antes
