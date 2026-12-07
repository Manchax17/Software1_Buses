"""Regresión de interoperabilidad: migraciones → calendario T2 → escenarios T3."""

import json
from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from helpers import BACKEND_DIR
from test_seed_escenarios import BASE, BOGOTA, arguments, isolated, scratch, snapshot  # noqa: F401
from test_seed_guard_postgres import run_child


@pytest.mark.integration
def test_escenarios_con_calendario_academico_real_sin_tocar_el_bootstrap(isolated, scratch):
    db, env = isolated
    assert not any(snapshot(db).values())
    anchor = datetime.now(BOGOTA).replace(tzinfo=None, second=0, microsecond=0)
    start = anchor.date() + timedelta(days=1)
    scripts = BACKEND_DIR / "scripts"
    bootstrap = run_child(
        scratch, env, scripts / "seed_prod.py", "--modo", "academico", "--confirmar-base", BASE,
        "--fecha-inicio", start, "--dias", 2, "--nombre-admin", "Administrador DEMO T2",
        "--correo-admin", "admin-t2@example.com", "--password-stdin", stdin=f"synthetic-t2-{uuid4().hex}\n",
    )
    assert (bootstrap.returncode, bootstrap.stderr) == (0, "")
    assert {
        f"Ventana académica: {start} a {start + timedelta(days=1)} (America/Bogota).",
        "administradores: creados=1 reutilizados=0 omitidos=0",
        "viajes: creados=40 reutilizados=0 omitidos=0",
        "Errores: 0",
    } <= set(bootstrap.stdout.splitlines())
    before = snapshot(db)
    assert len(before["viaje"]) == 40
    assert len(before["usuario"]) == 1 and before["usuario"][0]["rol"] == "ADMINISTRADOR"
    route = db.execute("""
        SELECT r.id_ruta, r.tarifa_base FROM ruta r
        JOIN ciudad o ON o.id_ciudad = r.id_origen JOIN ciudad d ON d.id_ciudad = r.id_destino
        WHERE o.nombre = 'Pamplona' AND d.nombre = 'Cúcuta'
    """).fetchone()
    assert route is not None

    scenarios = run_child(
        scratch, env, scripts / "seed_escenarios.py", *arguments(anchor, "integracion-t2"),
        "--password-stdin", stdin=f"synthetic-t3-{uuid4().hex}\n",
    )
    assert (scenarios.returncode, scenarios.stderr) == (0, "")
    manifest = json.loads(scenarios.stdout)
    assert (manifest["modo"], manifest["lote"], manifest["ruta"]["id_ruta"]) == ("creado", "integracion-t2", route["id_ruta"])
    assert manifest["escenarios"]["A"]["tarifa"] == str(route["tarifa_base"])

    after = snapshot(db)
    for table, rows in before.items():
        if not all(row in after[table] for row in rows):
            pytest.fail(f"El seed de escenarios cambió filas previas de {table}.", pytrace=False)
    assert after["ciudad"] == before["ciudad"] and after["ruta"] == before["ruta"]
    assert len(after["usuario"]) == len(before["usuario"]) + len(manifest["cuentas"])
    old_trips = {row["id_viaje"] for row in before["viaje"]}
    added = [row for row in after["viaje"] if row["id_viaje"] not in old_trips]
    assert added and {row["id_viaje"] for row in added} == {
        case["id_viaje"] for case in manifest["escenarios"].values() if case.get("id_viaje") is not None
    }
    for table in ("bus", "conductor"):
        key = f"id_{table}"
        assert {row[key] for row in before[table]}.isdisjoint(row[key] for row in added)
    assert {row["id_ruta"] for row in added} == {route["id_ruta"]}
