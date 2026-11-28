"""Configuración común de pruebas.

Se desactiva el planificador para que las pruebas unitarias no abran
conexiones en segundo plano. Las pruebas de integración levantan su propio
PostgreSQL con testcontainers.
"""

import os

os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://transporte_user:transporte_pass_dev@localhost:5432/transporte_db",
)
