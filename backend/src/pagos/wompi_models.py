"""Persistencia aislada de intentos y resultados de Wompi Sandbox.

Una referencia puede tener varias transacciones del proveedor. El cierre de un
intento requiere conciliación; un rechazo individual nunca libera la compra.
"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Identity, Index, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from compartido.base import Base


class WompiIntento(Base):
    __tablename__ = "wompi_intento"
    __table_args__ = (
        UniqueConstraint("referencia", name="uq_wompi_intento_referencia"),
        CheckConstraint("monto_centavos > 0", name="monto_positivo"),
        CheckConstraint("moneda = 'COP'", name="moneda_cop"),
        CheckConstraint("estado_financiero IN ('PENDIENTE', 'APROBADO', 'CONCILIACION_MANUAL')", name="estado_financiero"),
        CheckConstraint("estado_operativo IN ('PENDIENTE', 'EMITIDO', 'REVISION_MANUAL')", name="estado_operativo"),
        Index("uq_wompi_intento_compra_abierto", "id_compra", unique=True,
              postgresql_where=text("abierto OR estado_financiero IN ('PENDIENTE', 'APROBADO', 'CONCILIACION_MANUAL')")),
    )
    id_intento: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    id_compra: Mapped[int] = mapped_column(BigInteger, ForeignKey("compra.id_compra"), nullable=False)
    referencia: Mapped[str] = mapped_column(String(100), nullable=False)
    monto_centavos: Mapped[int] = mapped_column(BigInteger, nullable=False)
    moneda: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'COP'"))
    estado_financiero: Mapped[str] = mapped_column(String(24), nullable=False, server_default=text("'PENDIENTE'"))
    estado_operativo: Mapped[str] = mapped_column(String(24), nullable=False, server_default=text("'PENDIENTE'"))
    abierto: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class WompiTransaccion(Base):
    __tablename__ = "wompi_transaccion"
    __table_args__ = (
        UniqueConstraint("id_externo", name="uq_wompi_transaccion_id_externo"),
        UniqueConstraint("id_intento", "id_transaccion", name="uq_wompi_transaccion_intento_id"),
        CheckConstraint("length(id_externo) > 0", name="id_externo_no_vacio"),
        CheckConstraint("(monto_centavos IS NULL AND moneda IS NULL) OR "
                        "(monto_centavos IS NOT NULL AND monto_centavos > 0 AND moneda IS NOT NULL AND moneda ~ '^[A-Z]{3}$')",
                        name="importe_observado"),
        CheckConstraint("estado IN ('PENDIENTE', 'APROBADO', 'RECHAZADO', 'ERROR', 'ANULADO')", name="estado"),
    )
    id_transaccion: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    id_intento: Mapped[int] = mapped_column(BigInteger, ForeignKey("wompi_intento.id_intento"), nullable=False)
    id_externo: Mapped[str] = mapped_column(String(128), nullable=False)
    # Ambos nulos hasta consultar información autenticada del proveedor.
    monto_centavos: Mapped[int | None] = mapped_column(BigInteger)
    moneda: Mapped[str | None] = mapped_column(String(3))
    estado: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDIENTE'"))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class WompiIncidencia(Base):
    __tablename__ = "wompi_incidencia"
    __table_args__ = (
        ForeignKeyConstraint(["id_intento", "id_transaccion"], ["wompi_transaccion.id_intento", "wompi_transaccion.id_transaccion"], name="fk_wompi_incidencia_transaccion_intento"),
        CheckConstraint("estado IN ('PENDIENTE', 'RESUELTA')", name="estado"),
    )
    id_incidencia: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    id_intento: Mapped[int] = mapped_column(BigInteger, ForeignKey("wompi_intento.id_intento"), nullable=False)
    # La incidencia pertenece al cobro concreto que la motivó.
    id_transaccion: Mapped[int] = mapped_column(BigInteger, nullable=False)
    motivo: Mapped[str] = mapped_column(String(255), nullable=False)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDIENTE'"))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class WompiConciliacion(Base):
    """Auditoría de conciliaciones manuales solicitadas por un administrador."""

    __tablename__ = "wompi_conciliacion"
    __table_args__ = (
        CheckConstraint("length(id_externo) > 0", name="id_externo_no_vacio"),
        CheckConstraint("resultado IN ('EMITIDO', 'REVISION_MANUAL', 'COBRO_ADICIONAL', 'REPETIDA', "
                        "'PENDIENTE', 'RECHAZADO', 'ERROR', 'ANULADO')", name="resultado"),
    )
    id_conciliacion: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    id_intento: Mapped[int] = mapped_column(BigInteger, ForeignKey("wompi_intento.id_intento"), nullable=False)
    id_externo: Mapped[str] = mapped_column(String(128), nullable=False)
    id_admin: Mapped[int] = mapped_column(BigInteger, ForeignKey("usuario.id_usuario"), nullable=False)
    resultado: Mapped[str] = mapped_column(String(24), nullable=False)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class WompiObligacionReembolso(Base):
    __tablename__ = "wompi_obligacion_reembolso"
    __table_args__ = (
        ForeignKeyConstraint(["id_intento", "id_transaccion"], ["wompi_transaccion.id_intento", "wompi_transaccion.id_transaccion"], name="fk_wompi_reembolso_transaccion_intento"),
        CheckConstraint("monto_centavos > 0", name="monto_positivo"),
        CheckConstraint("estado IN ('PENDIENTE', 'CONCILIACION_MANUAL', 'CONFIRMADO')", name="estado"),
    )
    id_obligacion: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    id_intento: Mapped[int] = mapped_column(BigInteger, ForeignKey("wompi_intento.id_intento"), nullable=False)
    id_transaccion: Mapped[int] = mapped_column(BigInteger, nullable=False)
    monto_centavos: Mapped[int] = mapped_column(BigInteger, nullable=False)
    estado: Mapped[str] = mapped_column(String(24), nullable=False, server_default=text("'PENDIENTE'"))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
