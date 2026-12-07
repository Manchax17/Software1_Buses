"""Persistencia aditiva para intentos Wompi Sandbox.

Revision ID: 0005_wompi
Revises: 0004_google_identity
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_wompi"
down_revision = "0004_google_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wompi_intento",
        sa.Column("id_intento", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("id_compra", sa.BigInteger(), sa.ForeignKey("compra.id_compra"), nullable=False),
        sa.Column("referencia", sa.String(100), nullable=False),
        sa.Column("monto_centavos", sa.BigInteger(), nullable=False),
        sa.Column("moneda", sa.String(3), nullable=False, server_default="COP"),
        sa.Column("estado_financiero", sa.String(24), nullable=False, server_default="PENDIENTE"),
        sa.Column("estado_operativo", sa.String(24), nullable=False, server_default="PENDIENTE"),
        sa.Column("abierto", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("referencia", name="uq_wompi_intento_referencia"),
        sa.CheckConstraint("monto_centavos > 0", name="monto_positivo"),
        sa.CheckConstraint("moneda = 'COP'", name="moneda_cop"),
        sa.CheckConstraint("estado_financiero IN ('PENDIENTE', 'APROBADO', 'CONCILIACION_MANUAL')", name="estado_financiero"),
        sa.CheckConstraint("estado_operativo IN ('PENDIENTE', 'EMITIDO', 'REVISION_MANUAL')", name="estado_operativo"),
    )
    op.create_index("uq_wompi_intento_compra_abierto", "wompi_intento", ["id_compra"], unique=True,
                    postgresql_where=sa.text("abierto OR estado_financiero IN ('PENDIENTE', 'APROBADO', 'CONCILIACION_MANUAL')"))
    op.create_table(
        "wompi_transaccion",
        sa.Column("id_transaccion", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("id_intento", sa.BigInteger(), sa.ForeignKey("wompi_intento.id_intento"), nullable=False),
        sa.Column("id_externo", sa.String(128), nullable=False),
        sa.Column("monto_centavos", sa.BigInteger(), nullable=True),
        sa.Column("moneda", sa.String(3), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="PENDIENTE"),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id_externo", name="uq_wompi_transaccion_id_externo"),
        sa.UniqueConstraint("id_intento", "id_transaccion", name="uq_wompi_transaccion_intento_id"),
        sa.CheckConstraint("length(id_externo) > 0", name="id_externo_no_vacio"),
        sa.CheckConstraint("(monto_centavos IS NULL AND moneda IS NULL) OR "
                           "(monto_centavos IS NOT NULL AND monto_centavos > 0 AND moneda IS NOT NULL AND moneda ~ '^[A-Z]{3}$')",
                           name="importe_observado"),
        sa.CheckConstraint("estado IN ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'ERROR', 'ANULADO')", name="estado"),
    )
    op.create_table(
        "wompi_incidencia",
        sa.Column("id_incidencia", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("id_intento", sa.BigInteger(), sa.ForeignKey("wompi_intento.id_intento"), nullable=False),
        sa.Column("id_transaccion", sa.BigInteger(), nullable=False),
        sa.Column("motivo", sa.String(255), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False, server_default="PENDIENTE"),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["id_intento", "id_transaccion"], ["wompi_transaccion.id_intento", "wompi_transaccion.id_transaccion"], name="fk_wompi_incidencia_transaccion_intento"),
        sa.CheckConstraint("estado IN ('PENDIENTE', 'RESUELTA')", name="estado"),
    )
    op.create_table(
        "wompi_conciliacion",
        sa.Column("id_conciliacion", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("id_intento", sa.BigInteger(), sa.ForeignKey("wompi_intento.id_intento"), nullable=False),
        sa.Column("id_externo", sa.String(128), nullable=False),
        sa.Column("id_admin", sa.BigInteger(), sa.ForeignKey("usuario.id_usuario"), nullable=False),
        sa.Column("resultado", sa.String(24), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("length(id_externo) > 0", name="id_externo_no_vacio"),
        sa.CheckConstraint("resultado IN ('EMITIDO', 'REVISION_MANUAL', 'COBRO_ADICIONAL', 'REPETIDA', 'PENDIENTE', 'RECHAZADO', 'ERROR', 'ANULADO')", name="resultado"),
    )
    op.create_table(
        "wompi_obligacion_reembolso",
        sa.Column("id_obligacion", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("id_intento", sa.BigInteger(), sa.ForeignKey("wompi_intento.id_intento"), nullable=False),
        sa.Column("id_transaccion", sa.BigInteger(), nullable=False),
        sa.Column("monto_centavos", sa.BigInteger(), nullable=False),
        sa.Column("estado", sa.String(24), nullable=False, server_default="PENDIENTE"),
        sa.Column("creado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["id_intento", "id_transaccion"], ["wompi_transaccion.id_intento", "wompi_transaccion.id_transaccion"], name="fk_wompi_reembolso_transaccion_intento"),
        sa.CheckConstraint("monto_centavos > 0", name="monto_positivo"),
        sa.CheckConstraint("estado IN ('PENDIENTE', 'CONCILIACION_MANUAL', 'CONFIRMADO')", name="estado"),
    )


def downgrade():
    bind = op.get_bind()
    tables = ("wompi_conciliacion", "wompi_obligacion_reembolso", "wompi_incidencia", "wompi_transaccion", "wompi_intento")
    # Bloquear primero evita perder escrituras que lleguen después de la guarda.
    for table in reversed(tables):
        bind.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    for table in tables:
        if bind.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")).scalar():
            raise RuntimeError("0005: downgrade descartaría datos financieros Wompi")
    op.drop_table("wompi_conciliacion")
    op.drop_table("wompi_obligacion_reembolso")
    op.drop_table("wompi_incidencia")
    op.drop_table("wompi_transaccion")
    op.drop_index("uq_wompi_intento_compra_abierto", table_name="wompi_intento")
    op.drop_table("wompi_intento")
