"""Esquemas Pydantic del subsistema de despacho."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from compartido.enums import (
    EstadoBus,
    EstadoGeneral,
    EstadoSilla,
    EstadoViaje,
)

EstadoSillaMapa = Literal["LIBRE", "RESERVADA", "OCUPADA", "INHABILITADA"]


class CiudadCreate(BaseModel):
    nombre: str = Field(min_length=2, max_length=100)


class CiudadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_ciudad: int
    nombre: str


class RutaCreate(BaseModel):
    id_origen: int = Field(gt=0)
    id_destino: int = Field(gt=0)
    distancia_km: Decimal = Field(gt=0, max_digits=8, decimal_places=2)
    duracion_estimada_min: int = Field(gt=0)
    tarifa_base: Decimal = Field(gt=0, max_digits=12, decimal_places=2)

    @model_validator(mode="after")
    def validar_ciudades(self) -> "RutaCreate":
        if self.id_origen == self.id_destino:
            raise ValueError("La ciudad de origen y destino deben ser distintas")
        return self


class RutaOut(BaseModel):
    id_ruta: int
    id_origen: int
    id_destino: int
    origen: str
    destino: str
    distancia_km: Decimal
    duracion_estimada_min: int
    tarifa_base: Decimal
    estado: EstadoGeneral


class BusCreate(BaseModel):
    placa: str = Field(min_length=5, max_length=15)
    capacidad: int = Field(gt=0, le=60)
    crear_sillas: bool = True


class BusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_bus: int
    placa: str
    capacidad: int
    estado: EstadoBus


class SillaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_silla: int
    numero: str
    estado: EstadoSilla


class ConductorCreate(BaseModel):
    documento: str = Field(min_length=5, max_length=30)
    nombre: str = Field(min_length=2, max_length=120)
    licencia: str = Field(min_length=3, max_length=40)


class ConductorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_conductor: int
    documento: str
    nombre: str
    licencia: str
    estado: EstadoGeneral


class ViajeCreate(BaseModel):
    id_ruta: int = Field(gt=0)
    id_bus: int = Field(gt=0)
    id_conductor: int = Field(gt=0)
    fecha_hora_salida: datetime
    fecha_hora_llegada: datetime

    @model_validator(mode="after")
    def validar_fechas(self) -> "ViajeCreate":
        if self.fecha_hora_llegada <= self.fecha_hora_salida:
            raise ValueError("La llegada debe ser posterior a la salida")
        return self


class ViajeOut(BaseModel):
    id_viaje: int
    id_ruta: int
    origen: str
    destino: str
    fecha_hora_salida: datetime
    fecha_hora_llegada: datetime
    estado: EstadoViaje
    id_bus: int
    placa_bus: str
    capacidad_bus: int
    id_conductor: int
    nombre_conductor: str
    sillas_disponibles: int


class SillaMapaOut(BaseModel):
    id_silla: int
    numero: str
    estado: EstadoSillaMapa


class ViajeDetalleOut(ViajeOut):
    sillas: list[SillaMapaOut]


class EstadoViajeUpdate(BaseModel):
    estado: EstadoViaje



class PasajeroManifiesto(BaseModel):
    silla: str
    nombre: str
    documento: str
    codigo_tiquete: str
    estado: str


class ManifiestoOut(BaseModel):
    id_viaje: int
    origen: str
    destino: str
    fecha_hora_salida: datetime
    fecha_hora_llegada: datetime
    estado: str
    id_bus: int
    placa_bus: str
    capacidad: int
    id_conductor: int
    nombre_conductor: str
    vendidos: int
    ocupacion: float | None
    inconsistencia: str | None
    pasajeros: list[PasajeroManifiesto]
