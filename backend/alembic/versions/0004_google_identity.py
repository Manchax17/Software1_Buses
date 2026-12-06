"""Agrega identidad de Google inmutable para cuentas sin contraseña local.

Revision ID: 0004_google_identity
Revises: 0003_limpieza_diagrama
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_google_identity"
down_revision = "0003_limpieza_diagrama"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuario", sa.Column("google_sub", sa.String(255), nullable=True))
    op.alter_column("usuario", "password_hash", existing_type=sa.String(255), nullable=True)
    op.create_unique_constraint("uq_usuario_google_sub", "usuario", ["google_sub"])
    op.create_check_constraint(
        "ck_usuario_metodo_autenticacion", "usuario",
        "(google_sub IS NULL AND password_hash IS NOT NULL) OR "
        "(google_sub IS NOT NULL AND google_sub <> '' AND password_hash IS NULL)",
    )
    op.execute("""CREATE FUNCTION usuario_proteger_google_sub() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE check_violation USING MESSAGE = 'La identidad de Google es inmutable.';
    END;
    $$""")
    op.execute("""CREATE TRIGGER trg_usuario_google_sub_inmutable
        BEFORE UPDATE OF google_sub ON usuario FOR EACH ROW
        WHEN (OLD.google_sub IS DISTINCT FROM NEW.google_sub)
        EXECUTE FUNCTION usuario_proteger_google_sub()""")


def downgrade() -> None:
    # El guard se evalúa después del bloqueo, con un snapshot actualizado.
    op.execute("""DO $$ BEGIN
        IF current_setting('transaction_isolation') <> 'read committed' THEN
            RAISE EXCEPTION '0004: downgrade requiere READ COMMITTED';
        END IF;
    END; $$""")
    op.execute("LOCK TABLE usuario IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM usuario WHERE google_sub IS NOT NULL) THEN
            RAISE EXCEPTION '0004: downgrade descartaría identidades de Google';
        END IF;
    END; $$""")
    op.execute("DROP TRIGGER trg_usuario_google_sub_inmutable ON usuario")
    op.execute("DROP FUNCTION usuario_proteger_google_sub()")
    op.drop_constraint("ck_usuario_metodo_autenticacion", "usuario", type_="check")
    op.drop_constraint("uq_usuario_google_sub", "usuario", type_="unique")
    op.alter_column("usuario", "password_hash", existing_type=sa.String(255), nullable=False)
    op.drop_column("usuario", "google_sub")
