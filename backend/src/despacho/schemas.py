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
    departamento: str = Field(min_length=2, max_length=100)


class CiudadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_ciudad: int
    nombre: str
    departamento: str
    estado: EstadoGeneral


class MunicipioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_ciudad: int
    nombre: str
    departamento: str
    codigo_dane: str | None = Field(default=None, pattern=r"^[0-9]{5}$")
    latitud: float | None = Field(default=None, ge=-90, le=90)
    longitud: float | None = Field(default=None, ge=-180, le=180)


class MunicipioQuery(BaseModel):
    q: str | None = Field(default=None, min_length=1, max_length=100, description="Buscar por nombre.")
    departamento: str | None = Field(default=None, min_length=1, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90, description="Latitud para ordenar por cercanía; requiere lon.")
    lon: float | None = Field(default=None, ge=-180, le=180, description="Longitud para ordenar por cercanía; requiere lat.")

    @model_validator(mode="after")
    def validar_par_coordenadas(self) -> "MunicipioQuery":
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat y lon deben proporcionarse juntos")
        return self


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
    modelo: str | None = Field(default=None, max_length=80)
    capacidad: int = Field(gt=0, le=60)
    crear_sillas: bool = True


class BusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_bus: int
    placa: str
    modelo: str | None
    capacidad: int
    estado: EstadoBus


class SillaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_silla: int
    numero: str
    ubicacion: str | None
    estado: EstadoSilla


class ConductorCreate(BaseModel):
    documento: str = Field(min_length=5, max_length=30)
    nombre: str = Field(min_length=2, max_length=120)
    licencia: str = Field(min_length=3, max_length=40)
    telefono: str | None = Field(default=None, max_length=30)


class ConductorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_conductor: int
    documento: str
    nombre: str
    licencia: str
    telefono: str | None
    estado: EstadoGeneral


class ViajeCreate(BaseModel):
    id_ruta: int = Field(gt=0)
    id_bus: int = Field(gt=0)
    id_conductor: int = Field(gt=0)
    fecha_hora_salida: datetime
    fecha_hora_llegada: datetime
    precio_pasaje: Decimal = Field(gt=0, max_digits=12, decimal_places=2)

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
    precio_pasaje: Decimal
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
    ubicacion: str | None
    estado: EstadoSillaMapa


class ViajeDetalleOut(ViajeOut):
    sillas: list[SillaMapaOut]


class EstadoViajeUpdate(BaseModel):
    estado: EstadoViaje
