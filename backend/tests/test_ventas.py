"""Ventas sobre PostgreSQL real: atomicidad, concurrencia y privacidad.

VENTAS_TEST_DATABASE_URL permite usar una base desechable local sin Docker.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from compartido.enums import EstadoCompra, EstadoReserva, EstadoSilla, EstadoTiquete, EstadoViaje, RolUsuario
from compartido.exceptions import ConflictError, NotFoundError, PermissionError
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from usuarios.models import Usuario
from ventas import service
from ventas.models import Compra, ReservaSilla, Tiquete
from ventas.schemas import CompraCreate
from helpers import PostgresContainer, run_alembic

pytestmark = pytest.mark.integration


@pytest.fixture(scope='module')
def ventas_url():
    url = os.getenv('VENTAS_TEST_DATABASE_URL')
    if url:
        run_alembic(url, 'upgrade head')
        yield url
    else:
        with PostgresContainer('postgres:18-alpine') as postgres:
            url = postgres.get_connection_url(driver=None).replace('postgresql://', 'postgresql+asyncpg://', 1)
            run_alembic(url, 'upgrade head')
            yield url


@pytest.fixture
async def escenario(ventas_url):
    engine = create_async_engine(ventas_url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    tag = uuid4().hex[:10]
    async with factory() as session:
        user = Usuario(nombre='Cliente', correo=f'{tag}@example.com', password_hash='hash', rol=RolUsuario.CLIENTE)
        otro = Usuario(nombre='Otro', correo=f'otro{tag}@example.com', password_hash='hash', rol=RolUsuario.CLIENTE)
        origen, destino = Ciudad(nombre=f'O{tag}'), Ciudad(nombre=f'D{tag}')
        bus = Bus(placa=tag, capacidad=3)
        conductor = Conductor(documento=tag, nombre='Conductor', licencia=tag)
        session.add_all([user, otro, origen, destino, bus, conductor])
        await session.flush()
        ruta = Ruta(id_origen=origen.id_ciudad, id_destino=destino.id_ciudad,
                    distancia_km=10, duracion_estimada_min=60, tarifa_base=Decimal('12000'))
        session.add(ruta)
        await session.flush()
        viaje = Viaje(id_ruta=ruta.id_ruta, id_bus=bus.id_bus, id_conductor=conductor.id_conductor,
                      fecha_hora_salida=datetime.now(UTC) + timedelta(days=1),
                      fecha_hora_llegada=datetime.now(UTC) + timedelta(days=1, hours=1),
                      estado=EstadoViaje.PROGRAMADO)
        sillas = [SillaBus(id_bus=bus.id_bus, numero=str(i), estado=EstadoSilla.HABILITADA) for i in range(1, 4)]
        session.add_all([viaje, *sillas])
        await session.commit()
    yield factory, user, otro, viaje, sillas
    await engine.dispose()


def solicitud(viaje, sillas):
    return CompraCreate(id_viaje=viaje.id_viaje, pasajeros=[
        {'nombre': f'Pasajero {i}', 'documento': f'12345{i}', 'id_silla': silla.id_silla}
        for i, silla in enumerate(sillas)
    ])


async def test_reserva_multiple_expira_y_se_puede_reservar_de_nuevo(escenario):
    factory, user, otro, viaje, sillas = escenario
    async with factory() as session:
        compra = await service.crear_compra(session, user, solicitud(viaje, sillas[:2]))
        assert compra.total == Decimal('24000')
        assert len(compra.pasajeros) == len(compra.reservas) == 2
        assert all(r.fecha_hora_expiracion - compra.fecha_hora == timedelta(minutes=10) for r in compra.reservas)
        mapa = await service.consultar_disponibilidad(session, viaje.id_viaje)
        assert [s.estado for s in mapa] == ['RESERVADA', 'RESERVADA', 'LIBRE']
        assert (await service.obtener_reserva(session, compra.reservas[0].id_reserva, user)).id_silla == sillas[0].id_silla
        with pytest.raises(PermissionError):
            await service.obtener_compra(session, compra.id_compra, otro)
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == compra.id_compra).values(
            fecha_hora_reserva=datetime.now(UTC) - timedelta(minutes=11),
            fecha_hora_expiracion=datetime.now(UTC) - timedelta(minutes=1)))
        await session.commit()
        assert await service.expire_reservations(session) == 2
        assert await service.expire_reservations(session) == 0
        assert (await service.obtener_compra(session, compra.id_compra, user)).estado == EstadoCompra.EXPIRADA
        nueva = await service.crear_compra(session, otro, solicitud(viaje, sillas[:2]))
        assert nueva.id_compra != compra.id_compra


async def test_dos_sesiones_no_reservan_la_misma_silla(escenario):
    factory, user, otro, viaje, sillas = escenario
    async def reservar(cliente):
        async with factory() as session:
            try:
                return await service.crear_compra(session, cliente, solicitud(viaje, sillas[:1]))
            except ConflictError as exc:
                return exc
    results = await asyncio.gather(reservar(user), reservar(otro))
    assert sum(isinstance(r, ConflictError) for r in results) == 1
    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(ReservaSilla).where(
            ReservaSilla.id_viaje == viaje.id_viaje, ReservaSilla.estado == EstadoReserva.ACTIVA)) == 1


async def test_http_rechaza_reserva_si_el_viaje_sale_durante_la_espera(escenario, monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from compartido.auth import get_current_user
    from compartido.database import get_session
    from main import app

    factory, user, otro, viaje, sillas = escenario
    ahora = viaje.fecha_hora_salida - timedelta(seconds=1)

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return ahora

    pid_solicitud = asyncio.get_running_loop().create_future()

    async def sesion():
        async with factory() as session:
            pid_solicitud.set_result(await session.scalar(select(func.pg_backend_pid())))
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, sesion)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: otro)
    async with factory() as bloqueadora:
        compra = await service.crear_compra(bloqueadora, user, solicitud(viaje, sillas[:1]))
        await bloqueadora.execute(select(Compra.id_compra).where(
            Compra.id_compra == compra.id_compra).with_for_update())
        pid_bloqueadora = await bloqueadora.scalar(select(func.pg_backend_pid()))
        monkeypatch.setattr(service, 'datetime', Reloj)

        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            async with asyncio.TaskGroup() as tareas:
                peticion = tareas.create_task(client.post('/api/compras', json=solicitud(viaje, sillas[1:2]).model_dump()))
                try:
                    async with asyncio.timeout(5):
                        pid = await pid_solicitud
                        while pid_bloqueadora not in await bloqueadora.scalar(select(func.pg_blocking_pids(pid))):
                            assert not peticion.done(), 'La solicitud no esperó el bloqueo de la compra vencida'
                            await asyncio.sleep(0.01)
                    ahora = viaje.fecha_hora_salida
                finally:
                    await bloqueadora.rollback()

    respuesta = peticion.result()
    assert respuesta.status_code == 409, respuesta.text
    assert respuesta.json() == {'detail': 'El viaje ya inició', 'code': 'conflicto'}
    async with factory() as session:
        mapa = await service.consultar_disponibilidad(session, viaje.id_viaje)
    assert mapa[1].estado == 'LIBRE'


async def test_rechaza_silla_ocupada_sin_guardar_compra_parcial(escenario):
    factory, user, otro, viaje, sillas = escenario
    async with factory() as session:
        await service.crear_compra(session, user, solicitud(viaje, sillas[:1]))
        with pytest.raises(ConflictError):
            await service.crear_compra(session, otro, solicitud(viaje, sillas[:2]))
        assert await session.scalar(select(func.count()).select_from(Compra).where(Compra.id_usuario == otro.id_usuario)) == 0
        assert [s.estado for s in await service.consultar_disponibilidad(session, viaje.id_viaje)] == ['RESERVADA', 'LIBRE', 'LIBRE']


@pytest.mark.parametrize('caso', ['cancelado', 'salida', 'inhabilitada', 'bus_ajeno', 'inexistente'])
async def test_validaciones(escenario, caso):
    factory, user, _, viaje, sillas = escenario
    async with factory() as session:
        if caso == 'cancelado':
            await session.execute(update(Viaje).where(Viaje.id_viaje == viaje.id_viaje).values(estado=EstadoViaje.CANCELADO))
        elif caso == 'salida':
            await session.execute(update(Viaje).where(Viaje.id_viaje == viaje.id_viaje).values(fecha_hora_salida=datetime.now(UTC) - timedelta(minutes=1)))
        elif caso == 'inhabilitada':
            await session.execute(update(SillaBus).where(SillaBus.id_silla == sillas[0].id_silla).values(estado=EstadoSilla.INHABILITADA))
        elif caso == 'bus_ajeno':
            bus = Bus(placa=uuid4().hex[:10], capacidad=1)
            session.add(bus)
            await session.flush()
            await session.execute(update(SillaBus).where(SillaBus.id_silla == sillas[0].id_silla).values(id_bus=bus.id_bus))
        await session.commit()
        data = solicitud(viaje, sillas[:1])
        if caso == 'inexistente':
            data.id_viaje = 99999999
        with pytest.raises(NotFoundError if caso == 'inexistente' else ConflictError):
            await service.crear_compra(session, user, data)


async def test_tiquetes_propios_y_silla_vendida(escenario):
    factory, user, otro, viaje, sillas = escenario
    async with factory() as session:
        compra = await service.crear_compra(session, user, solicitud(viaje, sillas[:1]))
        await session.execute(update(Compra).where(Compra.id_compra == compra.id_compra).values(estado=EstadoCompra.PAGADA))
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == compra.id_compra).values(estado=EstadoReserva.CONFIRMADA))
        tiquete = Tiquete(codigo_tiquete=str(uuid4()), id_compra=compra.id_compra, id_viaje=viaje.id_viaje,
                          id_pasajero=compra.pasajeros[0].id_pasajero, id_silla=sillas[0].id_silla,
                          precio=12000, estado=EstadoTiquete.VENDIDO)
        session.add(tiquete)
        await session.commit()
        assert [t.id_tiquete for t in await service.mis_tiquetes(session, user)] == [tiquete.id_tiquete]
        assert await service.mis_tiquetes(session, otro) == []
        assert (await service.obtener_tiquete(session, tiquete.id_tiquete, user)).numero_silla == '1'
        with pytest.raises(PermissionError):
            await service.obtener_tiquete(session, tiquete.id_tiquete, otro)
        with pytest.raises(NotFoundError):
            await service.obtener_tiquete(session, 99999999, user)
        assert (await service.consultar_disponibilidad(session, viaje.id_viaje))[0].estado == 'OCUPADA'
        assert await service.expire_reservations(session) == 0
        with pytest.raises(ConflictError):
            await service.crear_compra(session, otro, solicitud(viaje, sillas[:1]))


async def test_http_compras_y_tiquetes_respetan_contratos(escenario):
    from httpx import ASGITransport, AsyncClient
    from compartido.auth import get_current_user
    from compartido.database import get_session
    from main import app

    factory, user, otro, viaje, sillas = escenario
    async def sesion():
        async with factory() as session:
            yield session
    app.dependency_overrides[get_session] = sesion
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            body = solicitud(viaje, sillas[:1]).model_dump()
            created = await client.post('/api/compras', json=body)
            assert created.status_code == 201, created.text
            compra_id = created.json()['id_compra']
            assert (await client.get(f'/api/compras/{compra_id}')).json() == created.json()
            assert (await client.post('/api/compras', json=body)).status_code == 409
            assert (await client.get('/api/mis-tiquetes')).json() == []
            assert (await client.get('/api/compras/99999999')).status_code == 404
            app.dependency_overrides[get_current_user] = lambda: otro
            assert (await client.get(f'/api/compras/{compra_id}')).status_code == 403
            otro.rol = RolUsuario.ADMINISTRADOR
            assert (await client.get(f'/api/compras/{compra_id}')).status_code == 200
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(get_current_user, None)


async def test_expira_en_el_limite_y_preserva_confirmadas(escenario):
    from ventas import repository
    factory, user, _, viaje, sillas = escenario
    async with factory() as session:
        compra = await service.crear_compra(session, user, solicitud(viaje, sillas[:2]))
        limite = compra.reservas[0].fecha_hora_expiracion
        await session.execute(update(ReservaSilla).where(
            ReservaSilla.id_reserva == compra.reservas[1].id_reserva
        ).values(estado=EstadoReserva.CONFIRMADA))
        await session.commit()
        assert await repository.expirar_reservas_vencidas(session, viaje.id_viaje, limite - timedelta(microseconds=1)) == 0
        assert await repository.expirar_reservas_vencidas(session, viaje.id_viaje, limite) == 1
        await session.commit()
        persisted = await repository.get_compra(session, compra.id_compra)
        assert persisted.estado == EstadoCompra.PENDIENTE_PAGO
        assert {r.estado for r in persisted.reservas} == {EstadoReserva.EXPIRADA, EstadoReserva.CONFIRMADA}
        assert await repository.sillas_ocupadas(session, viaje.id_viaje, [s.id_silla for s in sillas], limite) == {sillas[1].id_silla}


async def test_tiquete_cancelado_muestra_reembolso_y_libera_silla(escenario):
    from cancelaciones.models import Cancelacion
    factory, user, _, viaje, sillas = escenario
    async with factory() as session:
        compra = await service.crear_compra(session, user, solicitud(viaje, sillas[:1]))
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == compra.id_compra).values(estado=EstadoReserva.LIBERADA))
        tiquete = Tiquete(codigo_tiquete=str(uuid4()), id_compra=compra.id_compra,
                          id_viaje=viaje.id_viaje, id_pasajero=compra.pasajeros[0].id_pasajero,
                          id_silla=sillas[0].id_silla, precio=12000, estado=EstadoTiquete.CANCELADO)
        session.add(tiquete)
        await session.flush()
        session.add(Cancelacion(id_tiquete=tiquete.id_tiquete, anticipacion_horas=30,
                                porcentaje_reembolso=90, monto_reembolso=10800))
        await session.commit()
        out = await service.obtener_tiquete(session, tiquete.id_tiquete, user)
        assert out.porcentaje_reembolso == 90
        assert out.monto_reembolso == 10800
        assert out.fecha_cancelacion is not None
        assert (await service.consultar_disponibilidad(session, viaje.id_viaje))[0].estado == 'LIBRE'
