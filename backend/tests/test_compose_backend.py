"""Comprueba el servicio opcional de backend en Compose sin levantar contenedores."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVICE_KEYS = ("DATABASE_HOST", "SCHEDULER_ENABLED", "ENVIRONMENT")


def compose(*args):
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("El cliente de Docker no está disponible")
    command = [docker, "compose", "--env-file", os.devnull, "--file", str(ROOT / "docker-compose.yml"), *args]
    result = subprocess.run(
        command, cwd=ROOT, env={"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]},
        capture_output=True, text=True, timeout=15, check=False,
    )
    if "unknown command" in result.stderr or "is not a docker command" in result.stderr:
        pytest.skip("Docker Compose no está disponible")
    return result


def backend_service():
    result = compose("--profile", "api", "config", "--format", "json")
    if result.returncode != 0:
        pytest.fail(f"docker compose config falló: {result.stderr.strip()}")
    return json.loads(result.stdout)["services"]


def test_la_base_sigue_siendo_el_unico_servicio_por_defecto():
    result = compose("config", "--services")
    assert (result.returncode, result.stdout, result.stderr) == (0, "postgres\n", "")


def test_el_backend_es_opcional_y_solo_publica_la_api_en_loopback():
    services = backend_service()
    backend = services["backend"]
    assert set(services) == {"postgres", "backend"}
    port, = backend["ports"]
    assert (port["host_ip"], str(port["published"]), port["target"]) == ("127.0.0.1", "8003", 8003)
    assert backend["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert backend["build"]["context"].endswith("backend")
    assert backend.get("command") is None
    assert not backend.get("volumes")


def test_el_backend_apunta_a_postgres_y_no_arranca_el_programador():
    backend = backend_service()["backend"]
    assert {key: backend["environment"][key] for key in SERVICE_KEYS} == {
        "DATABASE_HOST": "postgres",
        "SCHEDULER_ENABLED": "false",
        "ENVIRONMENT": "local",
    }


def test_ningun_servicio_de_base_recibe_la_configuracion_de_google():
    postgres = backend_service()["postgres"]
    assert "GOOGLE_CLIENT_ID" not in postgres.get("environment", {})
