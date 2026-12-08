"""Contrato A4: consulta del manifiesto en PostgreSQL real y sin escrituras.

MANIFIESTO_TEST_DATABASE_URL debe apuntar a una base descartable. Sin esa
variable se crea PostgreSQL 18 con testcontainers.
"""
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from compartido.enums import EstadoCompra, EstadoReserva, EstadoTiquete
from despacho import repository
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from usuarios.models import Usuario
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete
from helpers import PostgresContainer, run_alembic

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def manifiesto_url():
    url = os.getenv("MANIFIESTO_TEST_DATABASE_URL")
    if url:
        run_alembic(url, "upgrade head")
        yield url
    else:
        with PostgresContainer("postgres:18-alpine") as pg:
            url = pg.get_connection_url(driver=None).replace("postgresql://", "postgresql+asyncpg://", 1)
            run_alembic(url, "upgrade head")
            yield url


@pytest.fixture
async def escenario(manifiesto_url):
    engine = create_async_engine(manifiesto_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    # Cada prueba se revierte por completo, sin truncar datos ajenos.
    async with factory() as session:
        async with session.begin():
            tag = uuid4().hex[:10]
            now = datetime.now(UTC)
            usuario = Usuario(nombre="Comprador prueba", correo=f"{tag}@example.com", password_hash="test")
            origen, destino = Ciudad(nombre=f"Origen-{tag}"), Ciudad(nombre=f"Destino-{tag}")
            bus = Bus(placa=tag, capacidad=40)
            conductor = Conductor(nombre="Conductor prueba", documento=tag, licencia=tag)
            session.add_all([usuario, origen, destino, bus, conductor])
            await session.flush()
            ruta = Ruta(id_origen=origen.id_ciudad, id_destino=destino.id_ciudad,
                        distancia_km=100, duracion_estimada_min=60, tarifa_base=10000)
            session.add(ruta)
            await session.flush()
            viajes = [Viaje(id_bus=bus.id_bus, id_conductor=conductor.id_conductor, id_ruta=ruta.id_ruta,
                            fecha_hora_salida=now + timedelta(days=i + 1),
                            fecha_hora_llegada=now + timedelta(days=i + 1, hours=1)) for i in range(3)]
            # Se insertan desordenadas para comprobar la ordenación numérica.
            sillas = [SillaBus(id_bus=bus.id_bus, numero=n) for n in ["10", "2", "1", "04", "A5", "6", "7", "8"]]
            compra = Compra(id_usuario=usuario.id_usuario, total=50000, estado=EstadoCompra.PAGADA)
            pendiente = Compra(id_usuario=usuario.id_usuario, total=20000, estado=EstadoCompra.PENDIENTE_PAGO)
            session.add_all([*viajes, *sillas, compra, pendiente])
            await session.flush()
            pasajeros = [Pasajero(id_compra=compra.id_compra, nombre=f"Pasajero {i}", documento=f"TEST{i}4821") for i in range(6)]
            session.add_all(pasajeros)
            await session.flush()
            tiquetes = [Tiquete(id_compra=compra.id_compra, id_pasajero=pasajeros[i].id_pasajero,
                               id_viaje=viajes[0].id_viaje, id_silla=sillas[i].id_silla,
                               codigo_tiquete=f"{tag}-{i}", precio=10000) for i in range(5)]
            # Misma silla/bus en otro viaje: nunca debe mezclarse en el manifiesto.
            otro = Tiquete(id_compra=compra.id_compra, id_pasajero=pasajeros[5].id_pasajero,
                          id_viaje=viajes[1].id_viaje, id_silla=sillas[0].id_silla,
                          codigo_tiquete=f"{tag}-otro", precio=10000)
            cancelado = Tiquete(id_compra=compra.id_compra, id_pasajero=pasajeros[5].id_pasajero,
                               id_viaje=viajes[0].id_viaje, id_silla=sillas[5].id_silla,
                               codigo_tiquete=f"{tag}-cancelado", precio=10000, estado=EstadoTiquete.CANCELADO)
            # Reserva activa y vencida sin tiquetes. Ninguna pertenece al manifiesto.
            reservas = [ReservaSilla(id_compra=pendiente.id_compra, id_viaje=viajes[0].id_viaje,
                                    id_silla=sillas[i + 6].id_silla, estado=EstadoReserva.ACTIVA,
                                    fecha_hora_reserva=now - timedelta(minutes=20),
                                    fecha_hora_expiracion=now + timedelta(minutes=10 if i == 0 else -10)) for i in range(2)]
            session.add_all([*tiquetes, otro, cancelado, *reservas])
            await session.flush()
            yield session, engine, viajes, tiquetes, reservas
            await session.rollback()
    await engine.dispose()


async def test_cinco_pasajeros_ordenados_sin_cancelados_ni_reservas(escenario):
    session, _, viajes, _, reservas = escenario
    data = await repository.get_manifiesto_viaje(session, viajes[0].id_viaje)
    assert [p.silla for p in data.pasajeros] == ["1", "2", "04", "10", "A5"]
    assert len(data.pasajeros) == 5
    assert len({p.codigo_tiquete for p in data.pasajeros}) == 5
    assert all(p.estado == EstadoTiquete.VENDIDO for p in data.pasajeros)
    assert data.capacidad == 40
    # La capa de datos entrega el original; Juan lo enmascara en el service.
    assert all(p.documento.startswith("TEST") for p in data.pasajeros)
    assert all(r.estado == EstadoReserva.ACTIVA for r in reservas)


async def test_dos_viajes_del_mismo_bus_no_mezclan_pasajeros(escenario):
    session, _, viajes, _, _ = escenario
    primero = await repository.get_manifiesto_viaje(session, viajes[0].id_viaje)
    segundo = await repository.get_manifiesto_viaje(session, viajes[1].id_viaje)
    assert primero.id_bus == segundo.id_bus
    assert len(primero.pasajeros) == 5
    assert len(segundo.pasajeros) == 1
    assert {p.codigo_tiquete for p in primero.pasajeros}.isdisjoint(p.codigo_tiquete for p in segundo.pasajeros)


async def test_viaje_vacio_es_distinto_de_inexistente(escenario):
    session, _, viajes, _, _ = escenario
    vacio = await repository.get_manifiesto_viaje(session, viajes[2].id_viaje)
    assert vacio is not None and vacio.pasajeros == ()
    assert vacio.capacidad == 40
    assert await repository.get_manifiesto_viaje(session, 999999999) is None


async def test_cancelacion_posterior_desaparece_de_la_consulta(escenario):
    session, _, viajes, tiquetes, _ = escenario
    await session.execute(update(Tiquete).where(Tiquete.id_tiquete == tiquetes[0].id_tiquete).values(estado=EstadoTiquete.CANCELADO))
    data = await repository.get_manifiesto_viaje(session, viajes[0].id_viaje)
    assert len(data.pasajeros) == 4
    assert tiquetes[0].codigo_tiquete not in {p.codigo_tiquete for p in data.pasajeros}


async def test_un_select_sin_n_mas_uno_ni_flush_ni_commit(escenario):
    session, engine, viajes, _, _ = escenario
    statements, commits = [], []
    def trace(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)
    def committed(conn):
        commits.append(True)
    event.listen(engine.sync_engine, "before_cursor_execute", trace)
    event.listen(engine.sync_engine, "commit", committed)
    pendiente = Ciudad(nombre="No debe guardarse " + uuid4().hex)
    session.add(pendiente)
    try:
        data = await repository.get_manifiesto_viaje(session, viajes[0].id_viaje)
        # Acceder a TODOS los datos no debe provocar cargas diferidas.
        assert len([p.documento for p in data.pasajeros]) == 5
        assert len(statements) == 1 and statements[0].lstrip().startswith("SELECT")
        assert not commits
        assert pendiente.id_ciudad is None
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", trace)
        event.remove(engine.sync_engine, "commit", committed)
        session.expunge(pendiente)


async def test_datos_vigentes_tras_sustitucion_consistente(escenario):
    session, _, viajes, tiquetes, _ = escenario
    data = await repository.get_manifiesto_viaje(session, viajes[0].id_viaje)
    bus = Bus(placa=uuid4().hex[:10], capacidad=30)
    conductor = Conductor(nombre="Conductora sustituta", documento=uuid4().hex[:12], licencia="TEST-123")
    session.add_all([bus, conductor])
    await session.flush()
    sillas = [SillaBus(id_bus=bus.id_bus, numero=f"B{i}") for i in range(1, 6)]
    session.add_all(sillas)
    await session.flush()
    # Fixture de estado ya reasignado, no implementación de la operación B2.
    await session.execute(update(Viaje).where(Viaje.id_viaje == viajes[0].id_viaje).values(
        id_bus=bus.id_bus, id_conductor=conductor.id_conductor,
        fecha_hora_salida=viajes[0].fecha_hora_salida + timedelta(minutes=10)))
    for tiquete, silla in zip(tiquetes, sillas):
        await session.execute(update(Tiquete).where(Tiquete.id_tiquete == tiquete.id_tiquete).values(id_silla=silla.id_silla))
    nuevo = await repository.get_manifiesto_viaje(session, viajes[0].id_viaje)
    assert nuevo.id_bus != data.id_bus
    assert nuevo.placa_bus == bus.placa and nuevo.capacidad == 30
    assert nuevo.nombre_conductor == "Conductora sustituta"
    assert nuevo.fecha_hora_salida == data.fecha_hora_salida + timedelta(minutes=10)
    assert [p.silla for p in nuevo.pasajeros] == ["B1", "B2", "B3", "B4", "B5"]
