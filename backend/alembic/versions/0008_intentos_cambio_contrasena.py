"""Límite de intentos al verificar la contraseña actual desde el perfil.

La verificación de ``password_actual`` en ``POST /usuarios/cambiar-contrasena`` no tenía
límite: quien tuviera una sesión válida podía probar contraseñas sin el bloqueo de cinco
intentos que sí protege ``POST /usuarios/ingresar``.

Se añade un contador **propio**, no compartido con el del inicio de sesión:

- un error de tipeo en el perfil no debe bloquear el ingreso de la cuenta;
- un intento fallido de ingreso no debe consumir intentos del perfil;
- el bloqueo que abre esta migración sólo impide cambiar la contraseña, así que no
  agranda la superficie de bloqueo malicioso más allá de esa operación, que caduca sola
  y que además se resuelve con la recuperación de contraseña.

Reversión: elimina las dos columnas; se pierde el contador (vuelve a cero) y el bloqueo
vigente, que es el efecto esperado de revertir la función.

Revision ID: 0008_intentos_cambio_contrasena
Revises: 0007_sesiones_y_bloqueo
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_intentos_cambio_contrasena"
down_revision = "0007_sesiones_y_bloqueo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "usuario",
        sa.Column(
            "intentos_contrasena_fallidos",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "usuario",
        sa.Column("bloqueado_contrasena_hasta", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'usuario'
            AND column_name = 'bloqueado_contrasena_hasta'
        ) THEN
            RAISE EXCEPTION '0008: las columnas del límite de cambio ya no existen';
        END IF;
    END $$""")
    op.drop_column("usuario", "bloqueado_contrasena_hasta")
    op.drop_column("usuario", "intentos_contrasena_fallidos")
