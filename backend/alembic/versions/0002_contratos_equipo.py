"""Contratos de municipios y autenticación sin reescribir datos de 0001.

El downgrade requiere READ COMMITTED y se cancela si 0001 no puede
conservar los datos escritos en 0002: códigos DANE, coordenadas,
identidades Google o campos cifrados.

Revision ID: 0002_contratos_equipo
Revises: 0001_esquema_inicial
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_contratos_equipo"
down_revision = "0001_esquema_inicial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ciudad", sa.Column("codigo_dane", sa.String(5)))
    op.add_column("ciudad", sa.Column("latitud", sa.Float()))
    op.add_column("ciudad", sa.Column("longitud", sa.Float()))
    op.create_unique_constraint("uq_ciudad_codigo_dane", "ciudad", ["codigo_dane"])
    op.create_check_constraint(op.f("ck_ciudad_codigo_dane"), "ciudad", "codigo_dane ~ '^[0-9]{5}$'")
    op.create_check_constraint(
        op.f("ck_ciudad_coordenadas"), "ciudad",
        "(latitud IS NULL AND longitud IS NULL) OR "
        "(latitud IS NOT NULL AND longitud IS NOT NULL AND "
        "latitud BETWEEN -90 AND 90 AND longitud BETWEEN -180 AND 180)",
    )

    op.add_column("usuario", sa.Column("proveedor_auth", sa.String(10), nullable=False, server_default="local"))
    op.add_column("usuario", sa.Column("google_sub", sa.String(255)))
    op.add_column("usuario", sa.Column("documento_cifrado", sa.LargeBinary()))
    op.add_column("usuario", sa.Column("telefono_cifrado", sa.LargeBinary()))
    op.add_column("usuario", sa.Column("documento_hash", sa.LargeBinary()))
    op.alter_column("usuario", "password_hash", existing_type=sa.String(255), nullable=True)
    op.create_unique_constraint("uq_usuario_google_sub", "usuario", ["google_sub"])
    op.create_unique_constraint("uq_usuario_documento_hash", "usuario", ["documento_hash"])
    op.create_check_constraint(
        op.f("ck_usuario_proveedor_auth"), "usuario",
        "(proveedor_auth = 'local' AND google_sub IS NULL AND password_hash IS NOT NULL) OR "
        "(proveedor_auth = 'google' AND google_sub IS NOT NULL AND "
        r"google_sub ~ U&'[^[:space:]\0085\00A0\1680\2000-\200A\2028\2029\202F\205F\3000]')",
    )
    op.create_check_constraint(
        op.f("ck_usuario_documento_cifrado"), "usuario",
        "(documento_cifrado IS NULL AND documento_hash IS NULL) OR "
        "(documento_cifrado IS NOT NULL AND octet_length(documento_cifrado) > 0 "
        "AND documento_hash IS NOT NULL AND octet_length(documento_hash) = 32)",
    )
    # El teléfono legado sigue siendo legible, pero nunca se mantiene una segunda copia al cifrarlo.
    op.create_check_constraint(
        op.f("ck_usuario_telefono_no_duplicado"), "usuario", "telefono IS NULL OR telefono_cifrado IS NULL",
    )
    op.create_check_constraint(
        op.f("ck_usuario_telefono_cifrado"), "usuario",
        "telefono_cifrado IS NULL OR octet_length(telefono_cifrado) > 0",
    )


def downgrade() -> None:
    # Alembic puede fijar el snapshot antes de esperar los bloqueos. La
    # comprobación posterior debe ver las escrituras confirmadas durante la espera.
    op.execute("""DO $$ BEGIN
        IF current_setting('transaction_isolation') <> 'read committed' THEN
            RAISE EXCEPTION '0002: downgrade requiere READ COMMITTED';
        END IF;
    END $$""")
    # Impedir escrituras entre la comprobación y la eliminación de columnas.
    op.execute("LOCK TABLE ciudad, usuario IN ACCESS EXCLUSIVE MODE")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM usuario WHERE google_sub IS NOT NULL
                   OR documento_cifrado IS NOT NULL OR telefono_cifrado IS NOT NULL) THEN
            RAISE EXCEPTION '0002: existen identidades Google o datos cifrados';
        END IF;
        IF EXISTS (SELECT 1 FROM ciudad WHERE codigo_dane IS NOT NULL
                   OR latitud IS NOT NULL OR longitud IS NOT NULL) THEN
            RAISE EXCEPTION '0002: existen códigos DANE o coordenadas';
        END IF;
    END $$""")
    for name in (
        "ck_usuario_telefono_cifrado", "ck_usuario_telefono_no_duplicado",
        "ck_usuario_documento_cifrado", "ck_usuario_proveedor_auth",
    ):
        op.drop_constraint(op.f(name), "usuario", type_="check")
    for name in ("uq_usuario_google_sub", "uq_usuario_documento_hash"):
        op.drop_constraint(name, "usuario", type_="unique")
    op.alter_column("usuario", "password_hash", existing_type=sa.String(255), nullable=False)
    for column in ("documento_hash", "telefono_cifrado", "documento_cifrado", "google_sub", "proveedor_auth"):
        op.drop_column("usuario", column)

    op.drop_constraint(op.f("ck_ciudad_coordenadas"), "ciudad", type_="check")
    op.drop_constraint(op.f("ck_ciudad_codigo_dane"), "ciudad", type_="check")
    op.drop_constraint("uq_ciudad_codigo_dane", "ciudad", type_="unique")
    for column in ("longitud", "latitud", "codigo_dane"):
        op.drop_column("ciudad", column)
