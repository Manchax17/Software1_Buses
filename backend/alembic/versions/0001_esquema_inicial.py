"""Esquema inicial del sistema de transporte intermunicipal.

Revision ID: 0001
Revises:
Create Date: 2026-11-27

Implementa las 16 entidades de negocio más ``token_recuperacion``.
Las restricciones críticas (índice único parcial y EXCLUDE USING gist) se
escriben como SQL directo porque expresan reglas que SQLAlchemy no modela de
forma portable.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_esquema_inicial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS: dict[str, tuple[str, ...]] = {
    "rol_usuario": ("CLIENTE", "ADMINISTRADOR"),
    "estado_general": ("ACTIVO", "INACTIVO"),
    "estado_bus": ("ACTIVO", "EN_MANTENIMIENTO", "INACTIVO"),
    "estado_silla": ("HABILITADA", "INHABILITADA"),
    "estado_viaje": ("PROGRAMADO", "EN_CURSO", "FINALIZADO", "CANCELADO"),
    "estado_compra": ("PENDIENTE_PAGO", "PAGADA", "RECHAZADA", "EXPIRADA"),
    "estado_reserva": ("ACTIVA", "CONFIRMADA", "LIBERADA", "EXPIRADA"),
    "estado_tiquete": ("VENDIDO", "CANCELADO"),
    "metodo_pago": ("TARJETA", "PSE"),
    "estado_pago": ("PENDIENTE", "APROBADO", "RECHAZADO"),
    "tipo_transaccion": ("PAGO", "REEMBOLSO"),
    "estado_transaccion": ("APROBADA", "RECHAZADA", "ERROR"),
    "estado_cancelacion": ("PROCESADA", "RECHAZADA"),
}


def _enum(name: str) -> postgresql.ENUM:
    """Tipo ENUM ya creado explícitamente; no lo vuelve a crear por tabla."""

    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def upgrade() -> None:
    bind = op.get_bind()

    # La extensión es compartida por la base; su creación es idempotente.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    # ------------------------------------------------------------------
    # Usuarios y seguridad
    # ------------------------------------------------------------------
    op.create_table(
        "usuario",
        sa.Column(
            "id_usuario",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("correo", sa.String(length=180), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("telefono", sa.String(length=30), nullable=True),
        sa.Column("rol", _enum("rol_usuario"), server_default=sa.text("'CLIENTE'"), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_general"),
            server_default=sa.text("'ACTIVO'"),
            nullable=False,
        ),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "actualizado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("correo", name="uq_usuario_correo"),
    )

    op.create_table(
        "token_recuperacion",
        sa.Column(
            "id_token",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("id_usuario", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column("fecha_expiracion", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "usado", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_usuario"],
            ["usuario.id_usuario"],
            name="fk_token_recuperacion_id_usuario_usuario",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("token_hash", name="uq_token_recuperacion_token_hash"),
    )
    op.create_index(
        "idx_token_recuperacion_usuario",
        "token_recuperacion",
        ["id_usuario"],
    )

    # ------------------------------------------------------------------
    # Despacho y flota
    # ------------------------------------------------------------------
    op.create_table(
        "ciudad",
        sa.Column(
            "id_ciudad", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("departamento", sa.String(length=100), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_general"),
            server_default=sa.text("'ACTIVO'"),
            nullable=False,
        ),
        sa.UniqueConstraint("nombre", "departamento", name="uq_ciudad_nombre_depto"),
    )

    op.create_table(
        "ruta",
        sa.Column(
            "id_ruta", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("id_origen", sa.BigInteger(), nullable=False),
        sa.Column("id_destino", sa.BigInteger(), nullable=False),
        sa.Column("distancia_km", sa.Numeric(precision=8, scale=2), nullable=False),
        sa.Column("duracion_estimada_min", sa.Integer(), nullable=False),
        sa.Column("tarifa_base", sa.Numeric(precision=12, scale=2), nullable=False),
        # Corrección: el enum estado_general contiene ACTIVO, no ACTIVA.
        sa.Column(
            "estado",
            _enum("estado_general"),
            server_default=sa.text("'ACTIVO'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_origen"],
            ["ciudad.id_ciudad"],
            name="fk_ruta_id_origen_ciudad",
        ),
        sa.ForeignKeyConstraint(
            ["id_destino"],
            ["ciudad.id_ciudad"],
            name="fk_ruta_id_destino_ciudad",
        ),
        sa.CheckConstraint(
            "id_origen <> id_destino", name="chk_ruta_origen_destino_distintos"
        ),
        sa.CheckConstraint("distancia_km > 0", name="chk_ruta_distancia_positiva"),
        sa.CheckConstraint(
            "duracion_estimada_min > 0", name="chk_ruta_duracion_positiva"
        ),
        sa.CheckConstraint("tarifa_base > 0", name="chk_ruta_tarifa_positiva"),
        sa.UniqueConstraint("id_origen", "id_destino", name="uq_ruta_origen_destino"),
    )

    op.create_table(
        "bus",
        sa.Column("id_bus", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("placa", sa.String(length=15), nullable=False),
        sa.Column("modelo", sa.String(length=80), nullable=True),
        sa.Column("capacidad", sa.Integer(), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_bus"),
            server_default=sa.text("'ACTIVO'"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "capacidad > 0 AND capacidad <= 60", name="chk_bus_capacidad_valida"
        ),
        sa.UniqueConstraint("placa", name="uq_bus_placa"),
    )

    op.create_table(
        "silla_bus",
        sa.Column(
            "id_silla", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("id_bus", sa.BigInteger(), nullable=False),
        sa.Column("numero", sa.String(length=10), nullable=False),
        sa.Column("ubicacion", sa.String(length=30), nullable=True),
        sa.Column(
            "estado",
            _enum("estado_silla"),
            server_default=sa.text("'HABILITADA'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_bus"],
            ["bus.id_bus"],
            name="fk_silla_bus_id_bus_bus",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("id_bus", "numero", name="uq_silla_bus_numero"),
    )

    op.create_table(
        "conductor",
        sa.Column(
            "id_conductor",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("documento", sa.String(length=30), nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("licencia", sa.String(length=40), nullable=False),
        sa.Column("telefono", sa.String(length=30), nullable=True),
        sa.Column(
            "estado",
            _enum("estado_general"),
            server_default=sa.text("'ACTIVO'"),
            nullable=False,
        ),
        sa.UniqueConstraint("documento", name="uq_conductor_documento"),
    )

    op.create_table(
        "viaje",
        sa.Column(
            "id_viaje", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("id_ruta", sa.BigInteger(), nullable=False),
        sa.Column("id_bus", sa.BigInteger(), nullable=False),
        sa.Column("id_conductor", sa.BigInteger(), nullable=False),
        sa.Column("fecha_hora_salida", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fecha_hora_llegada", sa.DateTime(timezone=True), nullable=False),
        sa.Column("precio_pasaje", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_viaje"),
            server_default=sa.text("'PROGRAMADO'"),
            nullable=False,
        ),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_ruta"], ["ruta.id_ruta"], name="fk_viaje_id_ruta_ruta"
        ),
        sa.ForeignKeyConstraint(
            ["id_bus"], ["bus.id_bus"], name="fk_viaje_id_bus_bus"
        ),
        sa.ForeignKeyConstraint(
            ["id_conductor"],
            ["conductor.id_conductor"],
            name="fk_viaje_id_conductor_conductor",
        ),
        sa.CheckConstraint(
            "fecha_hora_llegada > fecha_hora_salida", name="chk_viaje_fechas_validas"
        ),
        sa.CheckConstraint("precio_pasaje > 0", name="chk_viaje_precio_positivo"),
    )
    op.create_index(
        "idx_viaje_busqueda", "viaje", ["id_ruta", "fecha_hora_salida", "estado"]
    )

    # Exclusiones: un bus o un conductor no pueden tener viajes activos que se
    # crucen. El rango es semiabierto [salida, llegada): viajes contiguos no
    # chocan. Solo aplica a viajes PROGRAMADO o EN_CURSO.
    op.execute(
        """
        ALTER TABLE viaje
        ADD CONSTRAINT excl_viaje_cruce_bus
        EXCLUDE USING gist (
            id_bus WITH =,
            tstzrange(fecha_hora_salida, fecha_hora_llegada, '[)') WITH &&
        ) WHERE (estado IN ('PROGRAMADO', 'EN_CURSO'))
        """
    )
    op.execute(
        """
        ALTER TABLE viaje
        ADD CONSTRAINT excl_viaje_cruce_conductor
        EXCLUDE USING gist (
            id_conductor WITH =,
            tstzrange(fecha_hora_salida, fecha_hora_llegada, '[)') WITH &&
        ) WHERE (estado IN ('PROGRAMADO', 'EN_CURSO'))
        """
    )

    # ------------------------------------------------------------------
    # Ventas, reservas y tiquetes
    # ------------------------------------------------------------------
    op.create_table(
        "compra",
        sa.Column(
            "id_compra", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("id_usuario", sa.BigInteger(), nullable=False),
        sa.Column(
            "fecha_hora",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_compra"),
            server_default=sa.text("'PENDIENTE_PAGO'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_usuario"],
            ["usuario.id_usuario"],
            name="fk_compra_id_usuario_usuario",
        ),
        sa.CheckConstraint("total > 0", name="chk_compra_total_positivo"),
    )
    op.execute(
        "CREATE INDEX idx_compra_usuario ON compra (id_usuario, fecha_hora DESC)"
    )

    op.create_table(
        "pasajero",
        sa.Column(
            "id_pasajero", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("id_compra", sa.BigInteger(), nullable=False),
        sa.Column("nombre", sa.String(length=120), nullable=False),
        sa.Column("documento", sa.String(length=30), nullable=False),
        sa.ForeignKeyConstraint(
            ["id_compra"],
            ["compra.id_compra"],
            name="fk_pasajero_id_compra_compra",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "reserva_silla",
        sa.Column(
            "id_reserva", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("id_compra", sa.BigInteger(), nullable=False),
        sa.Column("id_viaje", sa.BigInteger(), nullable=False),
        sa.Column("id_silla", sa.BigInteger(), nullable=False),
        sa.Column(
            "fecha_hora_reserva",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("fecha_hora_expiracion", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_reserva"),
            server_default=sa.text("'ACTIVA'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_compra"],
            ["compra.id_compra"],
            name="fk_reserva_silla_id_compra_compra",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["id_viaje"],
            ["viaje.id_viaje"],
            name="fk_reserva_silla_id_viaje_viaje",
        ),
        sa.ForeignKeyConstraint(
            ["id_silla"],
            ["silla_bus.id_silla"],
            name="fk_reserva_silla_id_silla_silla_bus",
        ),
        sa.CheckConstraint(
            "fecha_hora_expiracion > fecha_hora_reserva",
            name="chk_reserva_expiracion",
        ),
    )

    # Garantía definitiva de concurrencia a nivel de base de datos.
    op.execute(
        """
        CREATE UNIQUE INDEX uq_reserva_silla_activa_confirmada
        ON reserva_silla (id_viaje, id_silla)
        WHERE estado IN ('ACTIVA', 'CONFIRMADA')
        """
    )
    op.execute(
        """
        CREATE INDEX idx_reserva_expiracion
        ON reserva_silla (estado, fecha_hora_expiracion)
        WHERE estado = 'ACTIVA'
        """
    )

    op.create_table(
        "tiquete",
        sa.Column(
            "id_tiquete", sa.BigInteger(), sa.Identity(always=True), primary_key=True
        ),
        sa.Column("codigo_tiquete", sa.String(length=36), nullable=False),
        sa.Column("id_compra", sa.BigInteger(), nullable=False),
        sa.Column("id_viaje", sa.BigInteger(), nullable=False),
        sa.Column("id_pasajero", sa.BigInteger(), nullable=False),
        sa.Column("id_silla", sa.BigInteger(), nullable=False),
        sa.Column("precio", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_tiquete"),
            server_default=sa.text("'VENDIDO'"),
            nullable=False,
        ),
        sa.Column(
            "emitido_en",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_compra"],
            ["compra.id_compra"],
            name="fk_tiquete_id_compra_compra",
        ),
        sa.ForeignKeyConstraint(
            ["id_viaje"],
            ["viaje.id_viaje"],
            name="fk_tiquete_id_viaje_viaje",
        ),
        sa.ForeignKeyConstraint(
            ["id_pasajero"],
            ["pasajero.id_pasajero"],
            name="fk_tiquete_id_pasajero_pasajero",
        ),
        sa.ForeignKeyConstraint(
            ["id_silla"],
            ["silla_bus.id_silla"],
            name="fk_tiquete_id_silla_silla_bus",
        ),
        sa.CheckConstraint("precio > 0", name="chk_tiquete_precio_positivo"),
        sa.UniqueConstraint("codigo_tiquete", name="uq_tiquete_codigo_tiquete"),
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_tiquete_vendido_viaje_silla
        ON tiquete (id_viaje, id_silla)
        WHERE estado = 'VENDIDO'
        """
    )

    # ------------------------------------------------------------------
    # Pagos y pasarela simulada
    # ------------------------------------------------------------------
    op.create_table(
        "pago",
        sa.Column("id_pago", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("id_compra", sa.BigInteger(), nullable=False),
        sa.Column("monto", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("metodo", _enum("metodo_pago"), nullable=False),
        sa.Column(
            "estado",
            _enum("estado_pago"),
            server_default=sa.text("'PENDIENTE'"),
            nullable=False,
        ),
        sa.Column(
            "fecha_hora",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_compra"],
            ["compra.id_compra"],
            name="fk_pago_id_compra_compra",
        ),
        sa.CheckConstraint("monto > 0", name="chk_pago_monto_positivo"),
        sa.UniqueConstraint("id_compra", name="uq_pago_compra"),
    )

    op.create_table(
        "datos_tarjeta",
        sa.Column(
            "id_datos_tarjeta",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("id_pago", sa.BigInteger(), nullable=False),
        sa.Column("token_tarjeta", sa.String(length=120), nullable=False),
        sa.Column("ultimos4", sa.CHAR(length=4), nullable=False),
        sa.Column("franquicia", sa.String(length=30), nullable=False),
        sa.ForeignKeyConstraint(
            ["id_pago"],
            ["pago.id_pago"],
            name="fk_datos_tarjeta_id_pago_pago",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("id_pago", name="uq_datos_tarjeta_pago"),
    )

    op.create_table(
        "datos_pse",
        sa.Column(
            "id_datos_pse",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("id_pago", sa.BigInteger(), nullable=False),
        sa.Column("banco", sa.String(length=80), nullable=False),
        sa.Column("referencia_pse", sa.String(length=80), nullable=False),
        sa.ForeignKeyConstraint(
            ["id_pago"],
            ["pago.id_pago"],
            name="fk_datos_pse_id_pago_pago",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("id_pago", name="uq_datos_pse_pago"),
    )

    op.create_table(
        "transaccion_pago",
        sa.Column(
            "id_transaccion",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("id_pago", sa.BigInteger(), nullable=False),
        sa.Column("tipo", _enum("tipo_transaccion"), nullable=False),
        sa.Column("referencia_pasarela", sa.String(length=100), nullable=False),
        sa.Column("monto", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("estado", _enum("estado_transaccion"), nullable=False),
        sa.Column("mensaje_respuesta", sa.String(length=255), nullable=True),
        sa.Column(
            "fecha_hora",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_pago"],
            ["pago.id_pago"],
            name="fk_transaccion_pago_id_pago_pago",
        ),
        sa.CheckConstraint("monto > 0", name="chk_transaccion_monto_positivo"),
    )
    op.create_index(
        "idx_transaccion_pago_id_pago", "transaccion_pago", ["id_pago"]
    )

    # ------------------------------------------------------------------
    # Cancelaciones y reembolsos
    # ------------------------------------------------------------------
    op.create_table(
        "cancelacion",
        sa.Column(
            "id_cancelacion",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
        ),
        sa.Column("id_tiquete", sa.BigInteger(), nullable=False),
        sa.Column(
            "fecha_hora",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "anticipacion_horas", sa.Numeric(precision=8, scale=2), nullable=False
        ),
        sa.Column(
            "porcentaje_reembolso", sa.Numeric(precision=5, scale=2), nullable=False
        ),
        sa.Column(
            "monto_reembolso", sa.Numeric(precision=12, scale=2), nullable=False
        ),
        sa.Column(
            "estado",
            _enum("estado_cancelacion"),
            server_default=sa.text("'PROCESADA'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["id_tiquete"],
            ["tiquete.id_tiquete"],
            name="fk_cancelacion_id_tiquete_tiquete",
        ),
        sa.CheckConstraint(
            "anticipacion_horas >= 0", name="chk_cancelacion_anticipacion"
        ),
        sa.CheckConstraint(
            "porcentaje_reembolso IN (90.00, 50.00, 0.00)",
            name="chk_cancelacion_porcentaje",
        ),
        sa.CheckConstraint(
            "monto_reembolso >= 0", name="chk_cancelacion_monto"
        ),
        sa.UniqueConstraint("id_tiquete", name="uq_cancelacion_tiquete"),
    )


def downgrade() -> None:
    op.drop_table("cancelacion")
    op.drop_table("transaccion_pago")
    op.drop_table("datos_pse")
    op.drop_table("datos_tarjeta")
    op.drop_table("pago")
    op.drop_table("tiquete")
    op.drop_table("reserva_silla")
    op.drop_table("pasajero")
    op.drop_table("compra")
    op.drop_table("viaje")
    op.drop_table("conductor")
    op.drop_table("silla_bus")
    op.drop_table("bus")
    op.drop_table("ruta")
    op.drop_table("ciudad")
    op.drop_table("token_recuperacion")
    op.drop_table("usuario")

    for name in reversed(ENUMS):
        op.execute(sa.text(f"DROP TYPE IF EXISTS {name}"))

    # No se elimina btree_gist: es una extensión compartida de la base y
    # podría estar en uso por otros esquemas. La reversión deja constancia y
    # no asume su propiedad.
