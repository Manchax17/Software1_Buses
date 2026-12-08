"""Esquemas Pydantic del subsistema de ventas."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from compartido.enums import EstadoCompra, EstadoReserva, EstadoTiquete


class PasajeroInput(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    documento: str = Field(min_length=5, max_length=30)
    id_silla: int = Field(gt=0)


class CompraCreate(BaseModel):
    id_viaje: int = Field(gt=0)
    pasajeros: list[PasajeroInput] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def validar_sillas_unicas(self) -> "CompraCreate":
        sillas = [pasajero.id_silla for pasajero in self.pasajeros]
        if len(sillas) != len(set(sillas)):
            raise ValueError("Cada pasajero debe tener una silla distinta")
        return self


class PasajeroOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_pasajero: int
    nombre: str
    documento: str


class ReservaOut(BaseModel):
    id_reserva: int
    id_viaje: int
    id_silla: int
    numero_silla: str | None = None
    estado: EstadoReserva
    fecha_hora_expiracion: datetime


class CompraOut(BaseModel):
    id_compra: int
    id_usuario: int
    fecha_hora: datetime
    total: Decimal
    estado: EstadoCompra
    id_viaje: int
    pasajeros: list[PasajeroOut]
    reservas: list[ReservaOut]


class CompraPendienteOut(CompraOut):
    """Compra activa recuperable del usuario autenticado (C1)."""

    origen: str
    destino: str
    fecha_hora_salida: datetime
    fecha_hora_expiracion: datetime
    estado_financiero: Literal["PENDIENTE", "APROBADO", "RECHAZADO", "CONCILIACION_MANUAL"] | None
    puede_continuar: bool
    puede_abandonar: bool
    motivo_no_abandonable: str | None


class AbandonoOut(BaseModel):
    id_compra: int
    estado: EstadoCompra
    abandonada: bool
    sillas_liberadas: list[int]
    fecha_hora_abandono: datetime | None
    mensaje: str


class TiqueteOut(BaseModel):
    id_tiquete: int
    codigo_tiquete: str
    id_compra: int
    id_viaje: int
    id_pasajero: int
    nombre_pasajero: str
    documento_pasajero: str
    id_silla: int
    numero_silla: str
    precio: Decimal
    estado: EstadoTiquete
    emitido_en: datetime
    origen: str
    destino: str
    fecha_hora_salida: datetime
    fecha_hora_llegada: datetime
    fecha_cancelacion: datetime | None = None
    porcentaje_reembolso: Decimal | None = None
    monto_reembolso: Decimal | None = None
