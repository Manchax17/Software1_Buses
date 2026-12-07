"""Modelos del subsistema de pagos y pasarela simulada."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CHAR,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from compartido.base import Base
from compartido.enums import (
    EstadoPago,
    EstadoTransaccion,
    MetodoPago,
    TipoTransaccion,
    enum_values,
)


class Pago(Base):
    __tablename__ = "pago"
    __table_args__ = (
        CheckConstraint("monto > 0", name="chk_pago_monto_positivo"),
        UniqueConstraint("id_compra", name="uq_pago_compra"),
    )

    id_pago: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_compra: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("compra.id_compra"), nullable=False
    )
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    metodo: Mapped[MetodoPago] = mapped_column(
        Enum(MetodoPago, name="metodo_pago", values_callable=enum_values),
        nullable=False,
    )
    estado: Mapped[EstadoPago] = mapped_column(
        Enum(EstadoPago, name="estado_pago", values_callable=enum_values),
        nullable=False,
        server_default=text("'PENDIENTE'"),
    )
    fecha_hora: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    datos_tarjeta: Mapped["DatosTarjeta | None"] = relationship(
        back_populates="pago", cascade="all, delete-orphan", uselist=False
    )
    datos_pse: Mapped["DatosPSE | None"] = relationship(
        back_populates="pago", cascade="all, delete-orphan", uselist=False
    )
    transacciones: Mapped[list["TransaccionPago"]] = relationship(back_populates="pago")


class DatosTarjeta(Base):
    __tablename__ = "datos_tarjeta"
    __table_args__ = (UniqueConstraint("id_pago", name="uq_datos_tarjeta_pago"),)

    id_datos_tarjeta: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_pago: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("pago.id_pago", ondelete="CASCADE"),
        nullable=False,
    )
    token_tarjeta: Mapped[str] = mapped_column(String(120), nullable=False)
    ultimos4: Mapped[str] = mapped_column(CHAR(4), nullable=False)
    franquicia: Mapped[str] = mapped_column(String(30), nullable=False)

    pago: Mapped[Pago] = relationship(back_populates="datos_tarjeta")


class DatosPSE(Base):
    __tablename__ = "datos_pse"
    __table_args__ = (UniqueConstraint("id_pago", name="uq_datos_pse_pago"),)

    id_datos_pse: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_pago: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("pago.id_pago", ondelete="CASCADE"),
        nullable=False,
    )
    banco: Mapped[str] = mapped_column(String(80), nullable=False)
    referencia_pse: Mapped[str] = mapped_column(String(80), nullable=False)

    pago: Mapped[Pago] = relationship(back_populates="datos_pse")


class TransaccionPago(Base):
    __tablename__ = "transaccion_pago"
    __table_args__ = (
        CheckConstraint("monto > 0", name="chk_transaccion_monto_positivo"),
        Index("idx_transaccion_pago_id_pago", "id_pago"),
    )

    id_transaccion: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_pago: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pago.id_pago"), nullable=False
    )
    tipo: Mapped[TipoTransaccion] = mapped_column(
        Enum(TipoTransaccion, name="tipo_transaccion", values_callable=enum_values),
        nullable=False,
    )
    referencia_pasarela: Mapped[str] = mapped_column(String(100), nullable=False)
    monto: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    estado: Mapped[EstadoTransaccion] = mapped_column(
        Enum(EstadoTransaccion, name="estado_transaccion", values_callable=enum_values),
        nullable=False,
    )
    mensaje_respuesta: Mapped[str | None] = mapped_column(String(255))
    fecha_hora: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    pago: Mapped[Pago] = relationship(back_populates="transacciones")


# El registro central importa pagos.models para construir la metadata de Alembic.
from pagos import wompi_models as wompi_models  # noqa: E402,F401
