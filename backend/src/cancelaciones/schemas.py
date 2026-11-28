"""Esquemas Pydantic del subsistema de cancelaciones."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from compartido.enums import EstadoCancelacion


class CotizacionOut(BaseModel):
    id_tiquete: int
    fecha_hora_salida: datetime
    fecha_hora_consulta: datetime
    anticipacion_horas: Decimal
    porcentaje_reembolso: Decimal
    monto_reembolso: Decimal


class CancelacionOut(BaseModel):
    id_cancelacion: int
    id_tiquete: int
    fecha_hora: datetime
    anticipacion_horas: Decimal
    porcentaje_reembolso: Decimal
    monto_reembolso: Decimal
    estado: EstadoCancelacion
