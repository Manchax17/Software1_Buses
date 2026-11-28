"""Modelos del subsistema de despacho y flota."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from compartido.base import Base
from compartido.enums import (
    EstadoBus,
    EstadoGeneral,
    EstadoSilla,
    EstadoViaje,
    enum_values,
)


class Ciudad(Base):
    __tablename__ = "ciudad"
    __table_args__ = (
        UniqueConstraint("nombre", "departamento", name="uq_ciudad_nombre_depto"),
        UniqueConstraint("codigo_dane", name="uq_ciudad_codigo_dane"),
        CheckConstraint("codigo_dane ~ '^[0-9]{5}$'", name="codigo_dane"),
        CheckConstraint(
            "(latitud IS NULL AND longitud IS NULL) OR "
            "(latitud IS NOT NULL AND longitud IS NOT NULL AND "
            "latitud BETWEEN -90 AND 90 AND longitud BETWEEN -180 AND 180)",
            name="coordenadas",
        ),
    )

    id_ciudad: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    departamento: Mapped[str] = mapped_column(String(100), nullable=False)
    codigo_dane: Mapped[str | None] = mapped_column(String(5))
    latitud: Mapped[float | None] = mapped_column(Float)
    longitud: Mapped[float | None] = mapped_column(Float)
    estado: Mapped[EstadoGeneral] = mapped_column(
        Enum(EstadoGeneral, name="estado_general", values_callable=enum_values),
        nullable=False,
        server_default=text("'ACTIVO'"),
    )


class Ruta(Base):
    __tablename__ = "ruta"
    __table_args__ = (
        CheckConstraint("id_origen <> id_destino", name="chk_ruta_origen_destino_distintos"),
        UniqueConstraint("id_origen", "id_destino", name="uq_ruta_origen_destino"),
        CheckConstraint("distancia_km > 0", name="chk_ruta_distancia_positiva"),
        CheckConstraint("duracion_estimada_min > 0", name="chk_ruta_duracion_positiva"),
        CheckConstraint("tarifa_base > 0", name="chk_ruta_tarifa_positiva"),
    )

    id_ruta: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_origen: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ciudad.id_ciudad"), nullable=False
    )
    id_destino: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ciudad.id_ciudad"), nullable=False
    )
    distancia_km: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    duracion_estimada_min: Mapped[int] = mapped_column(Integer, nullable=False)
    tarifa_base: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    estado: Mapped[EstadoGeneral] = mapped_column(
        Enum(EstadoGeneral, name="estado_general", values_callable=enum_values),
        nullable=False,
        server_default=text("'ACTIVO'"),
    )


class Bus(Base):
    __tablename__ = "bus"
    __table_args__ = (
        CheckConstraint(
            "capacidad > 0 AND capacidad <= 60", name="chk_bus_capacidad_valida"
        ),
    )

    id_bus: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    placa: Mapped[str] = mapped_column(String(15), nullable=False, unique=True)
    modelo: Mapped[str | None] = mapped_column(String(80))
    capacidad: Mapped[int] = mapped_column(Integer, nullable=False)
    estado: Mapped[EstadoBus] = mapped_column(
        Enum(EstadoBus, name="estado_bus", values_callable=enum_values),
        nullable=False,
        server_default=text("'ACTIVO'"),
    )

    sillas: Mapped[list["SillaBus"]] = relationship(
        back_populates="bus", cascade="all, delete-orphan"
    )


class SillaBus(Base):
    __tablename__ = "silla_bus"
    __table_args__ = (UniqueConstraint("id_bus", "numero", name="uq_silla_bus_numero"),)

    id_silla: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_bus: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("bus.id_bus", ondelete="CASCADE"), nullable=False
    )
    numero: Mapped[str] = mapped_column(String(10), nullable=False)
    ubicacion: Mapped[str | None] = mapped_column(String(30))
    estado: Mapped[EstadoSilla] = mapped_column(
        Enum(EstadoSilla, name="estado_silla", values_callable=enum_values),
        nullable=False,
        server_default=text("'HABILITADA'"),
    )

    bus: Mapped[Bus] = relationship(back_populates="sillas")


class Conductor(Base):
    __tablename__ = "conductor"

    id_conductor: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    documento: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    licencia: Mapped[str] = mapped_column(String(40), nullable=False)
    telefono: Mapped[str | None] = mapped_column(String(30))
    estado: Mapped[EstadoGeneral] = mapped_column(
        Enum(EstadoGeneral, name="estado_general", values_callable=enum_values),
        nullable=False,
        server_default=text("'ACTIVO'"),
    )


class Viaje(Base):
    __tablename__ = "viaje"
    __table_args__ = (
        CheckConstraint(
            "fecha_hora_llegada > fecha_hora_salida", name="chk_viaje_fechas_validas"
        ),
        CheckConstraint("precio_pasaje > 0", name="chk_viaje_precio_positivo"),
        Index(
            "idx_viaje_busqueda", "id_ruta", "fecha_hora_salida", "estado"
        ),
    )

    id_viaje: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_ruta: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ruta.id_ruta"), nullable=False
    )
    id_bus: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("bus.id_bus"), nullable=False
    )
    id_conductor: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conductor.id_conductor"), nullable=False
    )
    fecha_hora_salida: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    fecha_hora_llegada: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    precio_pasaje: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    estado: Mapped[EstadoViaje] = mapped_column(
        Enum(EstadoViaje, name="estado_viaje", values_callable=enum_values),
        nullable=False,
        server_default=text("'PROGRAMADO'"),
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    ruta: Mapped[Ruta] = relationship()
    bus: Mapped[Bus] = relationship()
    conductor: Mapped[Conductor] = relationship()
