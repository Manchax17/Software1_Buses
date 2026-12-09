"""Utilidades compartidas por las pruebas de integración."""

import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

try:  # testcontainers >= 4.14
    from testcontainers.community.postgres import PostgresContainer
except ImportError:  # pragma: no cover - compatibilidad con 4.9-4.13
    from testcontainers.postgres import PostgresContainer  # type: ignore[no-redef]

from compartido.security import create_access_token
from usuarios.models import Sesion

BACKEND_DIR = Path(__file__).resolve().parents[1]


def sesion_de_prueba(user_id: int | None = None, *, minutos: int = 120) -> Sesion:
    """Sesión activa para una prueba, con el JWT y la fila compartiendo el mismo ``sid``.

    ``user_id`` se completa después del ``flush`` cuando la prueba crea al usuario en
    la misma transacción; en ese caso usa ``abrir_sesion(session, usuario)``.
    """
    return Sesion(
        id_sesion=str(uuid4()),
        id_usuario=user_id,  # type: ignore[arg-type]
        fecha_expiracion=datetime.now(UTC) + timedelta(minutes=minutos),
    )


def token_de_sesion(sesion: Sesion) -> str:
    """Token de prueba ya respaldado por la fila de sesión sembrada junto al usuario."""
    return create_access_token(str(sesion.id_usuario), session_id=sesion.id_sesion)


def cabecera_de_sesion(sesion: Sesion) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_de_sesion(sesion)}"}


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
