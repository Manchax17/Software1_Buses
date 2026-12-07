"""Catálogo y calendario puros compartidos por las semillas explícitas."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from compartido.enums import EstadoBus, EstadoGeneral, EstadoSilla
from despacho.models import Bus, Ruta, SillaBus


@dataclass(frozen=True)
class Corredor:
    destino: str
    km: int
    minutos: int
    tarifa: int
    turnos: tuple[tuple[str, str], ...]


SEDE = "Pamplona"
COLOMBIA = ZoneInfo("America/Bogota")
PREPARACION = timedelta(hours=1)
CORREDORES = (
    Corredor("Cúcuta", 75, 120, 30000, (("05:30", "08:30"), ("09:00", "12:00"),
                                       ("14:00", "17:00"), ("18:00", "21:00"))),
    Corredor("Bucaramanga", 125, 210, 55000, (("06:30", "11:00"), ("12:00", "16:30"),
                                             ("17:00", "21:30"))),
    Corredor("Málaga", 113, 240, 45000, (("13:00", "18:00"),)),
    Corredor("Chinácota", 49, 90, 22000, (("18:00", "20:30"),)),
    Corredor("Bogotá", 527, 660, 130000, (("06:00", "19:00"),)),
)


@dataclass(frozen=True)
class DatosRuta:
    origen: str
    destino: str
    distancia: Decimal
    minutos: int
    tarifa: Decimal


def rutas_academicas():
    for corredor in CORREDORES:
        for origen, destino in ((SEDE, corredor.destino), (corredor.destino, SEDE)):
            yield DatosRuta(origen, destino, Decimal(corredor.km), corredor.minutos, Decimal(corredor.tarifa))


def nueva_ruta(inicio, fin, distancia, minutos, tarifa):
    return Ruta(id_origen=inicio, id_destino=fin, distancia_km=distancia,
                duracion_estimada_min=minutos, tarifa_base=tarifa, estado=EstadoGeneral.ACTIVO)


def nuevo_bus(placa, capacidad):
    return Bus(placa=placa, capacidad=capacidad, estado=EstadoBus.ACTIVO,
               sillas=[SillaBus(numero=numero, estado=EstadoSilla.HABILITADA)
                       for numero in numeros_sillas(capacidad)])


def numeros_sillas(capacidad):
    return (f"{n:02d}" for n in range(1, capacidad + 1))


def ficha_bus(indice):
    return f"D26-{indice + 1:02d}", (19, 30, 40)[indice % 3]


def ficha_conductor(numero):
    return f"DEMO-D26-{numero:02d}", f"Conductor Demo D26 {numero:02d}", f"DEMO-C3-D26-{numero:02d}"


@dataclass(frozen=True)
class Salida:
    origen: str
    destino: str
    hora: datetime
    bus: int
    conductor: int


def programacion_dia(dia, indice_dia):
    turnos = []
    turno = 0
    for corredor in CORREDORES:
        for ida, regreso in corredor.turnos:
            bus = (indice_dia % 2) * 10 + turno
            # Bogotá usa dos conductores: quien llega de madrugada descansa
            # ese día, y el siguiente turno de regreso ya está en Bogotá.
            if corredor.destino == "Bogotá":
                ida_conductor = (27, 29, 28)[indice_dia % 3]
                regreso_conductor = (28, 27, 29)[indice_dia % 3]
            else:
                ida_conductor = regreso_conductor = (indice_dia % 3) * 9 + turno
            turnos.extend((
                Salida(SEDE, corredor.destino, datetime.combine(dia, time.fromisoformat(ida), COLOMBIA), bus, ida_conductor),
                Salida(corredor.destino, SEDE, datetime.combine(dia, time.fromisoformat(regreso), COLOMBIA), bus, regreso_conductor),
            ))
            turno += 1
    return sorted(turnos, key=lambda salida: salida.hora)
