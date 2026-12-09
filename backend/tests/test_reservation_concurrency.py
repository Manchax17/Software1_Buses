"""Concurrencia real del ciclo de vida de reservas sobre PostgreSQL (S7, S8, S15).

Cada carrera usa sesiones independientes (una conexión por petición, ``NullPool``)
y sincronización explícita: la operación que va a perder ya está en vuelo, con su
transacción abierta, cuando la ganadora decide. Todas las aserciones se hacen
sobre las filas persistidas — ``compra``, ``reserva_silla``, ``tiquete``, ``pago``
y ``wompi_*`` — y no sólo sobre el código HTTP.

Ningún caso abre la red: el proveedor Wompi se sustituye por el doble local de la
fixture ``wompi`` y la confirmación externa se inyecta como ``Transaction``.
"""

import asyncio
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import event, func, or_, select, update

from compartido.enums import EstadoCompra, EstadoPago, EstadoReserva, MetodoPago, RolUsuario
from helpers import cabecera_de_sesion, sesion_de_prueba
from usuarios.models import Usuario
from despacho.models import Viaje
from pagos import repository as pagos_repository
from pagos import service as pagos
from pagos import wompi_api
from pagos.models import Pago, TransaccionPago
from pagos.wompi_client import Transaction, WompiError
from pagos.wompi_models import (
    WompiIncidencia,
    WompiIntento,
    WompiObligacionReembolso,
    WompiTransaccion,
)
from pagos.wompi_settlement import conciliar
from ventas import repository as ventas_repository
from ventas import service as ventas
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete

# Idiomas compartidos de integración: PostgreSQL 18 aislado, HTTP real y helpers.
from test_trip_availability_postgres import (  # noqa: F401 - fixtures reexportadas
    age_hold,
    api,
    body,
    buy,
    db,
    fleet,
    now,
    pay,
    postgres18,
)

pytestmark = pytest.mark.integration

EVENTOS = "test_events_concurrencia"
INTEGRIDAD = "test_integrity_concurrencia"
PUBLICA = "pub_test_concurrencia"
PRIVADA = "prv_test_concurrencia"
TIMESTAMP = 1_700_000_000
WEBHOOK = "/api/pagos/wompi/webhook"
INICIAR = "/api/pagos/wompi/iniciar"
OCUPADA = "Una o más sillas ya están reservadas u ocupadas"
REFERENCIA_VIVA = (
    "La referencia de pago externa todavía puede cobrarse: las sillas se "
    "conservan hasta la expiración de la reserva"
)

# Inventario de filas que cada aserción consulta; la base es por prueba (``db``).
MODELOS = (
    Compra,
    Pasajero,
    ReservaSilla,
    Tiquete,
    Pago,
    TransaccionPago,
    WompiIntento,
    WompiTransaccion,
    WompiIncidencia,
    WompiObligacionReembolso,
)


# --------------------------------------------------------------------------- #
# Doble local del proveedor (sin red) y eventos firmados.
# --------------------------------------------------------------------------- #
@pytest.fixture
def wompi(monkeypatch, db):
    """Activar Sandbox con respuestas controladas del proveedor.

    ``SessionFactory`` se sustituye por el generador de sesiones de la base
    aislada porque el webhook y la conciliación administrativa abren sus propias
    sesiones fuera de la dependencia HTTP.
    """
    for campo, valor in (
        ("wompi_enabled", True),
        ("wompi_public_key", PUBLICA),
        ("wompi_private_key", PRIVADA),
        ("wompi_integrity_secret", INTEGRIDAD),
        ("wompi_events_secret", EVENTOS),
    ):
        monkeypatch.setattr(wompi_api.settings, campo, valor)
    monkeypatch.setattr(wompi_api, "SessionFactory", db)
    estado = SimpleNamespace(proveedor={}, llamadas=[])

    class Cliente:
        """Sustituto del adaptador: responde lo que la prueba decida."""

        def __init__(self, private_key, timeout=10):
            estado.clave, estado.timeout = private_key, timeout

        async def get_transaction(self, transaction_id):
            estado.llamadas.append(transaction_id)
            valor = estado.proveedor.get(transaction_id)
            if isinstance(valor, BaseException):
                raise valor
            if valor is None:
                raise WompiError("proveedor no disponible")
            return valor

    monkeypatch.setattr(wompi_api, "WompiClient", Cliente)
    return estado


def evento(transaction_id, referencia, monto, *, status="APPROVED"):
    """Cuerpo firmado de un ``transaction.updated`` con checksum válido."""
    propiedades = ("transaction.id", "transaction.status", "transaction.amount_in_cents")
    valores = {"transaction.id": transaction_id, "transaction.status": status,
               "transaction.amount_in_cents": monto}
    firma = hashlib.sha256(
        ("".join(str(valores[p]) for p in propiedades) + str(TIMESTAMP) + EVENTOS).encode()
    ).hexdigest()
    cuerpo = json.dumps({
        "event": "transaction.updated",
        "environment": "test",
        "data": {"transaction": {"id": transaction_id, "reference": referencia,
                                 "status": status, "amount_in_cents": monto}},
        "timestamp": TIMESTAMP,
        "signature": {"properties": list(propiedades), "checksum": firma},
    }).encode()
    return cuerpo, firma


async def webhook(api, cuerpo, firma):
    return await api.post(WEBHOOK, content=cuerpo,
                          headers={"content-type": "application/json", "X-Event-Checksum": firma})


def aprobar(wompi, id_externo, referencia, monto):
    """Respuesta APPROVED controlada del proveedor para un identificador."""
    wompi.proveedor[id_externo] = Transaction(id_externo, referencia, "APPROVED", monto, "COP")


async def iniciar_wompi(api, headers, compra):
    return await api.post(INICIAR, headers=headers, json={"id_compra": compra})


# --------------------------------------------------------------------------- #
# Lectura de filas persistidas.
# --------------------------------------------------------------------------- #
async def instantanea(db):
    """Cuántas filas hay de cada tabla; cada prueba usa su propia base."""
    async with db() as session:
        return {modelo.__tablename__: await session.scalar(
            select(func.count()).select_from(modelo)) for modelo in MODELOS}


async def estado_compra(db, compra_id):
    """Estado real de la compra y de sus reservas, leído de las tablas."""
    async with db() as session:
        compra = await session.get(Compra, compra_id)
        filas = (await session.execute(
            select(ReservaSilla.id_silla, ReservaSilla.estado, ReservaSilla.fecha_hora_expiracion)
            .where(ReservaSilla.id_compra == compra_id).order_by(ReservaSilla.id_reserva)
        )).all()
    return SimpleNamespace(
        estado=compra.estado.value,
        fecha_hora_abandono=compra.fecha_hora_abandono,
        reservas=[(silla, estado.value) for silla, estado, _ in filas],
        sillas=[silla for silla, _, _ in filas],
        estados=sorted({estado.value for _, estado, _ in filas}),
    )


async def compras(db):
    """Todas las compras persistidas, en orden de inserción."""
    async with db() as session:
        filas = (await session.execute(
            select(Compra.id_compra, Compra.estado).order_by(Compra.id_compra)
        )).all()
    return [(fila[0], fila[1].value) for fila in filas]


async def compras_de(db, usuario_id):
    """Compras de un usuario en orden de inserción, con su estado persistido."""
    async with db() as session:
        filas = (await session.execute(
            select(Compra.id_compra, Compra.estado).where(Compra.id_usuario == usuario_id)
            .order_by(Compra.id_compra)
        )).all()
    return [(fila[0], fila[1].value) for fila in filas]


async def compras_activas(db, ahora):
    """Compras activas según C1, calculadas en SQL sobre las tablas: PENDIENTE_PAGO
    con al menos una reserva ACTIVA no vencida."""
    async with db() as session:
        return await session.scalar(
            select(func.count()).select_from(Compra).where(
                Compra.estado == EstadoCompra.PENDIENTE_PAGO,
                select(ReservaSilla.id_reserva).where(
                    ReservaSilla.id_compra == Compra.id_compra,
                    ReservaSilla.estado == EstadoReserva.ACTIVA,
                    ReservaSilla.fecha_hora_expiracion > ahora,
                ).exists(),
            )
        )


async def reservas_vigentes(db):
    """Reservas ACTIVA/CONFIRMADA por silla: ninguna silla puede quedar doble."""
    async with db() as session:
        filas = (await session.execute(
            select(ReservaSilla.id_viaje, ReservaSilla.id_silla, func.count())
            .where(ReservaSilla.estado.in_((EstadoReserva.ACTIVA, EstadoReserva.CONFIRMADA)))
            .group_by(ReservaSilla.id_viaje, ReservaSilla.id_silla)
        )).all()
    return {(viaje, silla): total for viaje, silla, total in filas}


async def usuario_de(db, compra_id):
    async with db() as session:
        return await session.scalar(
            select(Compra.id_usuario).where(Compra.id_compra == compra_id))


async def intento_vivo(db):
    """Intentos que todavía pueden cobrarse (misma condición que F1.5)."""
    async with db() as session:
        return await session.scalar(
            select(func.count()).select_from(WompiIntento).where(
                or_(WompiIntento.abierto.is_(True),
                    WompiIntento.estado_financiero.in_(("PENDIENTE", "APROBADO", "CONCILIACION_MANUAL")))
            )
        )


async def expirar(db):
    """Ejecutar el vencimiento automático contra la base aislada, con su sesión."""
    async with db() as session:
        return await ventas.expire_reservations(session)


# --------------------------------------------------------------------------- #
# Sincronización explícita de las carreras.
# --------------------------------------------------------------------------- #
def retener(monkeypatch, modulo, nombre):
    """Retener la primera llamada a ``modulo.nombre`` hasta que la prueba libere.

    La operación retenida ya está en vuelo (su petición existe) pero todavía no
    escribió en la base, de modo que el orden de la carrera es explícito y no
    depende del planificador de asyncio.
    """
    original = getattr(modulo, nombre)
    entrado, liberar = asyncio.Event(), asyncio.Event()

    async def retenida(*args, **kwargs):
        entrado.set()
        await liberar.wait()
        return await original(*args, **kwargs)

    monkeypatch.setattr(modulo, nombre, retenida)
    return SimpleNamespace(entrado=entrado, liberar=liberar)


def retener_vencimiento(monkeypatch):
    """Retener la pasada global del vencimiento (planificador y ``crear_compra``).

    El abandono ya no ejecuta esa pasada: su vencimiento es per-compra y se
    sincroniza reteniendo ``get_compra_con_reservas`` antes de escribir.
    """
    original = ventas_repository.expirar_reservas_vencidas
    entrado, liberar = asyncio.Event(), asyncio.Event()

    async def retenida(session, viaje_id, ahora, *, usuario_id=None):
        if usuario_id is None:
            entrado.set()
            await liberar.wait()
        return await original(session, viaje_id, ahora, usuario_id=usuario_id)

    monkeypatch.setattr(ventas_repository, "expirar_reservas_vencidas", retenida)
    return SimpleNamespace(entrado=entrado, liberar=liberar)


def observar(motor, condicion):
    """Registrar los PIDs del servidor cuyas sentencias cumplen ``condicion``."""
    pids = set()

    def capturar(conexion, cursor, sentencia, parametros, contexto, muchas):
        if condicion(sentencia, parametros):
            pids.add(conexion.connection.driver_connection.get_server_pid())

    event.listen(motor, "before_cursor_execute", capturar)
    return pids, lambda: event.remove(motor, "before_cursor_execute", capturar)


# --------------------------------------------------------------------------- #
# A. Concurrencia real en PostgreSQL.
# --------------------------------------------------------------------------- #
async def test_compras_historicas_vencidas_cruzadas_no_interbloquean(api, db, fleet, now):
    """S8/F2: dos usuarios con compras vencidas en el viaje del otro no se bloquean.

    ``crear_compra`` tomaba dos conjuntos de filas ``compra`` en orden opuesto: el
    vencimiento de las compras propias del usuario y el de todas las compras del
    viaje destino. Cada usuario bloqueaba su compra vencida —que vive en el viaje
    del otro— y después esperaba la del otro: ciclo real y HTTP 500. Un único
    vencimiento global y ordenado por ``id_compra``, el mismo del planificador,
    elimina el ciclo. Se repite la carrera para no depender de una sola ejecución.
    """
    for iteracion in range(6):
        tag = f"{iteracion}-{uuid4().hex[:8]}"
        async with db() as session, session.begin():
            uno, dos = (
                Usuario(nombre=f"Uno {tag}", correo=f"uno-{tag}@example.test",
                        password_hash="fixture", rol=RolUsuario.CLIENTE),
                Usuario(nombre=f"Dos {tag}", correo=f"dos-{tag}@example.test",
                        password_hash="fixture", rol=RolUsuario.CLIENTE),
            )
            session.add_all([uno, dos])
            await session.flush()
            sesiones = [sesion_de_prueba(uno.id_usuario), sesion_de_prueba(dos.id_usuario)]
            session.add_all(sesiones)
        cabeceras = [cabecera_de_sesion(sesion) for sesion in sesiones]
        viaje_uno = await fleet.trip(now + timedelta(days=3 + 2 * iteracion))
        viaje_dos = await fleet.trip(now + timedelta(days=4 + 2 * iteracion))

        # Compra histórica de cada usuario en el viaje destino del otro, todavía
        # PENDIENTE_PAGO, con sus reservas ACTIVA ya vencidas.
        historicas = []
        for cabecera, viaje, silla in ((cabeceras[0], viaje_dos, fleet.seats[0]),
                                       (cabeceras[1], viaje_uno, fleet.seats[1])):
            historica = body(await buy(api, cabecera, viaje, [silla]), 201)["id_compra"]
            await age_hold(db, historica, now - timedelta(minutes=1))
            historicas.append(historica)

        barrera = asyncio.Barrier(2)

        async def crear(cabecera, viaje, silla):
            await barrera.wait()
            return await buy(api, cabecera, viaje, [silla])

        async with asyncio.timeout(30):
            respuestas = await asyncio.gather(
                crear(cabeceras[0], viaje_uno, fleet.seats[2]),
                crear(cabeceras[1], viaje_dos, fleet.seats[3]))

        assert sorted(respuesta.status_code for respuesta in respuestas) == [201, 201], [
            respuesta.text for respuesta in respuestas]
        assert not any("deadlock detected" in respuesta.text for respuesta in respuestas)
        creadas = [body(respuesta, 201)["id_compra"] for respuesta in respuestas]

        usuarios = [sesion.id_usuario for sesion in sesiones]
        for usuario, historica, creada in zip(usuarios, historicas, creadas, strict=True):
            # Una sola compra activa por usuario y la histórica ya no lo está.
            assert await compras_de(db, usuario) == [
                (historica, "EXPIRADA"), (creada, "PENDIENTE_PAGO")]
            vencida = await estado_compra(db, historica)
            assert (vencida.estado, vencida.estados) == ("EXPIRADA", ["EXPIRADA"])
            nueva = await estado_compra(db, creada)
            assert (nueva.estado, nueva.estados) == ("PENDIENTE_PAGO", ["ACTIVA"])
            assert len(nueva.sillas) == 1


async def test_dos_compras_simultaneas_del_mismo_usuario_persisten_una(api, db, fleet, now):
    """S8/F4: dos altas simultáneas del mismo usuario, con silla y viaje distintos.

    Sin el bloqueo consultivo por usuario, la comprobación previa y la inserción
    dejan dos compras activas; el índice único parcial no lo impediría.
    """
    primero = await fleet.trip()
    segundo = await fleet.trip(now + timedelta(days=4))
    motor = db.kw["bind"].sync_engine
    pids, dejar_de_observar = observar(motor, lambda s, p: "pg_advisory_xact_lock" in s)
    barrera = asyncio.Barrier(2)

    async def intento(viaje, silla):
        await barrera.wait()
        return await buy(api, fleet.buyer, viaje, [silla])

    try:
        async with asyncio.timeout(20):
            respuestas = await asyncio.gather(
                intento(primero, fleet.seats[0]), intento(segundo, fleet.seats[1]))
    finally:
        dejar_de_observar()

    # Dos conexiones distintas entraron realmente a crear_compra a la vez.
    assert len(pids) == 2
    ganadora, perdedora = sorted(respuestas, key=lambda respuesta: respuesta.status_code)
    assert (ganadora.status_code, perdedora.status_code) == (201, 409)
    creada = body(ganadora, 201)
    rechazo = perdedora.json()
    assert rechazo["code"] == "compra_activa_existente"
    assert str(creada["id_compra"]) in rechazo["detail"]

    assert await compras(db) == [(creada["id_compra"], "PENDIENTE_PAGO")]
    guardado = await estado_compra(db, creada["id_compra"])
    assert (guardado.estado, guardado.estados) == ("PENDIENTE_PAGO", ["ACTIVA"])
    # Sólo la silla de la solicitud ganadora quedó reservada; la otra sigue libre.
    assert len(guardado.sillas) == 1
    assert await reservas_vigentes(db) == {(creada["id_viaje"], guardado.sillas[0]): 1}
    inventario = await instantanea(db)
    assert (inventario["compra"], inventario["pasajero"], inventario["reserva_silla"]) == (1, 1, 1)
    assert (inventario["tiquete"], inventario["pago"]) == (0, 0)


async def test_dos_usuarios_simultaneos_sobre_la_misma_silla_reservan_una(api, db, fleet):
    """S8: dos usuarios compiten por la misma silla en conexiones distintas.

    Ambos esperan el bloqueo de ``viaje``; el segundo ya no encuentra la silla
    libre y recibe el conflicto de silla, no el de compra activa.
    """
    viaje = await fleet.trip()
    silla = fleet.seats[0]
    motor = db.kw["bind"].sync_engine
    pids = set()
    disputada = asyncio.Event()

    def capturar(conexion, cursor, sentencia, parametros, contexto, muchas):
        if "FROM viaje" in sentencia and "FOR NO KEY UPDATE" in sentencia:
            pids.add(conexion.connection.driver_connection.get_server_pid())
            if len(pids) == 2:
                disputada.set()

    async with asyncio.timeout(20), asyncio.TaskGroup() as grupo:
        async with db() as puerta, puerta.begin():
            await puerta.execute(
                select(Viaje.id_viaje).where(Viaje.id_viaje == viaje).with_for_update())
            event.listen(motor, "before_cursor_execute", capturar)
            try:
                tareas = [grupo.create_task(buy(api, cabecera, viaje, [silla]))
                          for cabecera in (fleet.buyer, fleet.other)]
                await disputada.wait()
            finally:
                event.remove(motor, "before_cursor_execute", capturar)

    assert len(pids) == 2
    respuestas = [tarea.result() for tarea in tareas]
    ganadora, perdedora = sorted(respuestas, key=lambda respuesta: respuesta.status_code)
    creada = body(ganadora, 201)
    assert perdedora.status_code == 409, perdedora.text
    assert perdedora.json() == {"code": "conflicto", "detail": OCUPADA}

    assert await compras(db) == [(creada["id_compra"], "PENDIENTE_PAGO")]
    assert await reservas_vigentes(db) == {(viaje, silla): 1}
    inventario = await instantanea(db)
    assert (inventario["compra"], inventario["pasajero"], inventario["reserva_silla"]) == (1, 1, 1)


@pytest.mark.parametrize("ganador", ["abandono", "creacion"],
                         ids=["abandono-commitea-primero", "creacion-decide-primero"])
async def test_abandonar_concurrente_con_crear_compra(api, db, fleet, monkeypatch, now, ganador):
    """S6/F4: el abandono y un alta nueva del mismo usuario, sin estado incoherente."""
    viaje_a, viaje_b = await fleet.trip(), await fleet.trip(now + timedelta(days=4))
    compra = body(await buy(api, fleet.buyer, viaje_a, fleet.seats[:1]), 201)["id_compra"]
    baja = f"/api/compras/{compra}/abandonar"

    if ganador == "abandono":
        # El alta ya tomó el bloqueo consultivo del usuario y espera; el abandono
        # no lo necesita (F4.5) y confirma primero.
        freno = retener(monkeypatch, ventas_repository, "get_viaje")
        async with asyncio.timeout(20):
            alta = asyncio.create_task(buy(api, fleet.buyer, viaje_b, fleet.seats[1:2]))
            await freno.entrado.wait()
            abandono = await api.post(baja, headers=fleet.buyer)
            freno.liberar.set()
            creacion = await alta
        assert body(abandono, 200)["estado"] == "ABANDONADA"
        assert creacion.status_code == 201, creacion.text
        nueva = creacion.json()["id_compra"]
    else:
        # El abandono está en vuelo sin decidir; el alta decide primero y es
        # rechazada, así que la compra histórica queda como única fila.
        freno = retener(monkeypatch, ventas, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            pendiente = asyncio.create_task(api.post(baja, headers=fleet.buyer))
            await freno.entrado.wait()
            creacion = await buy(api, fleet.buyer, viaje_b, fleet.seats[1:2])
            freno.liberar.set()
            abandono = await pendiente
        assert creacion.status_code == 409, creacion.text
        assert creacion.json()["code"] == "compra_activa_existente"
        assert str(compra) in creacion.json()["detail"]
        assert body(abandono, 200)["estado"] == "ABANDONADA"

    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("ABANDONADA", ["LIBERADA"])
    assert guardado.fecha_hora_abandono is not None
    vigentes = await reservas_vigentes(db)
    # Ninguna silla queda reservada por dos compras ni por dos reservas.
    assert set(vigentes.values()) <= {1}
    activas = await compras_activas(db, now)
    assert activas <= 1
    if ganador == "abandono":
        assert await compras(db) == [(compra, "ABANDONADA"), (nueva, "PENDIENTE_PAGO")]
        assert vigentes == {(viaje_b, fleet.seats[1]): 1}
        assert activas == 1
    else:
        assert await compras(db) == [(compra, "ABANDONADA")]
        assert vigentes == {}
        assert activas == 0
    assert (await instantanea(db))["tiquete"] == 0


@pytest.mark.parametrize("ganador", ["abandono", "expiracion"],
                         ids=["abandono-commitea-primero", "planificador-decide-primero"])
async def test_abandonar_concurrente_con_la_expiracion_automatica(
        api, db, fleet, monkeypatch, now, ganador):
    """S14: abandono frente al vencimiento automático; un único estado terminal."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:2]), 201)["id_compra"]
    baja = f"/api/compras/{compra}/abandonar"

    if ganador == "abandono":
        # El planificador ya está en vuelo pero no tocó la base; el abandono
        # libera y luego el vencimiento no encuentra nada que expirar.
        freno = retener_vencimiento(monkeypatch)
        async with asyncio.timeout(20):
            planificador = asyncio.create_task(expirar(db))
            await freno.entrado.wait()
            abandono = await api.post(baja, headers=fleet.buyer)
            freno.liberar.set()
            expiradas = await planificador
        assert body(abandono, 200)["estado"] == "ABANDONADA"
        assert expiradas == 0
    else:
        # Las reservas ya vencieron: el abandono está en vuelo y el vencimiento
        # automático decide primero (S14: la vigencia real manda).
        await age_hold(db, compra, now)
        freno = retener(monkeypatch, ventas, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            pendiente = asyncio.create_task(api.post(baja, headers=fleet.buyer))
            await freno.entrado.wait()
            expiradas = await expirar(db)
            freno.liberar.set()
            abandono = await pendiente
        assert expiradas == 2
        # Compra ya terminal: el abandono no libera nada y responde 200.
        assert abandono.status_code == 200, abandono.text
        assert abandono.json()["estado"] == "EXPIRADA"

    guardado = await estado_compra(db, compra)
    # La compra termina en un solo estado terminal y ninguna reserva sigue ACTIVA.
    assert guardado.estado in {"ABANDONADA", "EXPIRADA"}
    assert "ACTIVA" not in guardado.estados
    assert set(guardado.estados) <= {"LIBERADA", "EXPIRADA"}
    if guardado.estado == "ABANDONADA":
        assert guardado.estados == ["LIBERADA"]
    else:
        assert guardado.estados == ["EXPIRADA"]
    assert await reservas_vigentes(db) == {}
    inventario = await instantanea(db)
    assert (inventario["compra"], inventario["reserva_silla"]) == (1, 2)
    assert (inventario["tiquete"], inventario["pago"]) == (0, 0)


@pytest.mark.parametrize("ganador", ["pago", "abandono"],
                         ids=["pago-commitea-primero", "abandono-commitea-primero"])
async def test_abandonar_concurrente_con_el_pago_simulado(api, db, fleet, monkeypatch, ganador):
    """S7 Caso E/G: pago aprobado y abandono no dejan tiquetes ni sillas cruzados."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    baja = f"/api/compras/{compra}/abandonar"

    if ganador == "pago":
        # El abandono espera a leer la compra; el pago bloquea, cobra y confirma.
        freno = retener(monkeypatch, ventas, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            pendiente = asyncio.create_task(api.post(baja, headers=fleet.buyer))
            await freno.entrado.wait()
            pago = await pay(api, fleet.buyer, compra)
            freno.liberar.set()
            abandono = await pendiente
        assert body(pago, 201)["estado"] == "APROBADO"
        assert abandono.status_code == 409, abandono.text
        assert abandono.json()["code"] == "abandono_no_seguro"
        esperado = ("PAGADA", ["CONFIRMADA"])
    else:
        # El cobro todavía no tocó la base; el abandono confirma primero y el pago
        # ya no encuentra la compra pendiente.
        freno = retener(monkeypatch, pagos_repository, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            cobro = asyncio.create_task(pay(api, fleet.buyer, compra))
            await freno.entrado.wait()
            abandono = await api.post(baja, headers=fleet.buyer)
            freno.liberar.set()
            pago = await cobro
        assert body(abandono, 200)["estado"] == "ABANDONADA"
        assert body(pago, 409)["detail"] == "La compra no está pendiente de pago"
        esperado = ("ABANDONADA", ["LIBERADA"])

    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == esperado
    inventario = await instantanea(db)
    pagada = guardado.estado == "PAGADA"
    assert inventario["tiquete"] == (1 if pagada else 0)
    assert inventario["pago"] == (1 if pagada else 0)
    # Nunca una compra abandonada con tiquetes ni una pagada con sillas liberadas.
    assert not (guardado.estado == "ABANDONADA" and inventario["tiquete"])
    assert not (guardado.estado == "PAGADA" and "LIBERADA" in guardado.estados)
    assert await reservas_vigentes(db) == ({(viaje, fleet.seats[0]): 1} if pagada else {})


@pytest.mark.parametrize("ganador", ["intento", "abandono"],
                         ids=["intento-registrado-primero", "abandono-commitea-primero"])
async def test_abandonar_concurrente_con_el_intento_wompi(api, db, fleet, monkeypatch, wompi, ganador):
    """S7 Caso C/D/G: el inicio Wompi y el abandono usan bloqueos compatibles."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    baja = f"/api/compras/{compra}/abandonar"

    if ganador == "intento":
        freno = retener(monkeypatch, ventas, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            pendiente = asyncio.create_task(api.post(baja, headers=fleet.buyer))
            await freno.entrado.wait()
            inicio = await iniciar_wompi(api, fleet.buyer, compra)
            freno.liberar.set()
            abandono = await pendiente
        datos = body(inicio, 201)
        assert abandono.status_code == 409, abandono.text
        assert abandono.json()["code"] == "abandono_no_seguro"
        guardado = await estado_compra(db, compra)
        # El intento vivo conserva la reserva y las sillas retenidas.
        assert (guardado.estado, guardado.estados) == ("PENDIENTE_PAGO", ["ACTIVA"])
        assert guardado.fecha_hora_abandono is None
        async with db() as session:
            filas = (await session.scalars(select(WompiIntento))).all()
        assert [(f.referencia, f.estado_financiero, f.abierto) for f in filas] == [
            (datos["referencia"], "PENDIENTE", True)]
        assert await intento_vivo(db) == 1
        assert await reservas_vigentes(db) == {(viaje, fleet.seats[0]): 1}
        pendiente = body(await api.get("/api/compras/pendiente", headers=fleet.buyer))
        assert pendiente["puede_abandonar"] is False
        assert pendiente["motivo_no_abandonable"] == REFERENCIA_VIVA
    else:
        freno = retener(monkeypatch, pagos_repository, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            inicio = asyncio.create_task(iniciar_wompi(api, fleet.buyer, compra))
            await freno.entrado.wait()
            abandono = await api.post(baja, headers=fleet.buyer)
            freno.liberar.set()
            intento = await inicio
        assert body(abandono, 200)["estado"] == "ABANDONADA"
        assert body(intento, 409)["detail"] == "La compra no está pendiente de pago"
        guardado = await estado_compra(db, compra)
        assert (guardado.estado, guardado.estados) == ("ABANDONADA", ["LIBERADA"])
        # Ningún intento vivo sobrevive a una compra que ya no está pendiente.
        assert (await instantanea(db))["wompi_intento"] == 0
        assert await intento_vivo(db) == 0


@pytest.mark.parametrize("ganador", ["abandono", "conciliacion"],
                         ids=["abandono-en-vuelo", "conciliacion-en-vuelo"])
async def test_abandonar_concurrente_con_la_confirmacion_externa(
        api, db, fleet, monkeypatch, wompi, now, ganador):
    """S7 Caso F/G: una aprobación tardía no emite tiquetes y deja reembolso pendiente.

    F1.5 rechaza liberar mientras exista un intento vivo, así que el estado
    «ABANDONADA + intento» es inalcanzable por la API: el abandono sólo puede
    perder aquí, y la aprobación tardía llega a una compra cuyas reservas ya
    vencieron. Se comprueba que no hay tiquetes, que queda incidencia y que la
    obligación de reembolso no se marca como ejecutada.
    """
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    datos = body(await iniciar_wompi(api, fleet.buyer, compra), 201)
    await age_hold(db, compra, now)
    transaccion = Transaction("41000-71", datos["referencia"], "APPROVED",
                              datos["monto_centavos"], "COP")
    baja = f"/api/compras/{compra}/abandonar"

    if ganador == "abandono":
        # La confirmación está en vuelo sin escribir; el abandono resuelve por
        # vencimiento y luego la aprobación llega tarde.
        freno = retener(monkeypatch, pagos_repository, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            confirmacion = asyncio.create_task(conciliar(db, transaccion))
            await freno.entrado.wait()
            abandono = await api.post(baja, headers=fleet.buyer)
            freno.liberar.set()
            resultado = await confirmacion
    else:
        # El abandono espera antes de escribir; la confirmación decide primero.
        freno = retener(monkeypatch, ventas, "get_compra_con_reservas")
        async with asyncio.timeout(20):
            pendiente = asyncio.create_task(api.post(baja, headers=fleet.buyer))
            await freno.entrado.wait()
            resultado = await conciliar(db, transaccion)
            freno.liberar.set()
            abandono = await pendiente

    assert abandono.status_code == 200, abandono.text
    assert abandono.json()["estado"] == "EXPIRADA"
    assert resultado == "REVISION_MANUAL"
    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("EXPIRADA", ["EXPIRADA"])
    inventario = await instantanea(db)
    assert inventario["tiquete"] == 0
    assert (inventario["wompi_transaccion"], inventario["wompi_incidencia"],
            inventario["wompi_obligacion_reembolso"]) == (1, 1, 1)
    async with db() as session:
        (obligacion,) = (await session.scalars(select(WompiObligacionReembolso))).all()
        # La obligación queda pendiente: ningún reembolso se marca como ejecutado.
        assert (obligacion.monto_centavos, obligacion.estado) == (datos["monto_centavos"], "PENDIENTE")
        intento = await session.scalar(select(WompiIntento))
        assert (intento.estado_financiero, intento.estado_operativo, intento.abierto) == (
            "APROBADO", "REVISION_MANUAL", False)


async def test_expiracion_concurrente_con_la_confirmacion_externa(
        api, db, fleet, monkeypatch, wompi, now):
    """S14/S7 Caso F: el vencimiento automático y la aprobación tardía; sin tiquetes."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    datos = body(await iniciar_wompi(api, fleet.buyer, compra), 201)
    await age_hold(db, compra, now)
    transaccion = Transaction("41000-81", datos["referencia"], "APPROVED",
                              datos["monto_centavos"], "COP")
    freno = retener(monkeypatch, pagos_repository, "get_compra_con_reservas")

    async with asyncio.timeout(20):
        confirmacion = asyncio.create_task(conciliar(db, transaccion))
        await freno.entrado.wait()
        expiradas = await expirar(db)
        freno.liberar.set()
        resultado = await confirmacion

    assert expiradas == 1
    assert resultado == "REVISION_MANUAL"
    # Reintento del mismo cobro: REPETIDA, sin segunda incidencia ni obligación.
    assert await conciliar(db, transaccion) == "REPETIDA"
    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("EXPIRADA", ["EXPIRADA"])
    inventario = await instantanea(db)
    assert inventario["tiquete"] == 0
    assert (inventario["wompi_transaccion"], inventario["wompi_incidencia"],
            inventario["wompi_obligacion_reembolso"]) == (1, 1, 1)
    async with db() as session:
        (obligacion,) = (await session.scalars(select(WompiObligacionReembolso))).all()
        assert (obligacion.monto_centavos, obligacion.estado) == (datos["monto_centavos"], "PENDIENTE")


# --------------------------------------------------------------------------- #
# B. Rutas de negación de Wompi (F1) con respuestas controladas.
# --------------------------------------------------------------------------- #
async def test_abandono_con_intento_wompi_abierto_se_rechaza(api, db, fleet, wompi):
    """F1.5 (Caso C/D): con la referencia externa viva no se liberan las sillas."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    datos = body(await iniciar_wompi(api, fleet.buyer, compra), 201)

    rechazo = await api.post(f"/api/compras/{compra}/abandonar", headers=fleet.buyer)
    assert body(rechazo, 409)["code"] == "abandono_no_seguro"
    assert body(rechazo, 409)["detail"] == REFERENCIA_VIVA

    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("PENDIENTE_PAGO", ["ACTIVA"])
    assert guardado.fecha_hora_abandono is None
    assert await reservas_vigentes(db) == {(viaje, fleet.seats[0]): 1}
    # La silla sigue bloqueada para cualquier otro comprador.
    assert body(await buy(api, fleet.other, viaje, fleet.seats[:1]), 409) == {
        "code": "conflicto", "detail": OCUPADA}

    pendiente = body(await api.get("/api/compras/pendiente", headers=fleet.buyer))
    assert (pendiente["id_compra"], pendiente["estado"], pendiente["estado_financiero"]) == (
        compra, "PENDIENTE_PAGO", "PENDIENTE")
    assert pendiente["puede_abandonar"] is False
    assert pendiente["motivo_no_abandonable"] == REFERENCIA_VIVA
    async with db() as session:
        intento = await session.scalar(select(WompiIntento))
        assert (intento.referencia, intento.abierto, intento.estado_financiero) == (
            datos["referencia"], True, "PENDIENTE")
    inventario = await instantanea(db)
    assert (inventario["compra"], inventario["wompi_intento"], inventario["tiquete"],
            inventario["pago"]) == (1, 1, 0, 0)


async def test_abandono_con_intento_en_conciliacion_manual_se_rechaza(api, db, fleet, wompi):
    """F1.5 (Caso D): un intento cerrado en revisión manual sigue siendo inseguro."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    body(await iniciar_wompi(api, fleet.buyer, compra), 201)
    async with db() as session, session.begin():
        await session.execute(update(WompiIntento).where(WompiIntento.id_compra == compra).values(
            estado_financiero="CONCILIACION_MANUAL", estado_operativo="REVISION_MANUAL",
            abierto=False))

    rechazo = await api.post(f"/api/compras/{compra}/abandonar", headers=fleet.buyer)
    assert body(rechazo, 409)["code"] == "abandono_no_seguro"
    assert body(rechazo, 409)["detail"] == REFERENCIA_VIVA
    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("PENDIENTE_PAGO", ["ACTIVA"])
    assert await reservas_vigentes(db) == {(viaje, fleet.seats[0]): 1}
    pendiente = body(await api.get("/api/compras/pendiente", headers=fleet.buyer))
    assert (pendiente["puede_abandonar"], pendiente["estado_financiero"]) == (False, "CONCILIACION_MANUAL")
    assert pendiente["motivo_no_abandonable"] == REFERENCIA_VIVA
    assert (await instantanea(db))["wompi_intento"] == 1


async def test_webhook_duplicado_tras_el_abandono_no_duplica_incidencia_ni_reembolso(
        api, db, fleet, wompi, now):
    """S7 Caso F: abandono por vencimiento y webhook repetido; una sola obligación."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    datos = body(await iniciar_wompi(api, fleet.buyer, compra), 201)
    await age_hold(db, compra, now)
    terminal = await api.post(f"/api/compras/{compra}/abandonar", headers=fleet.buyer)
    assert body(terminal, 200)["estado"] == "EXPIRADA"

    aprobar(wompi, "41000-91", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-91", datos["referencia"], datos["monto_centavos"])
    for _ in range(2):
        assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    repetida = Transaction("41000-91", datos["referencia"], "APPROVED",
                           datos["monto_centavos"], "COP")
    assert await conciliar(db, repetida) == "REPETIDA"

    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("EXPIRADA", ["EXPIRADA"])
    inventario = await instantanea(db)
    assert inventario["tiquete"] == 0
    assert (inventario["wompi_transaccion"], inventario["wompi_incidencia"],
            inventario["wompi_obligacion_reembolso"]) == (1, 1, 1)
    async with db() as session:
        (obligacion,) = (await session.scalars(select(WompiObligacionReembolso))).all()
        assert (obligacion.monto_centavos, obligacion.estado) == (datos["monto_centavos"], "PENDIENTE")


async def test_webhook_duplicado_no_duplica_tiquetes_y_el_abandono_se_rechaza(
        api, db, fleet, wompi):
    """S7 Caso E y G: evento repetido y conciliación repetida emiten una sola vez."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    datos = body(await iniciar_wompi(api, fleet.buyer, compra), 201)
    aprobar(wompi, "41000-92", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-92", datos["referencia"], datos["monto_centavos"])
    for _ in range(2):
        assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    repetida = Transaction("41000-92", datos["referencia"], "APPROVED",
                           datos["monto_centavos"], "COP")
    assert await conciliar(db, repetida) == "REPETIDA"

    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("PAGADA", ["CONFIRMADA"])
    inventario = await instantanea(db)
    assert (inventario["tiquete"], inventario["wompi_transaccion"], inventario["wompi_incidencia"],
            inventario["wompi_obligacion_reembolso"]) == (1, 1, 0, 0)
    rechazo = await api.post(f"/api/compras/{compra}/abandonar", headers=fleet.buyer)
    assert body(rechazo, 409) == {
        "code": "abandono_no_seguro",
        "detail": "La compra ya fue pagada. Usa la cancelación de tiquetes",
    }
    assert await reservas_vigentes(db) == {(viaje, fleet.seats[0]): 1}


async def test_abandono_con_pago_pendiente_se_rechaza(api, db, fleet):
    """F1.6: un pago simulado en curso impide liberar las sillas."""
    viaje = await fleet.trip()
    compra = body(await buy(api, fleet.buyer, viaje, fleet.seats[:1]), 201)["id_compra"]
    async with db() as session, session.begin():
        session.add(Pago(id_compra=compra, monto=Decimal("42750.35"), metodo=MetodoPago.TARJETA,
                         estado=EstadoPago.PENDIENTE))

    rechazo = await api.post(f"/api/compras/{compra}/abandonar", headers=fleet.buyer)
    assert body(rechazo, 409) == {"code": "abandono_no_seguro", "detail": "Hay un pago en curso"}
    guardado = await estado_compra(db, compra)
    assert (guardado.estado, guardado.estados) == ("PENDIENTE_PAGO", ["ACTIVA"])
    assert guardado.fecha_hora_abandono is None
    pendiente = body(await api.get("/api/compras/pendiente", headers=fleet.buyer))
    assert (pendiente["puede_abandonar"], pendiente["estado_financiero"],
            pendiente["motivo_no_abandonable"]) == (False, "PENDIENTE", "Hay un pago en curso")
    # El historial financiero se conserva intacto: no se borran filas.
    inventario = await instantanea(db)
    assert (inventario["compra"], inventario["pago"], inventario["tiquete"]) == (1, 1, 0)
