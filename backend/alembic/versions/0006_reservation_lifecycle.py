"""Ciclo de vida de reservas: estado ABANDONADA y fecha de abandono.

Migración aditiva sobre ``0005_wompi`` (nunca se editan migraciones históricas).

Precondición del ``downgrade``: ninguna fila de ``compra`` puede estar en
``ABANDONADA``, porque el tipo ``estado_compra`` reconstruido ya no admite ese
valor y perdería trazabilidad. Requiere READ COMMITTED y bloquea ``compra``
para que no aparezca una compra abandonada entre la comprobación y la
reconstrucción del tipo (idioma defensivo de 0002/0003).

Revision ID: 0006_reservation_lifecycle
Revises: 0005_wompi
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_reservation_lifecycle"
down_revision = "0005_wompi"
branch_labels = None
depends_on = None

_ESTADOS_SIN_ABANDONADA = (
    "PENDIENTE_PAGO",
    "PAGADA",
    "RECHAZADA",
    "EXPIRADA",
)


def upgrade() -> None:
    # PostgreSQL 12+ admite ADD VALUE dentro de la transacción de Alembic; el
    # valor no se usa en esta misma transacción.
    op.execute("ALTER TYPE estado_compra ADD VALUE IF NOT EXISTS 'ABANDONADA'")
    op.add_column("compra", sa.Column("fecha_hora_abandono", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF current_setting('transaction_isolation') <> 'read committed' THEN
            RAISE EXCEPTION '0006: downgrade requiere READ COMMITTED';
        END IF;
    END $$""")
    # Impedir escrituras entre la comprobación y la reconstrucción del tipo.
    op.execute("LOCK TABLE compra IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM compra WHERE estado = 'ABANDONADA') THEN
            RAISE EXCEPTION '0006: existen compras ABANDONADA';
        END IF;
    END $$""")
    op.drop_column("compra", "fecha_hora_abandono")

    estados = ", ".join(f"'{estado}'" for estado in _ESTADOS_SIN_ABANDONADA)
    # El default depende del tipo: se retira antes de cambiarlo y se restaura después.
    op.execute("ALTER TABLE compra ALTER COLUMN estado DROP DEFAULT")
    op.execute("ALTER TYPE estado_compra RENAME TO estado_compra_anterior")
    op.execute(f"CREATE TYPE estado_compra AS ENUM ({estados})")
    op.execute(
        "ALTER TABLE compra ALTER COLUMN estado TYPE estado_compra "
        "USING estado::text::estado_compra"
    )
    op.execute("ALTER TABLE compra ALTER COLUMN estado SET DEFAULT 'PENDIENTE_PAGO'")
    op.execute("DROP TYPE estado_compra_anterior")
