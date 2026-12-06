"""Comprueba el servicio opcional de backend en Compose sin levantar contenedores."""

import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVICE_KEYS = ("DATABASE_HOST", "SCHEDULER_ENABLED", "ENVIRONMENT")
GOOGLE_DE_DESARROLLO = "compose-test.apps.googleusercontent.com"


@pytest.fixture
def proyecto_compose(tmp_path):
    shutil.copyfile(ROOT / "docker-compose.yml", tmp_path / "docker-compose.yml")
    claves_plantilla = {
        linea.split("=", 1)[0].strip()
        for linea in (ROOT / "env.template").read_text(encoding="utf-8").splitlines()
        if "=" in linea and not linea.lstrip().startswith("#")
    }
    # Usar las claves de la plantilla, pero nunca copiar un .env real ni sus valores.
    clave_bd = secrets.token_hex(16)
    valores = {
        "POSTGRES_DB": "compose_test",
        "POSTGRES_USER": "compose_test",
        "POSTGRES_PASSWORD": clave_bd,
        "DATABASE_URL": f"postgresql+asyncpg://compose_test:{clave_bd}@localhost:5432/compose_test",
        "JWT_SECRET": secrets.token_hex(32),
    }
    assert valores.keys() <= claves_plantilla
    valores["GOOGLE_CLIENT_ID"] = GOOGLE_DE_DESARROLLO
    (tmp_path / ".env").write_text(
        "".join(f"{clave}={valor}\n" for clave, valor in valores.items()), encoding="utf-8",
    )
    return tmp_path


def compose(proyecto, *args):
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("El cliente de Docker no está disponible")
    command = [
        docker, "compose", "--env-file", str(proyecto / ".env"),
        "--file", str(proyecto / "docker-compose.yml"), *args,
    ]
    result = subprocess.run(
        command, cwd=proyecto, env={"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]},
        capture_output=True, text=True, timeout=15, check=False,
    )
    if "unknown command" in result.stderr or "is not a docker command" in result.stderr:
        pytest.skip("Docker Compose no está disponible")
    return result


def backend_service(proyecto):
    result = compose(proyecto, "--profile", "api", "config", "--format", "json")
    if result.returncode != 0:
        pytest.fail(f"docker compose config falló: {result.stderr.strip()}")
    return json.loads(result.stdout)["services"]


def test_la_base_sigue_siendo_el_unico_servicio_por_defecto(proyecto_compose):
    result = compose(proyecto_compose, "config", "--services")
    assert (result.returncode, result.stdout, result.stderr) == (0, "postgres\n", "")


def test_el_backend_es_opcional_y_solo_publica_la_api_en_loopback(proyecto_compose):
    services = backend_service(proyecto_compose)
    backend = services["backend"]
    assert set(services) == {"postgres", "backend"}
    port, = backend["ports"]
    assert (port["host_ip"], str(port["published"]), port["target"]) == ("127.0.0.1", "8003", 8003)
    assert backend["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert backend["build"]["context"].endswith("backend")
    assert backend.get("command") is None
    assert not backend.get("volumes")


def test_el_backend_apunta_a_postgres_y_no_arranca_el_programador(proyecto_compose):
    backend = backend_service(proyecto_compose)["backend"]
    assert {key: backend["environment"][key] for key in SERVICE_KEYS} == {
        "DATABASE_HOST": "postgres",
        "SCHEDULER_ENABLED": "false",
        "ENVIRONMENT": "local",
    }


def test_solo_el_backend_recibe_la_configuracion_de_google(proyecto_compose):
    services = backend_service(proyecto_compose)
    assert services["backend"]["environment"]["GOOGLE_CLIENT_ID"] == GOOGLE_DE_DESARROLLO
    assert "GOOGLE_CLIENT_ID" not in services["postgres"].get("environment", {})
