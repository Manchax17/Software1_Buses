"""Retira los campos fuera del diagrama sin perder datos.

Revision ID: 0003_limpieza_diagrama
Revises: 0002_contratos_equipo
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_limpieza_diagrama"
down_revision = "0002_contratos_equipo"
branch_labels = None
depends_on = None

_REMOVED_COLUMNS = {
    "usuario": ("documento_hash", "telefono_cifrado", "documento_cifrado", "google_sub",
                "proveedor_auth", "telefono", "creado_en", "actualizado_en"),
    "ciudad": ("longitud", "latitud", "codigo_dane", "departamento", "estado"),
    "bus": ("modelo",),
    "conductor": ("telefono",),
    "silla_bus": ("ubicacion",),
    "viaje": ("precio_pasaje", "creado_en"),
}


def _lock_tables(direction: str) -> None:
    # Primera operación: READ COMMITTED renueva el snapshot después del bloqueo.
    op.execute(f"""DO $$ BEGIN
        IF current_setting('transaction_isolation') <> 'read committed' THEN
            RAISE EXCEPTION '0003: {direction} requiere READ COMMITTED';
        END IF;
    END $$""")
    tables = ", ".join(sorted(_REMOVED_COLUMNS))
    op.execute(f"LOCK TABLE {tables} IN ACCESS EXCLUSIVE MODE")


def upgrade() -> None:
    _lock_tables("upgrade")
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM usuario WHERE password_hash IS NULL) THEN
            RAISE EXCEPTION '0003: existen usuarios sin hash de contraseña';
        END IF;
        IF EXISTS (SELECT 1 FROM usuario WHERE proveedor_auth IS DISTINCT FROM 'local'
                   OR google_sub IS NOT NULL OR documento_cifrado IS NOT NULL
                   OR telefono_cifrado IS NOT NULL OR documento_hash IS NOT NULL) THEN
            RAISE EXCEPTION '0003: existen valores de autenticación externa o seguridad de cuenta';
        END IF;
        IF EXISTS (SELECT 1 FROM ciudad WHERE codigo_dane IS NOT NULL
                   OR latitud IS NOT NULL OR longitud IS NOT NULL) THEN
            RAISE EXCEPTION '0003: existen códigos DANE o coordenadas';
        END IF;
        IF EXISTS (SELECT 1 FROM usuario WHERE telefono IS NOT NULL OR creado_en IS NOT NULL
                   OR actualizado_en IS NOT NULL) THEN
            RAISE EXCEPTION '0003: usuario contiene datos fuera del diagrama';
        END IF;
        IF EXISTS (SELECT 1 FROM ciudad WHERE departamento IS NOT NULL OR estado IS NOT NULL) THEN
            RAISE EXCEPTION '0003: ciudad contiene datos fuera del diagrama';
        END IF;
        IF EXISTS (SELECT 1 FROM bus WHERE modelo IS NOT NULL) THEN
            RAISE EXCEPTION '0003: bus contiene datos fuera del diagrama';
        END IF;
        IF EXISTS (SELECT 1 FROM conductor WHERE telefono IS NOT NULL) THEN
            RAISE EXCEPTION '0003: conductor contiene datos fuera del diagrama';
        END IF;
        IF EXISTS (SELECT 1 FROM silla_bus WHERE ubicacion IS NOT NULL) THEN
            RAISE EXCEPTION '0003: silla_bus contiene datos fuera del diagrama';
        END IF;
        IF EXISTS (SELECT 1 FROM viaje WHERE precio_pasaje IS NOT NULL OR creado_en IS NOT NULL) THEN
            RAISE EXCEPTION '0003: viaje contiene datos fuera del diagrama';
        END IF;
    END $$""")

    op.alter_column("usuario", "password_hash", existing_type=sa.String(255), nullable=False)
    # Se eliminan las restricciones propias de las columnas, sin CASCADE.
    for table, columns in _REMOVED_COLUMNS.items():
        for column in columns:
            op.drop_column(table, column)
    op.create_unique_constraint("uq_ciudad_nombre", "ciudad", ["nombre"])


def downgrade() -> None:
    _lock_tables("downgrade")
    # El esquema antiguo exige valores que no existen en el nuevo. No inventarlos.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM usuario) OR EXISTS (SELECT 1 FROM ciudad)
           OR EXISTS (SELECT 1 FROM viaje) THEN
            RAISE EXCEPTION '0003: downgrade requiere usuario, ciudad y viaje sin filas';
        END IF;
    END $$""")

    op.drop_constraint("uq_ciudad_nombre", "ciudad", type_="unique")
    op.add_column("ciudad", sa.Column("departamento", sa.String(100), nullable=False))
    op.add_column("ciudad", sa.Column(
        "estado", postgresql.ENUM(name="estado_general", create_type=False),
        nullable=False, server_default=sa.text("'ACTIVO'"),
    ))
    op.create_unique_constraint("uq_ciudad_nombre_depto", "ciudad", ["nombre", "departamento"])

    op.add_column("usuario", sa.Column("telefono", sa.String(30)))
    op.add_column("bus", sa.Column("modelo", sa.String(80)))
    op.add_column("conductor", sa.Column("telefono", sa.String(30)))
    op.add_column("silla_bus", sa.Column("ubicacion", sa.String(30)))
    for table, column in (("usuario", "creado_en"), ("usuario", "actualizado_en"), ("viaje", "creado_en")):
        op.add_column(table, sa.Column(column, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")))
    op.add_column("viaje", sa.Column("precio_pasaje", sa.Numeric(12, 2), nullable=False))
    op.create_check_constraint("chk_viaje_precio_positivo", "viaje", "precio_pasaje > 0")

    # Reutilizar la revisión histórica para sus columnas, restricciones y defaults.
    op.get_context().script.get_revision(down_revision).module.upgrade()
