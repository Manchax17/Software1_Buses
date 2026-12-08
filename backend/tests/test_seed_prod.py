"""Contrato público de seed_prod sobre PostgreSQL 18 descartable y migrado."""

import os
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg import sql

from compartido.security import hash_password, verify_password
from helpers import BACKEND_DIR, PostgresContainer, run_alembic


BOGOTA = ZoneInfo("America/Bogota")
AHORA = "2026-11-20T12:00:00-05:00"
ADMIN = ("--nombre-admin", "Admin Inicial", "--correo-admin", "Admin@Ejemplo.com")
PASSWORD = "Una-clave-sintetica-123"
TABLAS = ("usuario", "ciudad", "ruta", "bus", "silla_bus", "conductor", "viaje", "compra", "pasajero", "tiquete")
MINIMO = "--modo", "minimo", "--confirmar-base", "bootstrap_test"
ACADEMICO = "--modo", "academico", "--confirmar-base", "transporte_demo"
VENTANA = "--fecha-inicio", "2026-12-01", "--dias", "3"
DB_EXPLICITA = "El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, SEED_DB_NAME y --confirmar-base."


@pytest.fixture
def base(request):
    nombre = request.param
    with PostgresContainer("postgres:18-alpine", dbname=nombre) as postgres:
        url = postgres.get_connection_url(driver=None)
        async_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        run_alembic(async_url, "upgrade head")
        with psycopg.connect(url, autocommit=True) as conn:
            assert 180000 <= conn.info.server_version < 190000
            yield conn, async_url


@pytest.fixture
def directorio_catalogo():
    with TemporaryDirectory(prefix="seed-prod-catalogo-") as directorio:
        yield Path(directorio)


def ejecutar(*args, url=None, entrada="", ahora=AHORA, entorno=None):
    env = os.environ.copy()
    if url:
        nombre = urlsplit(url).path[1:]
        env.update(DATABASE_URL=url, ENVIRONMENT="test", SCHEDULER_ENABLED="false",
                   SEED_DB_MODE="academica" if nombre == "transporte_demo" else "operativa",
                   SEED_DB_HOST=urlsplit(url).hostname, SEED_DB_NAME=nombre)
    env.update(entorno or {})
    return subprocess.run(
        [sys.executable, "-c", f"""
import runpy, sys
from datetime import datetime
from compartido import utils
utils.utc_now = lambda: datetime.fromisoformat({ahora!r})
sys.argv = ['scripts/seed_prod.py', *sys.argv[1:]]
runpy.run_path('scripts/seed_prod.py', run_name='__main__')
""", *args], cwd=BACKEND_DIR, env=env, input=entrada, capture_output=True, text=True, timeout=30,
    )


def datos(conn):
    return tuple(conn.execute(sql.SQL("SELECT to_jsonb(t)::text FROM {} t ORDER BY 1").format(
        sql.Identifier(tabla))).fetchall() for tabla in TABLAS)


def snapshot(conn):
    return datos(conn), conn.execute("SELECT sequencename, last_value FROM pg_sequences ORDER BY 1").fetchall()


def error(res, mensaje):
    assert (res.returncode, res.stdout, res.stderr) == (1, "", f"Error de semilla: {mensaje}\n")


def ok(res, *lineas):
    assert (res.returncode, res.stderr) == (0, ""), (res.stdout, res.stderr)
    assert res.stdout.endswith("Errores: 0\n")
    for linea in lineas:
        assert linea + "\n" in res.stdout
    assert PASSWORD not in res.stdout


def catalogo(tmp_path, *, minutos=110, tarifa="25000.00"):
    archivo = tmp_path / "rutas.json"
    archivo.write_text(f'''{{"rutas":[{{"origen":"Pamplona","destino":"Cúcuta",
        "distancia_km":"75.00","duracion_estimada_min":{minutos},"tarifa_base":"{tarifa}"}}]}}''',
                       encoding="utf-8")
    return "--catalogo", str(archivo)


def test_help():
    res = ejecutar("--help")
    assert (res.returncode, res.stderr) == (0, "")
    for texto in ("--modo {minimo,academico,demo-desplegada}", "--confirmar-base", "--confirmar-demo-desplegada",
                  "--nombre-admin", "--correo-admin",
                  "--password-stdin", "--dry-run", "--catalogo", "--fecha-inicio", "--dias", "transporte_demo",
                  "2026-12-01", "SEED_DB_MODE", "SCHEDULER_ENABLED=false"):
        assert texto in res.stdout


def test_cli_rechaza_combinaciones_sin_mostrar_argumentos_desconocidos():
    for args, mensaje in (
        ((*MINIMO, *ADMIN, "--password", PASSWORD), "hay argumentos no reconocidos; consulte --help"),
        ((*MINIMO, "--nombre-admin", "Admin Inicial"), "--nombre-admin y --correo-admin se indican juntos"),
        (ACADEMICO, "el modo académico requiere --fecha-inicio"),
        ((*ACADEMICO, "--fecha-inicio", "2026-02-30"), "--fecha-inicio no es una fecha válida"),
        ((*ACADEMICO, *VENTANA, "--dias", "0"), "--dias debe ser un entero positivo y la ventana debe ser válida"),
    ):
        res = ejecutar(*args)
        assert (res.returncode, res.stdout) == (2, "")
        assert res.stderr.startswith("usage: seed_prod.py")
        assert res.stderr.endswith(f"seed_prod.py: error: {mensaje}\n")
        assert PASSWORD not in res.stderr


@pytest.mark.integration
@pytest.mark.parametrize("base", ["bootstrap_test"], indirect=True)
def test_minimo_plan_aplica_y_reutiliza_sin_contrasena(base, directorio_catalogo):
    conn, url = base
    args = (*MINIMO, *ADMIN, *catalogo(directorio_catalogo), "--password-stdin")
    antes = snapshot(conn)
    ok(ejecutar(*args, "--dry-run", url=url), "Simulación de solo lectura.",
       "administradores: previstos=1 reutilizados=0 omitidos=0", "rutas: previstos=1 reutilizados=0 omitidos=0")
    assert snapshot(conn) == antes
    error(ejecutar(*args, url=url, entrada="muy-corta\n"),
          "La contraseña requiere al menos 16 caracteres y como máximo 72 bytes UTF-8.")
    assert snapshot(conn) == antes
    error(ejecutar(*args, url=url, entrada="é" * 37 + "\n"),
          "La contraseña requiere al menos 16 caracteres y como máximo 72 bytes UTF-8.")
    assert snapshot(conn) == antes
    ok(ejecutar(*args, url=url, entrada=PASSWORD + "\n"), "administradores: creados=1 reutilizados=0 omitidos=0",
       "ciudades: creados=2 reutilizados=0 omitidos=0", "rutas: creados=1 reutilizados=0 omitidos=0")
    (identidad, nombre, correo, password_hash, rol, estado, google_sub), = conn.execute(
        "SELECT id_usuario, nombre, correo, password_hash, rol, estado, google_sub FROM usuario").fetchall()
    assert (identidad, nombre, correo, rol, estado, google_sub) == (1, "Admin Inicial", "admin@ejemplo.com", "ADMINISTRADOR", "ACTIVO", None)
    assert verify_password(PASSWORD, password_hash)
    assert conn.execute("SELECT tarifa_base, duracion_estimada_min FROM ruta").fetchone() == (25000, 110)
    esperado = snapshot(conn)
    discrepante = (*MINIMO, *ADMIN, "--nombre-admin", "Otro Nombre",
                   *catalogo(directorio_catalogo, minutos=111), "--password-stdin")
    ok(ejecutar(*discrepante, url=url), "administradores: creados=0 reutilizados=1 omitidos=0",
       "rutas: creados=0 reutilizados=1 omitidos=0",
       "Administrador (ID 1): se conserva el nombre registrado.",
       "Ruta Pamplona → Cúcuta (ID 1): se conservan 75.00 km, 110 min y 25000.00 COP.")
    assert snapshot(conn) == esperado
    opcion, archivo = catalogo(directorio_catalogo)
    archivo = Path(archivo)
    archivo.write_text(archivo.read_text(encoding="utf-8").replace('"Pamplona","destino":"Cúcuta"',
                                                                  '"Cúcuta","destino":"Pamplona"'), encoding="utf-8")
    ok(ejecutar(*MINIMO, opcion, str(archivo), url=url), "administradores: creados=0 reutilizados=0 omitidos=1",
       "ciudades: creados=0 reutilizados=2 omitidos=0", "rutas: creados=1 reutilizados=0 omitidos=0")
    assert conn.execute("SELECT id_origen, id_destino FROM ruta ORDER BY id_ruta").fetchall() == [(1, 2), (2, 1)]
    assert datos(conn)[0] == esperado[0][0]


@pytest.mark.integration
@pytest.mark.parametrize("base", ["bootstrap_test"], indirect=True)
def test_minimo_rechaza_destino_catalogo_y_cuentas_incompatibles_sin_escribir(base, directorio_catalogo):
    conn, url = base
    args = (*MINIMO, *ADMIN, *catalogo(directorio_catalogo), "--password-stdin")
    inicial = snapshot(conn)
    error(ejecutar(*args, url=url, entorno={"SEED_DB_NAME": "otra"}), DB_EXPLICITA)
    assert snapshot(conn) == inicial
    error(ejecutar(*MINIMO, *ADMIN, *catalogo(directorio_catalogo, minutos=0), "--dry-run", url=url),
          "El catálogo JSON no contiene rutas válidas y únicas.")
    assert snapshot(conn) == inicial
    catalogo(directorio_catalogo)
    hash_valido = hash_password(PASSWORD)
    for indice, (rol, estado, password_hash, sub) in enumerate((
        ("CLIENTE", "ACTIVO", hash_valido, None),
        ("ADMINISTRADOR", "INACTIVO", hash_valido, None),
        ("ADMINISTRADOR", "ACTIVO", None, "id-google-sintetico"),
        ("ADMINISTRADOR", "ACTIVO", "no-local-valida", None),
    )):
        correo = f"preexistente-{indice}@ejemplo.com"
        conn.execute('''INSERT INTO usuario (nombre, correo, rol, estado, password_hash, google_sub)
            VALUES ('Cuenta Sintética', %s, %s, %s, %s, %s)''', (correo, rol, estado, password_hash, sub))
        antes = snapshot(conn)
        for modo in ((), ("--dry-run",)):
            error(ejecutar(*args, "--correo-admin", correo, *modo, url=url),
                  "El correo indicado no pertenece a un administrador local activo compatible.")
            assert snapshot(conn) == antes


@pytest.mark.integration
@pytest.mark.parametrize("base", ["transporte_demo"], indirect=True)
def test_academico_plan_reutiliza_secuencia_utc_tarifa_real_y_estados(base):
    conn, url = base
    conn.execute("INSERT INTO ciudad (nombre) VALUES ('Pamplona'), ('Cúcuta')")
    conn.execute("INSERT INTO ruta (id_origen, id_destino, distancia_km, duracion_estimada_min, tarifa_base) VALUES (1, 2, 76, 110, 25400)")
    inicial = snapshot(conn)
    args = (*ACADEMICO, *VENTANA)
    error(ejecutar(*args, "--confirmar-base", "otra", url=url), DB_EXPLICITA)
    assert snapshot(conn) == inicial
    ok(ejecutar(*args, "--dry-run", url=url), "viajes: previstos=60 reutilizados=0 omitidos=0",
       "Ruta Pamplona → Cúcuta (ID 1): se conservan 76.00 km, 110 min y 25400.00 COP.")
    assert snapshot(conn) == inicial
    ok(ejecutar(*args, *ADMIN, "--password-stdin", url=url, entrada=PASSWORD + "\n"),
       "Ventana académica: 2026-12-01 a 2026-12-03 (America/Bogota).",
       "viajes: creados=60 reutilizados=0 omitidos=0")
    filas = conn.execute('''SELECT o.nombre, d.nombre, b.placa, c.documento, v.fecha_hora_salida,
        v.fecha_hora_llegada, v.estado, r.tarifa_base, v.id_viaje
        FROM viaje v JOIN ruta r USING (id_ruta) JOIN ciudad o ON o.id_ciudad=r.id_origen
        JOIN ciudad d ON d.id_ciudad=r.id_destino JOIN bus b USING (id_bus) JOIN conductor c USING (id_conductor)
        ORDER BY v.fecha_hora_salida, v.id_viaje''').fetchall()
    assert len(filas) == 60
    assert len({viaje[2] for viaje in filas}) == 20 and len({viaje[3] for viaje in filas}) == 30
    assert Counter(d for o, d, *_ in filas if o == "Pamplona") == {
        "Cúcuta": 12, "Bucaramanga": 9, "Málaga": 3, "Chinácota": 3, "Bogotá": 3,
    }
    agenda = {}
    for o, d, bus, conductor, salida, llegada, estado, tarifa, _ in filas:
        assert salida.utcoffset() == llegada.utcoffset() == timedelta(0)
        assert estado == "PROGRAMADO"
        if (o, d) == ("Pamplona", "Cúcuta"):
            assert tarifa == 25400 and llegada - salida == timedelta(minutes=110)
        for recurso in (bus, conductor):
            if recurso in agenda:
                ciudad, disponible = agenda[recurso]
                assert o == ciudad and salida >= disponible
            agenda[recurso] = d, llegada + timedelta(hours=1)
    assert filas[0][4] == datetime(2026, 12, 1, 10, 30, tzinfo=UTC)
    assert any(s.astimezone(BOGOTA).date() < l.astimezone(BOGOTA).date() for *_, s, l, _, _, _ in filas)
    conn.execute("UPDATE viaje SET estado='CANCELADO' WHERE id_viaje=%s", (filas[0][-1],))
    conn.execute("INSERT INTO compra (id_usuario, total) VALUES (1, 25400)")
    conn.execute("INSERT INTO pasajero (id_compra, nombre, documento) VALUES (1, 'Pasajero Sintético', 'DEMO-T2')")
    conn.execute('''INSERT INTO tiquete (codigo_tiquete, id_compra, id_viaje, id_pasajero, id_silla, precio)
        SELECT 'DEMO-T2', 1, v.id_viaje, 1, s.id_silla, 25400 FROM viaje v JOIN silla_bus s USING (id_bus)
        WHERE v.id_viaje=%s AND s.numero='01' ''', (filas[1][-1],))
    conn.execute("UPDATE ruta SET duracion_estimada_min=130 WHERE id_ruta=1")
    antes = snapshot(conn)
    ok(ejecutar(*args, *ADMIN, "--password-stdin", url=url, ahora="2026-12-02T00:00:00-05:00"),
       "viajes: creados=0 reutilizados=59 omitidos=1")
    assert snapshot(conn) == antes
    for opciones, ahora, mensaje in (
        (VENTANA, "2026-12-04T00:00:00-05:00", "La ventana académica ya pasó; indique una nueva ventana."),
        (("--fecha-inicio", "2026-12-04", "--dias", "1"), AHORA,
         "No hay descanso o ubicación válidos para bus en Cúcuta → Pamplona, 2026-12-04T08:30-05:00."),
    ):
        error(ejecutar(*ACADEMICO, *opciones, "--dry-run", ahora=ahora, url=url), mensaje)
        assert snapshot(conn) == antes
    conn.execute("UPDATE ruta SET duracion_estimada_min=110 WHERE id_ruta=1")
    siguiente = (*ACADEMICO, "--fecha-inicio", "2027-01-04", "--dias", "1")
    ok(ejecutar(*siguiente, url=url), "viajes: creados=20 reutilizados=0 omitidos=0")
    assert conn.execute('''SELECT b.placa, c.documento FROM viaje v
        JOIN bus b USING (id_bus) JOIN conductor c USING (id_conductor)
        WHERE fecha_hora_salida='2027-01-04T10:30+00' ''').fetchall() == [("D26-11", "DEMO-D26-01")]
    antes = snapshot(conn)
    ok(ejecutar(*siguiente, url=url), "viajes: creados=0 reutilizados=20 omitidos=0")
    assert snapshot(conn) == antes
    ajeno = conn.execute('''INSERT INTO viaje (id_ruta, id_bus, id_conductor, fecha_hora_salida, fecha_hora_llegada)
        SELECT 1, 1, id_conductor, '2027-01-04T08:00+00', '2027-01-04T09:50+00'
        FROM conductor WHERE documento='DEMO-D26-01' RETURNING id_viaje''').fetchone()[0]
    antes = snapshot(conn)
    error(ejecutar(*siguiente, "--dry-run", url=url),
          f"La flota académica existente no acredita un calendario completo. Fecha: 2027-01-04. IDs ajenos: {ajeno}.")
    assert snapshot(conn) == antes


@pytest.mark.integration
@pytest.mark.parametrize("base", ["transporte_demo"], indirect=True)
def test_academico_colision_no_es_un_calendario_conocido_y_lock(base):
    conn, url = base
    args = (*ACADEMICO, *VENTANA, *ADMIN, "--password-stdin")
    inicial = snapshot(conn)
    with conn.transaction():
        conn.execute("LOCK TABLE viaje IN ROW EXCLUSIVE MODE")
        error(ejecutar(*args, entrada=PASSWORD + "\n", url=url),
              "Hay actividad concurrente en las tablas de semilla; no se aplicaron cambios.")
        assert snapshot(conn) == inicial
    conn.execute("INSERT INTO bus (placa, capacidad) VALUES ('D26-01', 19)")
    antes = snapshot(conn)
    error(ejecutar(*args, "--dry-run", url=url), "El bus D26-01 no coincide con la flota académica.")
    assert snapshot(conn) == antes
    conn.execute("INSERT INTO silla_bus (id_bus, numero) SELECT 1, lpad(n::text, 2, '0') FROM generate_series(1, 19) n")
    antes = snapshot(conn)
    for modo in ((), ("--dry-run",)):
        error(ejecutar(*args, *modo, url=url), "La flota académica existente no acredita un calendario completo.")
        assert snapshot(conn) == antes
    conn.execute("UPDATE silla_bus SET estado='INHABILITADA' WHERE numero='01'")
    antes = snapshot(conn)
    error(ejecutar(*args, url=url), "El bus D26-01 no coincide con la flota académica.")
    assert snapshot(conn) == antes
    conn.execute("UPDATE silla_bus SET estado='HABILITADA' WHERE numero='01'")
    conn.execute('''INSERT INTO conductor (documento, nombre, licencia)
        VALUES ('DEMO-D26-01', 'Conductor ajeno', 'DEMO-C3-D26-01')''')
    antes = snapshot(conn)
    error(ejecutar(*args, "--dry-run", url=url), "El conductor DEMO-D26-01 no coincide con la flota académica.")
    assert snapshot(conn) == antes
    conn.execute("UPDATE conductor SET nombre='Conductor Demo D26 01'")
    conn.execute('''INSERT INTO conductor (documento, nombre, licencia)
        SELECT 'DEMO-D26-' || n, 'Conductor Demo D26 ' || n, 'DEMO-C3-D26-' || n
        FROM (SELECT lpad(i::text, 2, '0') n FROM generate_series(2, 30) i) fichas''')
    conn.execute('''INSERT INTO bus (placa, capacidad)
        SELECT 'D26-' || lpad(i::text, 2, '0'), (ARRAY[19, 30, 40])[1 + (i - 1) % 3]
        FROM generate_series(2, 20) i''')
    conn.execute('''INSERT INTO silla_bus (id_bus, numero)
        SELECT id_bus, lpad(n::text, 2, '0') FROM bus CROSS JOIN LATERAL generate_series(1, capacidad) n
        WHERE placa <> 'D26-01' ''')
    conn.execute("INSERT INTO ciudad (nombre) VALUES ('Pamplona'), ('Cúcuta')")
    conn.execute("INSERT INTO ruta (id_origen, id_destino, distancia_km, duracion_estimada_min, tarifa_base) VALUES (1, 2, 75, 120, 30000)")
    # Una primera salida exacta no convierte una flota preexistente en propia.
    conn.execute('''INSERT INTO viaje (id_ruta, id_bus, id_conductor, fecha_hora_salida, fecha_hora_llegada)
        VALUES (1, 1, 1, '2026-12-01T10:30+00', '2026-12-01T12:30+00')''')
    antes = snapshot(conn)
    error(ejecutar(*args, "--dry-run", url=url),
          "La flota académica existente no acredita un calendario completo. Fecha: 2026-12-01.")
    assert snapshot(conn) == antes


@pytest.mark.integration
@pytest.mark.parametrize("base", ["bootstrap_test"], indirect=True)
def test_dos_invocaciones_excluyentes(base):
    conn, url = base
    # Detener la primera invocación en su INSERT sin tocar el lock real de semilla.
    conn.execute('''CREATE FUNCTION public.pausa() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN PERFORM pg_advisory_xact_lock(21934); RETURN NULL; END $$''')
    conn.execute("CREATE TRIGGER pausa BEFORE INSERT ON usuario FOR EACH STATEMENT EXECUTE FUNCTION public.pausa()")
    args = (*MINIMO, *ADMIN, "--password-stdin")
    inicial = snapshot(conn)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(21934)")
            primera = executor.submit(ejecutar, *args, url=url, entrada=PASSWORD + "\n")
            limite = monotonic() + 10
            while not conn.execute('''SELECT EXISTS (SELECT 1 FROM pg_locks
                WHERE locktype='advisory' AND objid=21934 AND NOT granted)''').fetchone()[0]:
                assert monotonic() < limite, "El primer CLI no alcanzó el trigger de la prueba"
                sleep(0.05)
            antes = datos(conn)  # La primera transacción todavía no es visible.
            error(ejecutar(*args, url=url), "Hay otra semilla en ejecución; no se aplicaron cambios.")
            assert datos(conn) == antes == inicial[0]
        ok(primera.result(timeout=30), "administradores: creados=1 reutilizados=0 omitidos=0")
    assert conn.execute("SELECT count(*) FROM usuario").fetchone() == (1,)
    esperado = snapshot(conn)
    ok(ejecutar(*args, url=url), "administradores: creados=0 reutilizados=1 omitidos=0")
    assert snapshot(conn) == esperado


@pytest.mark.integration
@pytest.mark.parametrize("base", ["transporte_demo"], indirect=True)
def test_academico_diciembre_original_y_rollback(base):
    conn, url = base
    args = (*ACADEMICO, "--fecha-inicio", "2026-12-01")
    # Un trigger en la base descartable inyecta el fallo después de las
    # escrituras de administrador, catálogo y flota.
    conn.execute('''CREATE FUNCTION public.fallo() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'detalle-interno-no-publicar'; END $$''')
    conn.execute("CREATE TRIGGER fallo BEFORE INSERT ON viaje FOR EACH STATEMENT EXECUTE FUNCTION public.fallo()")
    antes = snapshot(conn)
    ok(ejecutar(*args, "--dry-run", url=url), "viajes: previstos=620 reutilizados=0 omitidos=0")
    assert snapshot(conn) == antes
    error(ejecutar(*args, *ADMIN, "--password-stdin", entrada=PASSWORD + "\n", url=url),
          "Falló la transacción de semilla en PostgreSQL.")
    assert datos(conn) == antes[0]  # Las identidades PostgreSQL no son transaccionales.
    conn.execute("ALTER TABLE viaje DISABLE TRIGGER fallo")
    ok(ejecutar(*args, url=url), "viajes: creados=620 reutilizados=0 omitidos=0")
    antes = snapshot(conn)
    ok(ejecutar(*args, url=url), "viajes: creados=0 reutilizados=620 omitidos=0")
    assert snapshot(conn) == antes
