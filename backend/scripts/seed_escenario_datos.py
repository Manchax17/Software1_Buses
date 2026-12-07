"""Plan y materialización de los fixtures, sin commits ni servicios con efectos."""

from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import insert

from cancelaciones.models import Cancelacion
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from pagos.models import DatosPSE, DatosTarjeta, Pago, TransaccionPago
from seed_guard import SeedError
from usuarios.models import Usuario
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete

BOGOTA = ZoneInfo("America/Bogota")
LOT_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]{0,23}"
DATE_PATTERN = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
TIME_PATTERN = r"T[0-9]{2}:[0-9]{2}"
ANCHOR_PATTERN = DATE_PATTERN + TIME_PATTERN
MARKER = "DEMO-ESC/v1"
EMPTY_DIGEST = "A" * 43
SEATS = 20
RESERVATION = timedelta(minutes=10)
HISTORIA = timedelta(hours=2)
COBRO = timedelta(minutes=1)
ANULACION = timedelta(minutes=2)
MODELS = (Bus, Cancelacion, Ciudad, Compra, Conductor, DatosPSE, DatosTarjeta, Pago,
          Pasajero, ReservaSilla, Ruta, SillaBus, Tiquete, TransaccionPago, Usuario, Viaje)
TABLES = {model.__tablename__: model.__table__ for model in MODELS}


def fecha_local(value: str) -> datetime:
    if re.fullmatch(rf"{DATE_PATTERN}(?:{TIME_PATTERN})?", value):
        return datetime.fromisoformat(value if "T" in value else value + "T12:00").replace(tzinfo=BOGOTA)
    raise ValueError("fecha local inválida")


@dataclass(frozen=True)
class Identidad:
    lote: str
    ancla: datetime

    @property
    def clave(self) -> str:
        digest = hashlib.sha256(self.lote.encode("ascii")).digest()
        return base64.b32encode(digest).decode("ascii").rstrip("=")

    @property
    def fecha(self) -> str:
        return self.ancla.isoformat(timespec="minutes")[:16]

    def marcador(self, grupo: str, digest: str | None = None) -> str:
        return " ".join(filter(None, (MARKER, grupo, self.lote, self.fecha, digest)))

    def cuenta(self, actor: str) -> str:
        return f"demo-esc.{self.clave[:32].lower()}.{actor.lower()}@example.com"

    def placa(self, caso: str) -> str:
        # Límite del esquema: 15 caracteres. Una colisión corta falla cerrada.
        return f"DEMO-ESC-{self.clave[:5]}{caso}"

    def etiqueta(self, caso: str) -> str:
        return f"DEMO-ESC-{self.clave[:14]}-{caso}"


@dataclass(frozen=True)
class Caso:
    codigo: str
    salida: datetime
    estado: str = "PROGRAMADO"
    compras: tuple[int, ...] = ()

    @property
    def bus(self) -> str:
        return "D" if self.codigo == "E" else self.codigo

    @property
    def ventas(self) -> int:
        return sum(self.compras) if self.codigo not in "FGHL" else 0


BASE_CASES = "ABCDEGHIJKLMN"


def programa(identidad: Identidad, duracion: int) -> dict[str, Caso]:
    ancla = identidad.ancla
    # Mantener la fecha comercial futura aunque la ventana del ancla cruce medianoche.
    comercial = datetime.combine(ancla.date() + timedelta(days=2), time(8), BOGOTA)
    # E reutiliza D, con tiempo de llegada, regreso sin pasajeros y una hora de preparación.
    return {item.codigo: item for item in (
        Caso("A", comercial), Caso("B", comercial, compras=(5, 3)),
        Caso("C", comercial, compras=(5, 5, 5, 3)), Caso("D", comercial, compras=(5, 5, 5, 5)),
        Caso("E", comercial + timedelta(minutes=2 * duracion, hours=1)),
        Caso("F", comercial, compras=(1,)), Caso("G", comercial, compras=(1,)),
        Caso("H", comercial, compras=(1,)), Caso("I", ancla + timedelta(hours=48), compras=(1,)),
        Caso("J", ancla + timedelta(hours=8), compras=(1,)),
        Caso("K", ancla + timedelta(minutes=90), compras=(1,)),
        Caso("L", ancla + timedelta(hours=48), compras=(1,)),
        Caso("M", comercial, "CANCELADO"),
        Caso("N", ancla - timedelta(days=1, minutes=duracion), "FINALIZADO"),
    )}


def exige_ventana(identidad: Identidad, ahora: datetime) -> None:
    if not identidad.ancla - timedelta(minutes=30) < ahora < identidad.ancla + timedelta(minutes=90):
        raise SeedError("La hora actual no está en la ventana de demostración; elija otra --fecha-demo.")


async def fila(session, modelo, **valores) -> int:
    tabla = modelo.__table__
    return (await session.execute(insert(tabla).values(**valores).returning(*tabla.primary_key))).scalar_one()


async def crear_cuentas(session, identidad: Identidad, hash_base: str, hash_p: str) -> int:
    principal = await fila(session, Usuario, nombre=identidad.marcador("BASE", EMPTY_DIGEST),
                           correo=identidad.cuenta("base"), password_hash=hash_base)
    await fila(session, Usuario, nombre=identidad.marcador("P"), correo=identidad.cuenta("p"),
               password_hash=hash_p)
    return principal


async def crear_viajes(session, identidad, ruta, casos, cuenta, *, ahora_f=None):
    buses = {}
    duracion = timedelta(minutes=ruta["duracion_estimada_min"])
    for caso in casos:
        if caso.bus not in buses:
            bus = await fila(session, Bus, placa=identidad.placa(caso.bus), capacidad=SEATS)
            insert_sillas = insert(SillaBus.__table__).returning(SillaBus.id_silla, sort_by_parameter_order=True)
            sillas = (await session.execute(insert_sillas, [
                {"id_bus": bus, "numero": f"{n:02d}"} for n in range(1, SEATS + 1)
            ])).scalars().all()
            buses[caso.bus] = bus, sillas
        bus, sillas = buses[caso.bus]
        etiqueta = identidad.etiqueta(caso.codigo)
        nombre = identidad.marcador("F", EMPTY_DIGEST) if caso.codigo == "F" else f"{etiqueta} Conductor"
        conductor = await fila(session, Conductor, documento=etiqueta, nombre=nombre, licencia=etiqueta)
        viaje = await fila(session, Viaje, id_ruta=ruta["id_ruta"], id_bus=bus, id_conductor=conductor,
                           fecha_hora_salida=caso.salida, fecha_hora_llegada=caso.salida + duracion,
                           estado=caso.estado)
        comienzo = identidad.ancla - HISTORIA
        if caso.codigo == "F":
            assert ahora_f is not None
            # No tomar el reloj hasta tener cuentas, flota base y viaje F listos.
            comienzo = ahora_f()
            exige_ventana(identidad, comienzo)
        inicio = 0
        for grupo, cantidad in enumerate(caso.compras, 1):
            await crear_compra(session, identidad, cuenta, caso, viaje, ruta["tarifa_base"],
                               comienzo, grupo, sillas[inicio:inicio + cantidad], inicio)
            inicio += cantidad


async def crear_compra(session, identidad, cuenta, caso, viaje, tarifa: Decimal, inicio, grupo, sillas, offset):
    codigo = caso.codigo
    pendiente = codigo in "FG"
    rechazado = codigo == "H"
    cancelado = codigo == "L"
    total = tarifa * len(sillas)
    estado_compra = "PENDIENTE_PAGO" if pendiente else "RECHAZADA" if rechazado else "PAGADA"
    estado_reserva = "ACTIVA" if pendiente else "LIBERADA" if rechazado or cancelado else "CONFIRMADA"
    compra = await fila(session, Compra, id_usuario=cuenta, fecha_hora=inicio, total=total, estado=estado_compra)
    cobro = inicio + COBRO
    garantia = inicio + RESERVATION
    referencia = f"{identidad.etiqueta(codigo)}-{grupo}"
    pago = None
    if not pendiente:
        pago = await fila(session, Pago, id_compra=compra, metodo="PSE", monto=total,
                          estado="RECHAZADO" if rechazado else "APROBADO", fecha_hora=cobro)
        await fila(session, DatosPSE, id_pago=pago, banco="DEMO-ESC (simulado)",
                   referencia_pse=f"{'RECHAZ-' if rechazado else ''}{referencia}")
        await fila(session, TransaccionPago, id_pago=pago, tipo="PAGO", monto=total, fecha_hora=cobro,
                   estado="RECHAZADA" if rechazado else "APROBADA", referencia_pasarela=referencia,
                   mensaje_respuesta="Pago rechazado por la pasarela simulada" if rechazado else "Pago aprobado (simulación)")
    for n, silla in enumerate(sillas, offset + 1):
        documento = f"{identidad.etiqueta(codigo)}-{n:02d}"
        pasajero = await fila(session, Pasajero, id_compra=compra, documento=documento,
                              nombre=f"Pasajero {documento}")
        await fila(session, ReservaSilla, id_compra=compra, id_viaje=viaje, id_silla=silla,
                   fecha_hora_reserva=inicio, fecha_hora_expiracion=garantia, estado=estado_reserva)
        if pendiente or rechazado:
            continue
        tiquete = await fila(session, Tiquete, id_compra=compra, id_viaje=viaje, id_silla=silla,
                             id_pasajero=pasajero, precio=tarifa, emitido_en=cobro,
                             codigo_tiquete=str(uuid5(NAMESPACE_URL, f"{MARKER}:{identidad.lote}:{codigo}:{n}")),
                             estado="CANCELADO" if cancelado else "VENDIDO")
        if cancelado:
            from cancelaciones.service import calcular_reembolso

            momento = inicio + ANULACION
            horas, porcentaje, monto = calcular_reembolso(tarifa, caso.salida, momento)
            await fila(session, Cancelacion, id_tiquete=tiquete, fecha_hora=momento, anticipacion_horas=horas,
                       porcentaje_reembolso=porcentaje, monto_reembolso=monto, estado="PROCESADA")
            await fila(session, TransaccionPago, id_pago=pago, tipo="REEMBOLSO", monto=monto,
                       fecha_hora=momento, estado="APROBADA", referencia_pasarela=f"{referencia}-REF",
                       mensaje_respuesta="Reembolso simulado registrado")
