"""Modelos del subsistema de ventas, reservas y tiquetes."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    desc,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from compartido.base import Base
from compartido.enums import (
    EstadoCompra,
    EstadoReserva,
    EstadoTiquete,
    enum_values,
)


class Compra(Base):
    __tablename__ = "compra"
    __table_args__ = (
        CheckConstraint("total > 0", name="chk_compra_total_positivo"),
        Index("idx_compra_usuario", "id_usuario", desc("fecha_hora")),
    )

    id_compra: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_usuario: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("usuario.id_usuario"), nullable=False
    )
    fecha_hora: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    estado: Mapped[EstadoCompra] = mapped_column(
        Enum(EstadoCompra, name="estado_compra", values_callable=enum_values),
        nullable=False,
        server_default=text("'PENDIENTE_PAGO'"),
    )
    # Instante del abandono del comprador; NULL mientras la compra siga viva.
    fecha_hora_abandono: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    pasajeros: Mapped[list["Pasajero"]] = relationship(
        back_populates="compra", cascade="all, delete-orphan"
    )
    reservas: Mapped[list["ReservaSilla"]] = relationship(
        back_populates="compra", cascade="all, delete-orphan"
    )


class Pasajero(Base):
    __tablename__ = "pasajero"

    id_pasajero: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_compra: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("compra.id_compra", ondelete="CASCADE"),
        nullable=False,
    )
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    documento: Mapped[str] = mapped_column(String(30), nullable=False)

    compra: Mapped[Compra] = relationship(back_populates="pasajeros")


class ReservaSilla(Base):
    __tablename__ = "reserva_silla"
    __table_args__ = (
        CheckConstraint(
            "fecha_hora_expiracion > fecha_hora_reserva",
            name="chk_reserva_expiracion",
        ),
        Index(
            "uq_reserva_silla_activa_confirmada",
            "id_viaje",
            "id_silla",
            unique=True,
            postgresql_where=text("estado IN ('ACTIVA', 'CONFIRMADA')"),
        ),
        Index(
            "idx_reserva_expiracion",
            "estado",
            "fecha_hora_expiracion",
            postgresql_where=text("estado = 'ACTIVA'"),
        ),
    )

    id_reserva: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_compra: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("compra.id_compra", ondelete="CASCADE"),
        nullable=False,
    )
    id_viaje: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("viaje.id_viaje"), nullable=False
    )
    id_silla: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("silla_bus.id_silla"), nullable=False
    )
    fecha_hora_reserva: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    fecha_hora_expiracion: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    estado: Mapped[EstadoReserva] = mapped_column(
        Enum(EstadoReserva, name="estado_reserva", values_callable=enum_values),
        nullable=False,
        server_default=text("'ACTIVA'"),
    )

    compra: Mapped[Compra] = relationship(back_populates="reservas")


class Tiquete(Base):
    __tablename__ = "tiquete"
    __table_args__ = (
        CheckConstraint("precio > 0", name="chk_tiquete_precio_positivo"),
        Index(
            "uq_tiquete_vendido_viaje_silla",
            "id_viaje",
            "id_silla",
            unique=True,
            postgresql_where=text("estado = 'VENDIDO'"),
        ),
    )

    id_tiquete: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    codigo_tiquete: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    id_compra: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("compra.id_compra"), nullable=False
    )
    id_viaje: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("viaje.id_viaje"), nullable=False
    )
    id_pasajero: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pasajero.id_pasajero"), nullable=False
    )
    id_silla: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("silla_bus.id_silla"), nullable=False
    )
    precio: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    estado: Mapped[EstadoTiquete] = mapped_column(
        Enum(EstadoTiquete, name="estado_tiquete", values_callable=enum_values),
        nullable=False,
        server_default=text("'VENDIDO'"),
    )
    emitido_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
