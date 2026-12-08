"""Ciclo de vida de reservas: compra activa única, recuperación y abandono.

Escenarios sobre PostgreSQL aislado y descartable (S15). Cada aserción
comprueba las filas persistidas además del código HTTP.
VENTAS_TEST_DATABASE_URL permite usar una base desechable local sin Docker.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from compartido.enums import EstadoCompra, EstadoReserva, EstadoSilla, EstadoViaje, RolUsuario
from despacho.models import Bus, Ciudad, Conductor, Ruta, SillaBus, Viaje
from pagos.models import Pago, TransaccionPago
from usuarios.models import Usuario
from ventas import repository as ventas_repository
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete
from helpers import PostgresContainer, run_alembic

pytestmark = pytest.mark.integration

MINUTOS_RESERVA = 10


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
        bus, bus2 = Bus(placa=f'A{tag}', capacidad=3), Bus(placa=f'B{tag}', capacidad=2)
        conductor = Conductor(documento=tag, nombre='Conductor', licencia=tag)
        session.add_all([user, otro, origen, destino, bus, bus2, conductor])
        await session.flush()
        ruta = Ruta(id_origen=origen.id_ciudad, id_destino=destino.id_ciudad,
                    distancia_km=10, duracion_estimada_min=60, tarifa_base=Decimal('12000'))
        session.add(ruta)
        await session.flush()
        salida = datetime.now(UTC) + timedelta(days=1)
        viaje = Viaje(id_ruta=ruta.id_ruta, id_bus=bus.id_bus, id_conductor=conductor.id_conductor,
                      fecha_hora_salida=salida, fecha_hora_llegada=salida + timedelta(hours=1),
                      estado=EstadoViaje.PROGRAMADO)
        viaje2 = Viaje(id_ruta=ruta.id_ruta, id_bus=bus2.id_bus, id_conductor=conductor.id_conductor,
                       fecha_hora_salida=salida + timedelta(days=2),
                       fecha_hora_llegada=salida + timedelta(days=2, hours=1),
                       estado=EstadoViaje.PROGRAMADO)
        sillas = [SillaBus(id_bus=bus.id_bus, numero=str(i), estado=EstadoSilla.HABILITADA) for i in range(1, 4)]
        sillas2 = [SillaBus(id_bus=bus2.id_bus, numero=str(i), estado=EstadoSilla.HABILITADA) for i in range(1, 3)]
        session.add_all([viaje, viaje2, *sillas, *sillas2])
        await session.commit()
    yield SimpleNamespace(
        factory=factory, user=user, otro=otro, viaje=viaje, viaje2=viaje2, sillas=sillas, sillas2=sillas2,
        origen=origen.nombre, destino=destino.nombre, salida=salida,
    )
    await engine.dispose()


@pytest.fixture
async def api(escenario, monkeypatch):
    """Cliente HTTP con identidad conmutable y sesión real por petición."""
    from compartido.auth import get_current_user
    from compartido.database import get_session
    from main import app

    async def sesion():
        async with escenario.factory() as session:
            yield session

    identidad = {'user': escenario.user}
    monkeypatch.setitem(app.dependency_overrides, get_session, sesion)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: identidad['user'])
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        yield SimpleNamespace(client=client, como=lambda usuario: identidad.update(user=usuario))


def peticion(viaje, sillas):
    return {'id_viaje': viaje.id_viaje, 'pasajeros': [
        {'nombre': f'Pasajero {i}', 'documento': f'12345{i}', 'id_silla': silla.id_silla}
        for i, silla in enumerate(sillas, start=1)
    ]}


async def comprar(api, viaje, sillas) -> dict:
    respuesta = await api.client.post('/api/compras', json=peticion(viaje, sillas))
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


async def persistido(factory, compra_id):
    """Leer el estado real de las tablas, no sólo la respuesta HTTP."""
    async with factory() as session:
        compra = await session.get(Compra, compra_id)
        reservas = (await session.execute(
            select(ReservaSilla.id_silla, ReservaSilla.estado, ReservaSilla.fecha_hora_expiracion)
            .where(ReservaSilla.id_compra == compra_id).order_by(ReservaSilla.id_reserva)
        )).all()
        return SimpleNamespace(
            estado=compra.estado.value,
            fecha_hora_abandono=compra.fecha_hora_abandono,
            reservas=[(silla, estado.value, expira) for silla, estado, expira in reservas],
        )


async def filas(factory, compra_id):
    """Fotografía de la compra y sus filas hijas, en una sesión independiente."""
    async with factory() as session:
        compra = await session.get(Compra, compra_id)
        pasajeros = (await session.execute(
            select(Pasajero.id_pasajero, Pasajero.nombre, Pasajero.documento)
            .where(Pasajero.id_compra == compra_id).order_by(Pasajero.id_pasajero)
        )).all()
        reservas = (await session.execute(
            select(ReservaSilla.id_reserva, ReservaSilla.id_viaje, ReservaSilla.id_silla,
                   ReservaSilla.estado, ReservaSilla.fecha_hora_reserva,
                   ReservaSilla.fecha_hora_expiracion)
            .where(ReservaSilla.id_compra == compra_id).order_by(ReservaSilla.id_reserva)
        )).all()
        return (
            (compra.id_compra, compra.id_usuario, compra.fecha_hora, compra.total,
             compra.estado, compra.fecha_hora_abandono),
            tuple(pasajeros), tuple(reservas),
        )


async def vencer(factory, compra_id):
    """Vencimiento real de las reservas, sin pasar por el planificador (S14)."""
    ahora = datetime.now(UTC)
    async with factory() as session:
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == compra_id).values(
            fecha_hora_reserva=ahora - timedelta(minutes=MINUTOS_RESERVA + 1),
            fecha_hora_expiracion=ahora - timedelta(minutes=1)))
        await session.commit()


async def contar(escenario):
    """Filas del escenario; la base del módulo comparte otras pruebas."""
    usuarios = [escenario.user.id_usuario, escenario.otro.id_usuario]
    compras = select(Compra.id_compra).where(Compra.id_usuario.in_(usuarios))
    pagos = select(Pago.id_pago).where(Pago.id_compra.in_(compras))
    async with escenario.factory() as session:
        return tuple([await session.scalar(select(func.count()).select_from(modelo).where(filtro))
                      for modelo, filtro in (
                          (Compra, Compra.id_usuario.in_(usuarios)),
                          (Pasajero, Pasajero.id_compra.in_(compras)),
                          (ReservaSilla, ReservaSilla.id_compra.in_(compras)),
                          (Tiquete, Tiquete.id_compra.in_(compras)),
                          (Pago, Pago.id_compra.in_(compras)),
                          (TransaccionPago, TransaccionPago.id_pago.in_(pagos)),
                      )])


def instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor).astimezone(UTC)


async def test_compra_pendiente_expone_c1_sin_extender_la_expiracion(escenario, api):
    compra = await comprar(api, escenario.viaje, escenario.sillas[:2])
    async with escenario.factory() as session:
        antes = (await session.execute(
            select(ReservaSilla.fecha_hora_expiracion).where(ReservaSilla.id_compra == compra['id_compra'])
            .order_by(ReservaSilla.id_reserva)
        )).scalars().all()

    for _ in range(3):
        respuesta = await api.client.get('/api/compras/pendiente')
        assert respuesta.status_code == 200, respuesta.text
        pendiente = respuesta.json()

    assert set(pendiente) == {
        'id_compra', 'id_usuario', 'fecha_hora', 'total', 'estado', 'id_viaje', 'pasajeros', 'reservas',
        'origen', 'destino', 'fecha_hora_salida', 'fecha_hora_expiracion', 'estado_financiero',
        'puede_continuar', 'puede_abandonar', 'motivo_no_abandonable',
    }
    assert (pendiente['id_compra'], pendiente['id_usuario'], pendiente['estado']) == (
        compra['id_compra'], escenario.user.id_usuario, 'PENDIENTE_PAGO')
    assert (pendiente['id_viaje'], pendiente['origen'], pendiente['destino']) == (
        escenario.viaje.id_viaje, escenario.origen, escenario.destino)
    assert instante(pendiente['fecha_hora_salida']) == escenario.salida
    assert pendiente['total'] == '24000.00'
    assert len(pendiente['pasajeros']) == len(pendiente['reservas']) == 2
    assert [r['id_silla'] for r in pendiente['reservas']] == [s.id_silla for s in escenario.sillas[:2]]
    assert instante(pendiente['fecha_hora_expiracion']) == min(antes)
    assert pendiente['estado_financiero'] is None
    assert (pendiente['puede_continuar'], pendiente['puede_abandonar']) == (True, True)
    assert pendiente['motivo_no_abandonable'] is None

    async with escenario.factory() as session:
        despues = (await session.execute(
            select(ReservaSilla.fecha_hora_expiracion).where(ReservaSilla.id_compra == compra['id_compra'])
            .order_by(ReservaSilla.id_reserva)
        )).scalars().all()
    assert despues == antes
    assert await contar(escenario) == (1, 2, 2, 0, 0, 0)


async def test_pendiente_sin_compra_activa_devuelve_null(escenario, api):
    respuesta = await api.client.get('/api/compras/pendiente')
    assert respuesta.status_code == 200, respuesta.text
    assert respuesta.json() is None


async def test_segunda_compra_activa_se_rechaza_en_cualquier_viaje(escenario, api):
    compra = await comprar(api, escenario.viaje, escenario.sillas[:1])
    for viaje, silla in ((escenario.viaje, escenario.sillas[1]), (escenario.viaje2, escenario.sillas2[0])):
        respuesta = await api.client.post('/api/compras', json=peticion(viaje, [silla]))
        assert respuesta.status_code == 409, respuesta.text
        assert respuesta.json()['code'] == 'compra_activa_existente', respuesta.text
        assert str(compra['id_compra']) in respuesta.json()['detail'], respuesta.text
    assert await contar(escenario) == (1, 1, 1, 0, 0, 0)


async def test_abandonar_libera_sillas_y_conserva_la_trazabilidad(escenario, api):
    compra = await comprar(api, escenario.viaje, escenario.sillas[:2])
    respuesta = await api.client.post(f"/api/compras/{compra['id_compra']}/abandonar")
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo['id_compra'] == compra['id_compra']
    assert (cuerpo['estado'], cuerpo['abandonada']) == ('ABANDONADA', True)
    assert sorted(cuerpo['sillas_liberadas']) == sorted(s.id_silla for s in escenario.sillas[:2])
    assert cuerpo['fecha_hora_abandono'] is not None
    assert cuerpo['mensaje']

    guardado = await persistido(escenario.factory, compra['id_compra'])
    assert guardado.estado == 'ABANDONADA'
    assert instante(cuerpo['fecha_hora_abandono']) == guardado.fecha_hora_abandono
    assert [(silla, estado) for silla, estado, _ in guardado.reservas] == [
        (escenario.sillas[0].id_silla, 'LIBERADA'), (escenario.sillas[1].id_silla, 'LIBERADA')]
    # Filas conservadas: compra, pasajeros y reservas siguen existiendo; sin pagos.
    assert await contar(escenario) == (1, 2, 2, 0, 0, 0)

    api.como(escenario.otro)
    ocupada = await api.client.post('/api/compras', json=peticion(escenario.viaje, escenario.sillas[:1]))
    assert ocupada.status_code == 201, ocupada.text
    api.como(escenario.user)
    nueva = await api.client.post('/api/compras', json=peticion(escenario.viaje2, escenario.sillas2[:1]))
    assert nueva.status_code == 201, nueva.text
    assert await contar(escenario) == (3, 4, 4, 0, 0, 0)


async def test_abandono_repetido_es_idempotente(escenario, api):
    compra = await comprar(api, escenario.viaje, escenario.sillas[:1])
    primera = await api.client.post(f"/api/compras/{compra['id_compra']}/abandonar")
    assert primera.status_code == 200, primera.text
    antes = await persistido(escenario.factory, compra['id_compra'])
    assert antes.estado == 'ABANDONADA' and antes.fecha_hora_abandono is not None

    segunda = await api.client.post(f"/api/compras/{compra['id_compra']}/abandonar")
    assert segunda.status_code == 200, segunda.text
    cuerpo = segunda.json()
    assert (cuerpo['estado'], cuerpo['abandonada'], cuerpo['sillas_liberadas']) == ('ABANDONADA', True, [])
    assert instante(cuerpo['fecha_hora_abandono']) == antes.fecha_hora_abandono
    assert await persistido(escenario.factory, compra['id_compra']) == antes
    assert await contar(escenario) == (1, 1, 1, 0, 0, 0)


async def test_abandono_repetido_no_escribe_ni_pierde_filas_ajenas(escenario, api):
    """S6/C2: la repetición idempotente confirma sin escribir.

    Antes la repetición ejecutaba el vencimiento perezoso del usuario —que
    expiraba la otra compra pendiente— y luego descartaba esas escrituras por no
    confirmar: trabajo perdido, sin efecto visible pero con bloqueos retenidos
    hasta el cierre de la sesión. Confirmar a ciegas sería el defecto opuesto.
    """
    abandonada = await comprar(api, escenario.viaje, escenario.sillas[:1])
    primera = await api.client.post(f"/api/compras/{abandonada['id_compra']}/abandonar")
    assert primera.status_code == 200, primera.text
    # Otra compra del mismo usuario, pendiente y con las reservas ya vencidas.
    otra = await comprar(api, escenario.viaje2, escenario.sillas2[:1])
    await vencer(escenario.factory, otra['id_compra'])

    ids = (abandonada['id_compra'], otra['id_compra'])
    antes = {compra_id: await filas(escenario.factory, compra_id) for compra_id in ids}
    inventario = await contar(escenario)

    for _ in range(2):
        repeticion = await api.client.post(f"/api/compras/{abandonada['id_compra']}/abandonar")
        assert repeticion.status_code == 200, repeticion.text
        assert (repeticion.json()['estado'], repeticion.json()['abandonada'],
                repeticion.json()['sillas_liberadas']) == ('ABANDONADA', True, [])

    despues = {compra_id: await filas(escenario.factory, compra_id) for compra_id in ids}
    assert despues == antes
    assert await contar(escenario) == inventario


async def test_abandono_por_vencimiento_persiste_la_expiracion(escenario, api):
    """S14/F2: el abandono de una compra vencida confirma su vencimiento.

    El vencimiento se aplica ya con las filas de la compra bloqueadas —ninguna
    fila ajena— y sobrevive al único punto de confirmación.
    """
    compra = await comprar(api, escenario.viaje, escenario.sillas[:2])
    await vencer(escenario.factory, compra['id_compra'])

    respuesta = await api.client.post(f"/api/compras/{compra['id_compra']}/abandonar")
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert (cuerpo['estado'], cuerpo['abandonada'], cuerpo['sillas_liberadas']) == ('EXPIRADA', False, [])

    guardado = await persistido(escenario.factory, compra['id_compra'])
    assert guardado.estado == 'EXPIRADA'
    assert guardado.fecha_hora_abandono is None
    assert [estado for _, estado, _ in guardado.reservas] == ['EXPIRADA', 'EXPIRADA']
    assert await contar(escenario) == (1, 2, 2, 0, 0, 0)


@pytest.mark.parametrize('ajena', [True, False], ids=['de_otro_usuario', 'inexistente'])
async def test_abandono_sin_propiedad_devuelve_404_sin_cambios(escenario, api, ajena):
    compra = await comprar(api, escenario.viaje, escenario.sillas[:1])
    objetivo = compra['id_compra']
    if ajena:
        api.como(escenario.otro)
    else:
        objetivo = 99999999
    respuesta = await api.client.post(f'/api/compras/{objetivo}/abandonar')
    assert respuesta.status_code == 404, respuesta.text
    assert respuesta.json()['code'] == 'no_encontrado'
    guardado = await persistido(escenario.factory, compra['id_compra'])
    assert guardado.estado == 'PENDIENTE_PAGO' and guardado.fecha_hora_abandono is None
    assert [estado for _, estado, _ in guardado.reservas] == ['ACTIVA']


async def test_abandono_de_compra_pagada_es_rechazado(escenario, api):
    compra = await comprar(api, escenario.viaje, escenario.sillas[:1])
    pago = await api.client.post('/api/pagos/simulado', json={
        'id_compra': compra['id_compra'], 'metodo': 'TARJETA',
        'tarjeta': {'token_tarjeta': 'tok_lifecycle', 'ultimos4': '4242', 'franquicia': 'VISA'},
    })
    assert pago.status_code == 201, pago.text
    assert pago.json()['estado'] == 'APROBADO'

    respuesta = await api.client.post(f"/api/compras/{compra['id_compra']}/abandonar")
    assert respuesta.status_code == 409, respuesta.text
    assert respuesta.json()['code'] == 'abandono_no_seguro', respuesta.text
    guardado = await persistido(escenario.factory, compra['id_compra'])
    assert guardado.estado == 'PAGADA' and guardado.fecha_hora_abandono is None
    assert [estado for _, estado, _ in guardado.reservas] == ['CONFIRMADA']
    assert await contar(escenario) == (1, 1, 1, 1, 1, 1)


async def test_reserva_vencida_no_bloquea_ni_impide_abandonar_por_vencimiento(escenario, api):
    compra = await comprar(api, escenario.viaje, escenario.sillas[:1])
    async with escenario.factory() as session:
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == compra['id_compra']).values(
            fecha_hora_reserva=datetime.now(UTC) - timedelta(minutes=MINUTOS_RESERVA + 1),
            fecha_hora_expiracion=datetime.now(UTC) - timedelta(minutes=1)))
        await session.commit()

    # S14: la operación crítica valida la expiración real, no el estado del planificador.
    nueva = await api.client.post('/api/compras', json=peticion(escenario.viaje2, escenario.sillas2[:1]))
    assert nueva.status_code == 201, nueva.text
    vencida = await persistido(escenario.factory, compra['id_compra'])
    assert vencida.estado == 'EXPIRADA'
    assert [estado for _, estado, _ in vencida.reservas] == ['EXPIRADA']

    pendiente = await api.client.get('/api/compras/pendiente')
    assert pendiente.status_code == 200, pendiente.text
    assert pendiente.json()['id_compra'] == nueva.json()['id_compra']

    # S7 Caso B: una compra ya terminal no libera nada; el abandono es un no-op 200.
    terminal = await api.client.post(f"/api/compras/{compra['id_compra']}/abandonar")
    assert terminal.status_code == 200, terminal.text
    assert terminal.json()['estado'] == 'EXPIRADA' and terminal.json()['abandonada'] is False
    assert terminal.json()['sillas_liberadas'] == []
    assert (await persistido(escenario.factory, compra['id_compra'])).estado == 'EXPIRADA'


async def test_reserva_que_vence_durante_la_espera_no_bloquea_la_compra_nueva(
        escenario, api, monkeypatch):
    """R3-001/R4-001: la compra activa se decide con la hora real, no con el corte.

    El vencimiento perezoso se retrasa para simular la espera de bloqueos: la reserva
    vence después de ese corte pero antes de la comprobación de compra activa, así que
    la compra nueva debe permitirse en lugar de responder 409.
    """
    compra = await comprar(api, escenario.viaje, escenario.sillas[:1])
    async with escenario.factory() as session:
        await session.execute(update(ReservaSilla)
                              .where(ReservaSilla.id_compra == compra['id_compra'])
                              .values(fecha_hora_expiracion=datetime.now(UTC)
                                      + timedelta(milliseconds=150)))
        await session.commit()

    original = ventas_repository.expirar_reservas_vencidas

    async def con_espera(session, viaje_id, now, **kwargs):
        resultado = await original(session, viaje_id, now, **kwargs)
        await asyncio.sleep(0.4)
        return resultado

    monkeypatch.setattr(ventas_repository, 'expirar_reservas_vencidas', con_espera)
    nueva = await api.client.post('/api/compras', json=peticion(escenario.viaje2, escenario.sillas2[:1]))
    assert nueva.status_code == 201, nueva.text

    pendiente = await api.client.get('/api/compras/pendiente')
    assert pendiente.status_code == 200, pendiente.text
    assert pendiente.json()['id_compra'] == nueva.json()['id_compra']
    async with escenario.factory() as session:
        activas = (await session.execute(
            select(func.count()).select_from(Compra).where(
                Compra.id_usuario == escenario.user.id_usuario,
                Compra.estado == EstadoCompra.PENDIENTE_PAGO)
        )).scalar_one()
    assert activas == 1


@pytest.mark.parametrize(('estado', 'reserva'), [
    ('PAGADA', 'CONFIRMADA'), ('EXPIRADA', 'EXPIRADA'), ('RECHAZADA', 'LIBERADA'),
])
async def test_compras_historicas_no_bloquean_una_compra_nueva(escenario, api, estado, reserva):
    historica = await comprar(api, escenario.viaje, escenario.sillas[:1])
    async with escenario.factory() as session:
        await session.execute(update(Compra).where(Compra.id_compra == historica['id_compra'])
                              .values(estado=EstadoCompra[estado]))
        await session.execute(update(ReservaSilla).where(ReservaSilla.id_compra == historica['id_compra'])
                              .values(estado=EstadoReserva[reserva]))
        await session.commit()

    nueva = await api.client.post('/api/compras', json=peticion(escenario.viaje, escenario.sillas[1:2]))
    assert nueva.status_code == 201, nueva.text
    assert (await persistido(escenario.factory, historica['id_compra'])).estado == estado
    assert (await persistido(escenario.factory, nueva.json()['id_compra'])).estado == 'PENDIENTE_PAGO'
    assert await contar(escenario) == (2, 2, 2, 0, 0, 0)
