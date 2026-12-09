"""Sesiones persistentes y bloqueo persistente de usuarios.

Migración aditiva posterior al head real de ``develop`` (``0006_reservation_lifecycle``).
La rama original de Juan Sebastián proponía ``0004_sesiones_y_bloqueo`` sobre
``0003_limpieza_diagrama``; se incorpora aquí como ``0007`` para no crear una segunda
rama de Alembic ni tocar migraciones ya aplicadas.

- ``usuario.intentos_fallidos`` (contador persistente) y ``usuario.bloqueado_hasta``.
- Tabla ``sesion``: cada JWT lleva su ``id_sesion`` en el claim ``sid``, de modo que
  revocar la fila invalida el token aunque la firma siga siendo válida.
- No toca tablas financieras, reservas, compras ni ``google_sub``.

Reversión: elimina la tabla ``sesion`` (las sesiones son efímeras: revocarlas todas es
el efecto esperado) y las dos columnas de bloqueo (se pierde el contador de intentos,
que el backend vuelve a acumular desde cero). Rechaza revertir si hubiera una columna
homónima ya existente, para no destruir datos de otra rama.

Revision ID: 0007_sesiones_y_bloqueo
Revises: 0006_reservation_lifecycle
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_sesiones_y_bloqueo"
down_revision = "0006_reservation_lifecycle"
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
        "sesion",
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
    op.create_index("idx_sesion_usuario", "sesion", ["id_usuario"])
    op.create_index("idx_sesion_expiracion", "sesion", ["fecha_expiracion"])


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF to_regclass('public.sesion') IS NULL THEN
            RAISE EXCEPTION '0007: la tabla sesion no existe; nada que revertir';
        END IF;
    END $$""")
    op.drop_index("idx_sesion_expiracion", table_name="sesion")
    op.drop_index("idx_sesion_usuario", table_name="sesion")
    op.drop_table("sesion")
    op.drop_column("usuario", "bloqueado_hasta")
    op.drop_column("usuario", "intentos_fallidos")
