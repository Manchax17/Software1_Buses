"""Modelos del subsistema de cancelaciones y reembolsos."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Numeric,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from compartido.base import Base
from compartido.enums import EstadoCancelacion, enum_values


class Cancelacion(Base):
    __tablename__ = "cancelacion"
    __table_args__ = (
        CheckConstraint(
            "anticipacion_horas >= 0", name="chk_cancelacion_anticipacion"
        ),
        CheckConstraint(
            "porcentaje_reembolso IN (90.00, 50.00, 0.00)",
            name="chk_cancelacion_porcentaje",
        ),
        CheckConstraint("monto_reembolso >= 0", name="chk_cancelacion_monto"),
        UniqueConstraint("id_tiquete", name="uq_cancelacion_tiquete"),
    )

    id_cancelacion: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_tiquete: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tiquete.id_tiquete"), nullable=False
    )
    fecha_hora: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    anticipacion_horas: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    porcentaje_reembolso: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False
    )
    monto_reembolso: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    estado: Mapped[EstadoCancelacion] = mapped_column(
        Enum(
            EstadoCancelacion,
            name="estado_cancelacion",
            values_callable=enum_values,
        ),
        nullable=False,
        server_default=text("'PROCESADA'"),
    )
