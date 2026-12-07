"""Sesiones persistentes y bloqueo persistente de usuarios.

Agrega las columnas intentos_fallidos y bloqueado_hasta a usuario y crea la
tabla sesiones. No modifica 0001-0003.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_sesiones_y_bloqueo"
down_revision = "0003_limpieza_diagrama"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "usuario",
        sa.Column(
            "intentos_fallidos", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
    )
    op.add_column(
        "usuario",
        sa.Column("bloqueado_hasta", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "sesiones",
        sa.Column("id_sesion", sa.String(length=36), primary_key=True),
        sa.Column(
            "id_usuario",
            sa.BigInteger(),
            sa.ForeignKey("usuario.id_usuario", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("fecha_expiracion", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "activa", sa.Boolean(), nullable=False, server_default=sa.text("TRUE")
        ),
        sa.Column(
            "creada_en",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("idx_sesiones_usuario", "sesiones", ["id_usuario"])
    op.create_index("idx_sesiones_expiracion", "sesiones", ["fecha_expiracion"])


def downgrade() -> None:
    op.drop_index("idx_sesiones_expiracion", table_name="sesiones")
    op.drop_index("idx_sesiones_usuario", table_name="sesiones")
    op.drop_table("sesiones")
    op.drop_column("usuario", "bloqueado_hasta")
    op.drop_column("usuario", "intentos_fallidos")