"""Esquemas Pydantic del subsistema de pagos."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from compartido.enums import EstadoPago, MetodoPago


class TarjetaInput(BaseModel):
    token_tarjeta: str = Field(min_length=4, max_length=120)
    ultimos4: str = Field(pattern=r"^\d{4}$")
    franquicia: str = Field(min_length=2, max_length=30)


class PSEInput(BaseModel):
    banco: str = Field(min_length=2, max_length=80)
    referencia_pse: str = Field(min_length=3, max_length=80)


class PagoSimuladoRequest(BaseModel):
    id_compra: int = Field(gt=0)
    metodo: MetodoPago
    tarjeta: TarjetaInput | None = None
    pse: PSEInput | None = None

    @model_validator(mode="after")
    def validar_datos_metodo(self) -> "PagoSimuladoRequest":
        if self.metodo == MetodoPago.TARJETA and self.tarjeta is None:
            raise ValueError("El método TARJETA requiere datos de tarjeta")
        if self.metodo == MetodoPago.PSE and self.pse is None:
            raise ValueError("El método PSE requiere datos PSE")
        return self


class PagoOut(BaseModel):
    id_pago: int
    id_compra: int
    monto: Decimal
    metodo: MetodoPago
    estado: EstadoPago
    fecha_hora: datetime
    referencia_pasarela: str
    mensaje: str | None
