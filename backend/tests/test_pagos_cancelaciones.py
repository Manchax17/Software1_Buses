"""Pruebas unitarias de las reglas de pagos y cancelaciones.

No requieren PostgreSQL: sustituyen el repositorio y usan una sesión falsa
para comprobar las transiciones de estado y los cálculos de negocio.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cancelaciones.models import Cancelacion
from cancelaciones import service as cancelaciones_service
from compartido.enums import (
    EstadoCancelacion,
    EstadoCompra,
    EstadoPago,
    EstadoReserva,
    EstadoTiquete,
    EstadoTransaccion,
    MetodoPago,
    RolUsuario,
    TipoTransaccion,
)
from compartido.exceptions import ConflictError
from despacho.models import Viaje
from pagos import repository as pagos_repository
from pagos import service as pagos_service
from pagos.models import Pago, TransaccionPago
from pagos.schemas import PagoSimuladoRequest, TarjetaInput
from usuarios.models import Usuario
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete


class FakeSession:
    """Sesión mínima para las transiciones que no necesitan SQL real."""

    def __init__(self) -> None:
        self.added: list[object] = []
        self.commits = 0
        self.rollbacks = 0

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def scalar(self, statement):
        # Existing simulator tests exercise purchases without a Wompi intent.
        return None

    async def flush(self) -> None:
        for obj in self.added:
            if isinstance(obj, Pago) and obj.id_pago is None:
                obj.id_pago = 1

    async def commit(self) -> None:
        self.commits += 1
        for obj in self.added:
            if isinstance(obj, Cancelacion) and obj.id_cancelacion is None:
                obj.id_cancelacion = 99

    async def rollback(self) -> None:
        self.rollbacks += 1


def _usuario() -> Usuario:
    return Usuario(
        id_usuario=1,
        nombre="Cliente",
        correo="cliente@example.com",
        password_hash="hash",
        rol=RolUsuario.CLIENTE,
    )


def _compra(ahora: datetime) -> tuple[Compra, list[ReservaSilla]]:
    compra = Compra(
        id_compra=10,
        id_usuario=1,
        fecha_hora=ahora,
        total=Decimal("200.00"),
        estado=EstadoCompra.PENDIENTE_PAGO,
    )
    compra.pasajeros = [
        Pasajero(id_pasajero=1, id_compra=10, nombre="Ana", documento="111"),
        Pasajero(id_pasajero=2, id_compra=10, nombre="Luis", documento="222"),
    ]
    reservas = [
        ReservaSilla(
            id_reserva=1,
            id_compra=10,
            id_viaje=5,
            id_silla=7,
            fecha_hora_reserva=ahora,
            fecha_hora_expiracion=ahora + timedelta(minutes=10),
            estado=EstadoReserva.ACTIVA,
        ),
        ReservaSilla(
            id_reserva=2,
            id_compra=10,
            id_viaje=5,
            id_silla=8,
            fecha_hora_reserva=ahora,
            fecha_hora_expiracion=ahora + timedelta(minutes=10),
            estado=EstadoReserva.ACTIVA,
        ),
    ]
    return compra, reservas


def _pago_aprobado() -> Pago:
    ahora = datetime.now(UTC)
    pago = Pago(
        id_pago=1,
        id_compra=10,
        monto=Decimal("200.00"),
        metodo=MetodoPago.TARJETA,
        estado=EstadoPago.APROBADO,
        fecha_hora=ahora,
    )
    pago.transacciones = [
        TransaccionPago(
            id_transaccion=1,
            id_pago=1,
            tipo=TipoTransaccion.PAGO,
            referencia_pasarela="SIM-1",
            monto=Decimal("200.00"),
            estado=EstadoTransaccion.APROBADA,
            mensaje_respuesta="Pago aprobado",
            fecha_hora=ahora,
        )
    ]
    return pago


@pytest.fixture
def pago_request() -> PagoSimuladoRequest:
    return PagoSimuladoRequest(
        id_compra=10,
        metodo=MetodoPago.TARJETA,
        tarjeta=TarjetaInput(
            token_tarjeta="tok_prueba",
            ultimos4="4242",
            franquicia="VISA",
        ),
    )


async def test_pago_aprobado_confirma_reservas_y_emite_tiquetes(
    monkeypatch, pago_request
) -> None:
    ahora = datetime.now(UTC)
    compra, reservas = _compra(ahora)
    session = FakeSession()

    async def get_compra(*args, **kwargs):
        return compra

    async def get_pago(*args, **kwargs):
        return None

    async def get_reservas(*args, **kwargs):
        return reservas

    monkeypatch.setattr(pagos_repository, "get_compra_con_reservas", get_compra)
    monkeypatch.setattr(pagos_repository, "get_pago_por_compra", get_pago)
    monkeypatch.setattr(pagos_repository, "get_reservas_compra", get_reservas)

    resultado = await pagos_service.pagar_simulado(session, _usuario(), pago_request)

    assert resultado.estado == EstadoPago.APROBADO
    assert resultado.referencia_pasarela.startswith("SIM-")
    assert compra.estado == EstadoCompra.PAGADA
    assert {reserva.estado for reserva in reservas} == {EstadoReserva.CONFIRMADA}
    tiquetes = [obj for obj in session.added if isinstance(obj, Tiquete)]
    assert len(tiquetes) == 2
    assert {tiquete.precio for tiquete in tiquetes} == {Decimal("100.00")}
    assert session.commits == 1


async def test_pago_repetido_es_idempotente(monkeypatch, pago_request) -> None:
    ahora = datetime.now(UTC)
    compra, reservas = _compra(ahora)
    compra.estado = EstadoCompra.PAGADA
    pago = _pago_aprobado()
    session = FakeSession()

    async def get_compra(*args, **kwargs):
        return compra

    async def get_pago(*args, **kwargs):
        return pago

    monkeypatch.setattr(pagos_repository, "get_compra_con_reservas", get_compra)
    monkeypatch.setattr(pagos_repository, "get_pago_por_compra", get_pago)

    resultado = await pagos_service.pagar_simulado(session, _usuario(), pago_request)

    assert resultado.id_pago == 1
    assert resultado.referencia_pasarela == "SIM-1"
    assert session.added == []
    assert session.commits == 0


async def test_pago_rechazado_libera_reservas(monkeypatch) -> None:
    ahora = datetime.now(UTC)
    compra, reservas = _compra(ahora)
    session = FakeSession()
    request = PagoSimuladoRequest(
        id_compra=10,
        metodo=MetodoPago.TARJETA,
        tarjeta=TarjetaInput(
            token_tarjeta="tok_RECHAZADO",
            ultimos4="4242",
            franquicia="VISA",
        ),
    )

    async def get_compra(*args, **kwargs):
        return compra

    async def get_pago(*args, **kwargs):
        return None

    async def get_reservas(*args, **kwargs):
        return reservas

    monkeypatch.setattr(pagos_repository, "get_compra_con_reservas", get_compra)
    monkeypatch.setattr(pagos_repository, "get_pago_por_compra", get_pago)
    monkeypatch.setattr(pagos_repository, "get_reservas_compra", get_reservas)

    resultado = await pagos_service.pagar_simulado(session, _usuario(), request)

    assert resultado.estado == EstadoPago.RECHAZADO
    assert compra.estado == EstadoCompra.RECHAZADA
    assert {reserva.estado for reserva in reservas} == {EstadoReserva.LIBERADA}
    assert not [obj for obj in session.added if isinstance(obj, Tiquete)]


async def test_pago_con_reserva_vencida_no_cobra(monkeypatch, pago_request) -> None:
    ahora = datetime.now(UTC)
    compra, reservas = _compra(ahora - timedelta(minutes=20))
    session = FakeSession()

    async def get_compra(*args, **kwargs):
        return compra

    async def get_pago(*args, **kwargs):
        return None

    async def get_reservas(*args, **kwargs):
        return reservas

    monkeypatch.setattr(pagos_repository, "get_compra_con_reservas", get_compra)
    monkeypatch.setattr(pagos_repository, "get_pago_por_compra", get_pago)
    monkeypatch.setattr(pagos_repository, "get_reservas_compra", get_reservas)

    with pytest.raises(ConflictError):
        await pagos_service.pagar_simulado(session, _usuario(), pago_request)

    assert compra.estado == EstadoCompra.EXPIRADA
    assert {reserva.estado for reserva in reservas} == {EstadoReserva.EXPIRADA}
    assert not [obj for obj in session.added if isinstance(obj, Tiquete)]


@pytest.fixture
def cancelacion_escenario():
    ahora = datetime.now(UTC)
    usuario = _usuario()
    compra = Compra(
        id_compra=10,
        id_usuario=usuario.id_usuario,
        fecha_hora=ahora,
        total=Decimal("1000.00"),
        estado=EstadoCompra.PAGADA,
    )
    viaje = Viaje(
        id_viaje=5,
        id_ruta=1,
        id_bus=1,
        id_conductor=1,
        fecha_hora_salida=ahora + timedelta(hours=25),
        fecha_hora_llegada=ahora + timedelta(hours=28),
    )
    tiquete = Tiquete(
        id_tiquete=3,
        codigo_tiquete="T-3",
        id_compra=10,
        id_viaje=5,
        id_pasajero=1,
        id_silla=7,
        precio=Decimal("1000.00"),
        estado=EstadoTiquete.VENDIDO,
        emitido_en=ahora,
    )
    reserva = ReservaSilla(
        id_reserva=1,
        id_compra=10,
        id_viaje=5,
        id_silla=7,
        fecha_hora_reserva=ahora,
        fecha_hora_expiracion=ahora + timedelta(minutes=10),
        estado=EstadoReserva.CONFIRMADA,
    )
    pago = _pago_aprobado()
    session = FakeSession()
    return usuario, compra, viaje, tiquete, reserva, pago, session


async def test_cancelacion_aplica_90_y_libera_silla(monkeypatch, cancelacion_escenario):
    usuario, compra, viaje, tiquete, reserva, pago, session = cancelacion_escenario

    async def get_tiquete(*args, **kwargs):
        return tiquete, viaje, compra

    async def get_cancelacion(*args, **kwargs):
        return None

    async def get_reserva(*args, **kwargs):
        return reserva

    async def get_pago(*args, **kwargs):
        return pago

    monkeypatch.setattr(cancelaciones_service.repository, "get_tiquete", get_tiquete)
    monkeypatch.setattr(cancelaciones_service.repository, "get_cancelacion", get_cancelacion)
    monkeypatch.setattr(cancelaciones_service.repository, "get_reserva_confirmada", get_reserva)
    monkeypatch.setattr(cancelaciones_service.repository, "get_pago_compra", get_pago)

    resultado = await cancelaciones_service.cancelar(session, 3, usuario)

    assert resultado.porcentaje_reembolso == Decimal("90.00")
    assert resultado.monto_reembolso == Decimal("900.00")
    assert tiquete.estado == EstadoTiquete.CANCELADO
    assert reserva.estado == EstadoReserva.LIBERADA
    cancelacion = next(obj for obj in session.added if isinstance(obj, Cancelacion))
    assert cancelacion.estado == EstadoCancelacion.PROCESADA
    reembolso = next(
        obj
        for obj in session.added
        if isinstance(obj, TransaccionPago)
        and obj.tipo == TipoTransaccion.REEMBOLSO
    )
    assert reembolso.monto == Decimal("900.00")
    assert session.commits == 1


async def test_cancelacion_menos_de_dos_horas_no_genera_reembolso(
    monkeypatch, cancelacion_escenario
):
    usuario, compra, viaje, tiquete, reserva, pago, session = cancelacion_escenario
    viaje.fecha_hora_salida = datetime.now(UTC) + timedelta(hours=1)

    async def get_tiquete(*args, **kwargs):
        return tiquete, viaje, compra

    async def get_cancelacion(*args, **kwargs):
        return None

    async def get_reserva(*args, **kwargs):
        return reserva

    async def get_pago(*args, **kwargs):
        return pago

    monkeypatch.setattr(cancelaciones_service.repository, "get_tiquete", get_tiquete)
    monkeypatch.setattr(cancelaciones_service.repository, "get_cancelacion", get_cancelacion)
    monkeypatch.setattr(cancelaciones_service.repository, "get_reserva_confirmada", get_reserva)
    monkeypatch.setattr(cancelaciones_service.repository, "get_pago_compra", get_pago)

    resultado = await cancelaciones_service.cancelar(session, 3, usuario)

    assert resultado.porcentaje_reembolso == Decimal("0.00")
    assert resultado.monto_reembolso == Decimal("0.00")
    assert not [
        obj for obj in session.added if isinstance(obj, TransaccionPago)
    ]
