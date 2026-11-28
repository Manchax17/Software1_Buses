"""Semillas explícitas de desarrollo para el sistema de transporte.

Uso (desde ``backend/``, después de ``alembic upgrade head``):

    python scripts/seed_dev.py

No se ejecuta automáticamente ni desde Docker: Alembic es la única autoridad
del esquema. Las contraseñas son de demostración y se cifran con pwdlib.
"""

import asyncio
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import select  # noqa: E402

from compartido.database import SessionFactory, dispose_engine  # noqa: E402
from compartido.enums import (  # noqa: E402
    EstadoBus,
    EstadoGeneral,
    EstadoSilla,
    EstadoViaje,
    RolUsuario,
)
from compartido.security import hash_password  # noqa: E402
from compartido.utils import app_timezone, utc_now  # noqa: E402
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje  # noqa: E402
from usuarios.models import Usuario  # noqa: E402

CIUDADES = [
    ("Bucaramanga", "Santander"),
    ("Pamplona", "Norte de Santander"),
    ("Cúcuta", "Norte de Santander"),
    ("San Gil", "Santander"),
]

RUTAS = [
    ("Bucaramanga", "Pamplona", Decimal("125.00"), 210, Decimal("45000.00")),
    ("Pamplona", "Cúcuta", Decimal("75.00"), 110, Decimal("25000.00")),
    ("Bucaramanga", "Cúcuta", Decimal("198.00"), 320, Decimal("65000.00")),
    ("Bucaramanga", "San Gil", Decimal("96.00"), 150, Decimal("32000.00")),
]


async def _get_or_create_ciudad(session, nombre: str, departamento: str) -> Ciudad:
    result = await session.execute(
        select(Ciudad).where(
            Ciudad.nombre == nombre, Ciudad.departamento == departamento
        )
    )
    ciudad = result.scalar_one_or_none()
    if ciudad is None:
        ciudad = Ciudad(
            nombre=nombre,
            departamento=departamento,
            estado=EstadoGeneral.ACTIVO,
        )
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
            telefono="3000000000",
            rol=rol,
            estado=EstadoGeneral.ACTIVO,
        )
        session.add(user)
        await session.flush()
    return user


async def _get_or_create_bus(session, placa: str, modelo: str, capacidad: int) -> Bus:
    result = await session.execute(select(Bus).where(Bus.placa == placa))
    bus = result.scalar_one_or_none()
    if bus is None:
        bus = Bus(
            placa=placa,
            modelo=modelo,
            capacidad=capacidad,
            estado=EstadoBus.ACTIVO,
        )
        for numero in range(1, capacidad + 1):
            bus.sillas.append(
                SillaBus(
                    numero=f"{numero:02d}",
                    ubicacion="VENTANA" if numero % 2 == 1 else "PASILLO",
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
            telefono="3150000000",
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

        ciudades: dict[str, Ciudad] = {}
        for nombre, departamento in CIUDADES:
            ciudades[nombre] = await _get_or_create_ciudad(
                session, nombre, departamento
            )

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

        bus1 = await _get_or_create_bus(
            session, "WXY-101", "Marcopolo Paradiso G7", 20
        )
        bus2 = await _get_or_create_bus(session, "WXY-202", "Chevrolet LV152", 20)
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
            (rutas[0], bus1, conductor1, base, base + timedelta(hours=3, minutes=30), Decimal("45000.00")),
            (rutas[2], bus2, conductor2, base + timedelta(hours=6), base + timedelta(hours=11, minutes=20), Decimal("65000.00")),
            (rutas[1], bus1, conductor1, base + timedelta(days=1, hours=1), base + timedelta(days=1, hours=2, minutes=50), Decimal("25000.00")),
        ]
        for ruta, bus, conductor, salida, llegada, precio in programaciones:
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
                        precio_pasaje=precio,
                        estado=EstadoViaje.PROGRAMADO,
                    )
                )

        await session.commit()

    print("Semillas de desarrollo aplicadas.")
    print("Administrador: admin@transporte.edu.co / Admin123*")
    print("Cliente:       cliente@transporte.edu.co / Cliente123*")


async def main() -> None:
    try:
        await seed()
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
