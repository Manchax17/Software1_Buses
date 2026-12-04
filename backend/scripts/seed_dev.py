"""Semillas explícitas de desarrollo para el sistema de transporte.

Uso (desde ``backend/``, después de ``alembic upgrade head``):

    python scripts/seed_dev.py
    python scripts/seed_dev.py --diciembre-2026 --confirmar-base transporte_dev

No se ejecuta automáticamente ni desde Docker: Alembic es la única autoridad
del esquema. Las contraseñas son de demostración y se cifran con pwdlib.
"""

import argparse
import asyncio
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import or_, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import DBAPIError, SQLAlchemyError  # noqa: E402

from compartido.config import settings  # noqa: E402
from compartido.database import SessionFactory, dispose_engine  # noqa: E402
from compartido.enums import (  # noqa: E402
    EstadoBus,
    EstadoGeneral,
    EstadoSilla,
    EstadoViaje,
    RolUsuario,
)
from compartido.exceptions import ConflictError  # noqa: E402
from compartido.security import hash_password  # noqa: E402
from compartido.utils import app_timezone, utc_now  # noqa: E402
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje  # noqa: E402
from despacho.service import _validar_cruces  # noqa: E402
from usuarios.models import Usuario  # noqa: E402

CIUDADES = ["Bucaramanga", "Pamplona", "Cúcuta", "San Gil"]

RUTAS = [
    ("Bucaramanga", "Pamplona", Decimal("125.00"), 210, Decimal("45000.00")),
    ("Pamplona", "Cúcuta", Decimal("75.00"), 110, Decimal("25000.00")),
    ("Bucaramanga", "Cúcuta", Decimal("198.00"), 320, Decimal("65000.00")),
    ("Bucaramanga", "San Gil", Decimal("96.00"), 150, Decimal("32000.00")),
]


async def _get_or_create_ciudad(session, nombre: str) -> Ciudad:
    result = await session.execute(select(Ciudad).where(Ciudad.nombre == nombre))
    ciudad = result.scalar_one_or_none()
    if ciudad is None:
        ciudad = Ciudad(nombre=nombre)
        session.add(ciudad)
        await session.flush()
    return ciudad


async def _get_or_create_usuario(
    session, nombre: str, correo: str, password: str, rol: RolUsuario
) -> Usuario:
    result = await session.execute(select(Usuario).where(Usuario.correo == correo))
    user = result.scalar_one_or_none()
    if user is None:
        user = Usuario(
            nombre=nombre,
            correo=correo,
            password_hash=hash_password(password),
            rol=rol,
            estado=EstadoGeneral.ACTIVO,
        )
        session.add(user)
        await session.flush()
    return user


async def _get_or_create_bus(session, placa: str, capacidad: int) -> Bus:
    result = await session.execute(select(Bus).where(Bus.placa == placa))
    bus = result.scalar_one_or_none()
    if bus is None:
        bus = Bus(
            placa=placa,
            capacidad=capacidad,
            estado=EstadoBus.ACTIVO,
        )
        for numero in range(1, capacidad + 1):
            bus.sillas.append(
                SillaBus(
                    numero=f"{numero:02d}",
                    estado=EstadoSilla.HABILITADA,
                )
            )
        session.add(bus)
        await session.flush()
    return bus


async def _get_or_create_conductor(
    session, documento: str, nombre: str, licencia: str
) -> Conductor:
    result = await session.execute(
        select(Conductor).where(Conductor.documento == documento)
    )
    conductor = result.scalar_one_or_none()
    if conductor is None:
        conductor = Conductor(
            documento=documento,
            nombre=nombre,
            licencia=licencia,
            estado=EstadoGeneral.ACTIVO,
        )
        session.add(conductor)
        await session.flush()
    return conductor


async def seed() -> None:
    now = utc_now()
    tz = app_timezone()

    async with SessionFactory() as session:
        await _get_or_create_usuario(
            session,
            "Administrador de Desarrollo",
            "admin@transporte.edu.co",
            "Admin123*",
            RolUsuario.ADMINISTRADOR,
        )
        await _get_or_create_usuario(
            session,
            "Cliente de Desarrollo",
            "cliente@transporte.edu.co",
            "Cliente123*",
            RolUsuario.CLIENTE,
        )

        ciudades = {nombre: await _get_or_create_ciudad(session, nombre) for nombre in CIUDADES}

        rutas: list[Ruta] = []
        for origen, destino, distancia, duracion, tarifa in RUTAS:
            result = await session.execute(
                select(Ruta).where(
                    Ruta.id_origen == ciudades[origen].id_ciudad,
                    Ruta.id_destino == ciudades[destino].id_ciudad,
                )
            )
            ruta = result.scalar_one_or_none()
            if ruta is None:
                ruta = Ruta(
                    id_origen=ciudades[origen].id_ciudad,
                    id_destino=ciudades[destino].id_ciudad,
                    distancia_km=distancia,
                    duracion_estimada_min=duracion,
                    tarifa_base=tarifa,
                    estado=EstadoGeneral.ACTIVO,
                )
                session.add(ruta)
                await session.flush()
            rutas.append(ruta)

        bus1 = await _get_or_create_bus(session, "WXY-101", 20)
        bus2 = await _get_or_create_bus(session, "WXY-202", 20)
        conductor1 = await _get_or_create_conductor(
            session, "1090111222", "Carlos Andrés Mendoza", "C2-987654"
        )
        conductor2 = await _get_or_create_conductor(
            session, "1090333444", "Jorge Iván Ramírez", "C3-123456"
        )

        # Viajes relativos al momento de ejecutar la semilla: siempre quedan
        # en el futuro después de insertarlos. Las horas se interpretan en
        # America/Bogota y se almacenan en UTC.
        base = (now.astimezone(tz) + timedelta(days=2)).replace(
            hour=8, minute=0, second=0, microsecond=0
        )
        programaciones = [
            (rutas[0], bus1, conductor1, base, base + timedelta(hours=3, minutes=30)),
            (rutas[2], bus2, conductor2, base + timedelta(hours=6), base + timedelta(hours=11, minutes=20)),
            (rutas[1], bus1, conductor1, base + timedelta(days=1, hours=1), base + timedelta(days=1, hours=2, minutes=50)),
        ]
        for ruta, bus, conductor, salida, llegada in programaciones:
            result = await session.execute(
                select(Viaje).where(
                    Viaje.id_ruta == ruta.id_ruta,
                    Viaje.id_bus == bus.id_bus,
                    Viaje.fecha_hora_salida == salida.astimezone(now.tzinfo),
                )
            )
            if result.scalar_one_or_none() is None:
                session.add(
                    Viaje(
                        id_ruta=ruta.id_ruta,
                        id_bus=bus.id_bus,
                        id_conductor=conductor.id_conductor,
                        fecha_hora_salida=salida,
                        fecha_hora_llegada=llegada,
                        estado=EstadoViaje.PROGRAMADO,
                    )
                )

        await session.commit()

    print("Semillas de desarrollo aplicadas.")
    print("Administrador: admin@transporte.edu.co / Admin123*")
    print("Cliente:       cliente@transporte.edu.co / Cliente123*")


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
DESTINO_INSEGURO = (
    "se requiere PostgreSQL local de desarrollo/pruebas y confirmar su nombre (_dev o _test)."
)
PROGRESION = (EstadoViaje.PROGRAMADO, EstadoViaje.EN_CURSO, EstadoViaje.FINALIZADO)


class ErrorSemilla(ValueError):
    pass


def _validar_destino(nombre: str | None) -> None:
    url = make_url(settings.async_database_url)
    if (
        settings.environment.strip().lower() not in {"local", "dev", "development", "test", "testing"}
        or url.drivername != "postgresql+asyncpg"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
        or url.query
        or not nombre or not nombre.endswith(("_dev", "_test")) or url.database != nombre
    ):
        raise ErrorSemilla(DESTINO_INSEGURO)


@dataclass(frozen=True)
class Salida:
    origen: str
    destino: str
    hora: datetime
    bus: int
    conductor: int


def _programacion():
    for indice_dia in range(31):
        dia = date(2026, 12, indice_dia + 1)
        turnos = []
        turno = 0
        for corredor in CORREDORES:
            for ida, regreso in corredor.turnos:
                bus = (indice_dia % 2) * 10 + turno
                # Bogotá usa dos conductores: alternan ciudad, con una tercera persona
                # para que quien llega de madrugada no vuelva a salir ese mismo día.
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
        yield from sorted(turnos, key=lambda salida: salida.hora)


async def _recursos(session, resumen):
    ciudades = {}
    for nombre in (SEDE, *(corredor.destino for corredor in CORREDORES)):
        ciudad = await session.scalar(select(Ciudad).where(Ciudad.nombre == nombre))
        resumen["ciudades", "reutilizados" if ciudad else "creados"] += 1
        ciudades[nombre] = ciudad or await _get_or_create_ciudad(session, nombre)

    rutas = {}
    avisos = []
    for corredor in CORREDORES:
        for origen, destino in ((SEDE, corredor.destino), (corredor.destino, SEDE)):
            inicio, fin = ciudades[origen].id_ciudad, ciudades[destino].id_ciudad
            ruta = await session.scalar(select(Ruta).where(Ruta.id_origen == inicio, Ruta.id_destino == fin))
            resumen["rutas", "reutilizados" if ruta else "creados"] += 1
            if ruta is None:
                ruta = Ruta(id_origen=inicio, id_destino=fin, distancia_km=Decimal(corredor.km),
                            duracion_estimada_min=corredor.minutos, tarifa_base=Decimal(corredor.tarifa),
                            estado=EstadoGeneral.ACTIVO)
                session.add(ruta)
            elif ruta.estado != EstadoGeneral.ACTIVO:
                raise ErrorSemilla(f"la ruta {origen} → {destino} está inactiva.")
            elif (ruta.duracion_estimada_min, ruta.tarifa_base) != (corredor.minutos, corredor.tarifa):
                avisos.append(f"Ruta {origen} → {destino}: se conservan {ruta.duracion_estimada_min} min y {ruta.tarifa_base} COP.")
            rutas[origen, destino] = ruta

    buses = []
    for i in range(20):
        placa, capacidad = f"D26-{i + 1:02d}", (19, 30, 40)[i % 3]
        bus = await session.scalar(select(Bus).where(Bus.placa == placa))
        resumen["buses", "reutilizados" if bus else "creados"] += 1
        resumen["sillas", "reutilizados" if bus else "creados"] += capacidad
        if bus is None:
            bus = await _get_or_create_bus(session, placa, capacidad)
        else:
            numeros = set(await session.scalars(select(SillaBus.numero).where(SillaBus.id_bus == bus.id_bus)))
            if (bus.capacidad != capacidad or bus.estado != EstadoBus.ACTIVO
                    or numeros != {f"{n:02d}" for n in range(1, capacidad + 1)}):
                raise ErrorSemilla(f"el bus {placa} no coincide con la flota de demostración.")
        buses.append(bus)

    conductores = []
    for i in range(1, 31):
        documento, nombre, licencia = f"DEMO-D26-{i:02d}", f"Conductor Demo D26 {i:02d}", f"DEMO-C3-D26-{i:02d}"
        conductor = await session.scalar(select(Conductor).where(Conductor.documento == documento))
        resumen["conductores", "reutilizados" if conductor else "creados"] += 1
        if conductor is None:
            conductor = await _get_or_create_conductor(session, documento, nombre, licencia)
        elif (conductor.nombre, conductor.licencia, conductor.estado) != (nombre, licencia, EstadoGeneral.ACTIVO):
            raise ErrorSemilla(f"el conductor {documento} no coincide con la flota de demostración.")
        conductores.append(conductor)
    return rutas, buses, conductores, avisos


async def _cargar_viajes(session, rutas, buses, conductores, ahora, resumen):
    existentes = (await session.scalars(select(Viaje).where(or_(
        Viaje.id_bus.in_([bus.id_bus for bus in buses]),
        Viaje.id_conductor.in_([conductor.id_conductor for conductor in conductores]),
    )))).all()
    previos = {(v.id_ruta, v.id_bus, v.fecha_hora_salida): v for v in existentes}
    if len(previos) != len(existentes):
        raise ErrorSemilla("hay viajes duplicados que usan la flota de demostración.")
    ubicaciones = {("conductor", 28): ("Bogotá", None)}
    for salida in _programacion():
        ruta = rutas[salida.origen, salida.destino]
        hora = salida.hora.astimezone(UTC)
        llegada = hora + timedelta(minutes=ruta.duracion_estimada_min)
        contexto = f"{salida.origen} → {salida.destino}, {salida.hora.isoformat(timespec='minutes')}"
        for recurso in (("bus", salida.bus), ("conductor", salida.conductor)):
            ciudad, disponible = ubicaciones.get(recurso, (SEDE, None))
            if ciudad != salida.origen or (disponible is not None and hora < disponible):
                raise ErrorSemilla(f"no hay intervalo o ubicación válidos para {recurso[0]} en {contexto}.")
            ubicaciones[recurso] = salida.destino, llegada + PREPARACION
        bus, conductor = buses[salida.bus], conductores[salida.conductor]
        estado = (EstadoViaje.FINALIZADO if llegada <= ahora else
                  EstadoViaje.EN_CURSO if hora <= ahora else EstadoViaje.PROGRAMADO)
        viaje = previos.pop((ruta.id_ruta, bus.id_bus, hora), None)
        if viaje is not None and (viaje.id_conductor != conductor.id_conductor
                                 or viaje.fecha_hora_llegada != llegada or viaje.estado == EstadoViaje.CANCELADO):
            raise ErrorSemilla(f"el viaje existente no coincide con la programación de {contexto}.")
        if viaje is not None and PROGRESION.index(viaje.estado) >= PROGRESION.index(estado):
            resumen["viajes", "reutilizados"] += 1
            continue
        try:
            await _validar_cruces(session, bus.id_bus, conductor.id_conductor, hora, llegada,
                                  excluir_viaje_id=viaje.id_viaje if viaje else None)
        except ConflictError as exc:
            raise ErrorSemilla(f"hay un solapamiento de despacho para {contexto}.") from exc
        if viaje is None:
            session.add(Viaje(id_ruta=ruta.id_ruta, id_bus=bus.id_bus, id_conductor=conductor.id_conductor,
                             fecha_hora_salida=hora, fecha_hora_llegada=llegada, estado=estado))
            resumen["viajes", "creados"] += 1
        else:
            viaje.estado = estado
            resumen["viajes", "actualizados"] += 1
    for viaje in previos.values():
        if viaje.estado != EstadoViaje.CANCELADO:
            raise ErrorSemilla(f"el viaje ajeno {viaje.id_viaje} ya usa la flota de demostración.")
        resumen["viajes", "omitidos"] += 1


async def seed_diciembre(nombre: str | None) -> None:
    _validar_destino(nombre)
    resumen = Counter()
    async with SessionFactory.begin() as session:
        await session.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
        if await session.scalar(text("SELECT current_database()")) != nombre:
            raise ErrorSemilla(DESTINO_INSEGURO)
        # Serializa las ejecuciones y protege la identificación de viajes (sin clave
        # única de negocio) mientras se valida e inserta la programación completa.
        try:
            await session.execute(text("LOCK TABLE viaje IN SHARE ROW EXCLUSIVE MODE NOWAIT"))
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == "55P03":  # lock_not_available
                raise ErrorSemilla("hay una escritura concurrente en viajes; no se aplicó la semilla.") from exc
            raise
        rutas, buses, conductores, avisos = await _recursos(session, resumen)
        await _cargar_viajes(session, rutas, buses, conductores, utc_now(), resumen)
    for aviso in avisos:
        print(aviso)
    for entidad in ("ciudades", "rutas", "buses", "conductores", "sillas", "viajes"):
        print(f"{entidad}: " + " ".join(f"{evento}={resumen[entidad, evento]}" for evento in
                                       ("creados", "reutilizados", "omitidos", "actualizados")))
    print("Errores: 0")


async def main() -> int:
    parser = argparse.ArgumentParser(description="Aplica semillas de desarrollo; sin opciones usa la semilla anterior.")
    parser.add_argument("--diciembre-2026", action="store_true", help="Carga los viajes de demostración de diciembre de 2026.")
    parser.add_argument("--confirmar-base", metavar="NOMBRE", help="Confirma la base PostgreSQL local (_dev o _test) para diciembre.")
    args = parser.parse_args()
    if args.confirmar_base and not args.diciembre_2026:
        parser.error("--confirmar-base solo se usa con --diciembre-2026")
    try:
        if args.diciembre_2026:
            try:
                await seed_diciembre(args.confirmar_base)
            except (ErrorSemilla, SQLAlchemyError, OSError) as exc:
                detalle = (str(exc) if isinstance(exc, ErrorSemilla) else
                           f"falló PostgreSQL ({type(exc).__name__}); verificá conexión, migraciones y escrituras concurrentes.")
                print(f"Error de semilla (1 error): {detalle}", file=sys.stderr)
                return 1
        else:
            await seed()
    finally:
        await dispose_engine()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
