"""Utilidades compartidas por las pruebas de integración."""

import os
import subprocess
import sys
from pathlib import Path

try:  # testcontainers >= 4.14
    from testcontainers.community.postgres import PostgresContainer
except ImportError:  # pragma: no cover - compatibilidad con 4.9-4.13
    from testcontainers.postgres import PostgresContainer  # type: ignore[no-redef]

BACKEND_DIR = Path(__file__).resolve().parents[1]


def run_alembic(async_url: str, action: str) -> None:
    env = os.environ.copy()
    env["ALEMBIC_DATABASE_URL"] = async_url
    env["DATABASE_URL"] = async_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *action.split()],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"{action} falló:\n{result.stdout}\n{result.stderr}"
