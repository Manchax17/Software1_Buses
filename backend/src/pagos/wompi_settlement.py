"""Conciliación atómica de una transacción verificada del proveedor.

El webhook o la consulta autenticada son solo el disparador: esta capa recibe
valores ya consultados al proveedor y decide el efecto interno bajo bloqueo.
Una referencia puede tener varias transacciones: un rechazo previo no impide
una aprobación posterior. Nunca se emiten tiquetes dos veces ni se devuelve una
silla que ya pertenece a otro pasajero.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from compartido import utils
from compartido.enums import (
    EstadoCompra,
    EstadoReserva,
    EstadoTiquete,
    EstadoViaje,
)
from compartido.exceptions import ConflictError
from despacho.models import SillaBus, Viaje
from pagos import repository
from pagos.service import _emitir_tiquetes
from pagos.wompi_client import Transaction
from pagos.wompi_models import (
    WompiIncidencia,
    WompiIntento,
    WompiObligacionReembolso,
    WompiTransaccion,
)
from ventas.models import Tiquete

# Estados del proveedor -> estado interno persistido. VOIDED se conserva como
# anulación; tratarlo como rechazo perdería la diferencia con un cobro anulado.
_ESTADOS = {
    "PENDING": "PENDIENTE",
    "APPROVED": "APROBADO",
    "DECLINED": "RECHAZADO",
    "ERROR": "ERROR",
    "VOIDED": "ANULADO",
}
_ORDEN = {"PENDIENTE": 0, "ERROR": 1, "RECHAZADO": 1, "ANULADO": 2, "APROBADO": 3}


class ReconciliacionRequerida(ConflictError):
    """La referencia no corresponde a un intento propio; requiere revisión."""


def _avanzar(actual: str, observado: str) -> str:
    return observado if _ORDEN[observado] > _ORDEN[actual] else actual


def _validar(transaction: Transaction) -> str:
    if not isinstance(transaction, Transaction):
        raise ConflictError("Transacción del proveedor no válida")
    estado = _ESTADOS.get(transaction.status)
    if estado is None:
        raise ConflictError("Estado del proveedor no reconocido")
    if (
        type(transaction.amount_in_cents) is not int
        or transaction.amount_in_cents <= 0
        or transaction.currency != "COP"
    ):
        raise ConflictError("Importe o moneda del proveedor no válidos")
    return estado


async def _incidencia(
    session: AsyncSession, intent: WompiIntento, fila: WompiTransaccion, motivo: str
) -> None:
    # Cada incidencia queda ligada al cobro concreto que la motivó.
    session.add(WompiIncidencia(
        id_intento=intent.id_intento, id_transaccion=fila.id_transaccion, motivo=motivo[:255],
    ))


async def _obligacion(
    session: AsyncSession, intent: WompiIntento, fila: WompiTransaccion, monto: int
) -> None:
    existente = await session.scalar(select(WompiObligacionReembolso.id_obligacion).where(
        WompiObligacionReembolso.id_intento == intent.id_intento,
        WompiObligacionReembolso.id_transaccion == fila.id_transaccion,
    ))
    if existente is None:
        session.add(WompiObligacionReembolso(
            id_intento=intent.id_intento, id_transaccion=fila.id_transaccion,
            monto_centavos=monto, estado="PENDIENTE",
        ))


async def _reservas_y_viaje(session: AsyncSession, compra):
    reservas = await repository.get_reservas_compra(session, compra.id_compra, bloquear=True)
    if not reservas:
        return reservas, None
    if len({reserva.id_viaje for reserva in reservas}) != 1:
        return reservas, None
    # Sin bloqueo de `viaje`: compra ya está bloqueada y el alta de compras toma
    # viaje antes que compra; bloquearlo aquí invertiría el orden y arriesgaría
    # un interbloqueo. Se lee el estado confirmado actual.
    viaje = await session.get(Viaje, reservas[0].id_viaje, populate_existing=True)
    return reservas, viaje


async def _emitir(session: AsyncSession, compra, reservas, viaje, intent, ahora) -> bool:
    if compra.estado != EstadoCompra.PENDIENTE_PAGO:
        return False
    if viaje is None or viaje.estado != EstadoViaje.PROGRAMADO or viaje.fecha_hora_salida <= ahora:
        return False
    if len(reservas) != len(compra.pasajeros):
        return False
    if any(
        reserva.estado != EstadoReserva.ACTIVA
        or reserva.fecha_hora_expiracion <= ahora
        for reserva in reservas
    ):
        return False
    sillas = set(await session.scalars(select(SillaBus.id_silla).where(
        SillaBus.id_bus == viaje.id_bus,
        SillaBus.id_silla.in_([reserva.id_silla for reserva in reservas]),
    )))
    if len(sillas) != len(reservas):
        return False
    ya_emitidos = await session.scalar(select(func.count()).select_from(Tiquete).where(
        Tiquete.id_compra == compra.id_compra, Tiquete.estado == EstadoTiquete.VENDIDO,
    ))
    if ya_emitidos:
        return False

    for reserva in reservas:
        reserva.estado = EstadoReserva.CONFIRMADA
    compra.estado = EstadoCompra.PAGADA
    await _emitir_tiquetes(session, compra, reservas, ahora)
    intent.estado_financiero = "APROBADO"
    intent.estado_operativo = "EMITIDO"
    intent.abierto = False
    return True


async def _vencer(session: AsyncSession, compra, reservas, ahora) -> None:
    for reserva in reservas:
        if reserva.estado == EstadoReserva.ACTIVA and reserva.fecha_hora_expiracion <= ahora:
            reserva.estado = EstadoReserva.EXPIRADA
    if compra.estado == EstadoCompra.PENDIENTE_PAGO:
        compra.estado = EstadoCompra.EXPIRADA


async def conciliar(
    session_factory: async_sessionmaker[AsyncSession], transaction: Transaction
) -> str:
    """Aplicar una transacción verificada. Devuelve el resultado interno.

    Debe invocarse después de la consulta HTTP externa, con una sesión nueva.
    """

    estado = _validar(transaction)
    async with session_factory() as session, session.begin():
        intent = await session.scalar(select(WompiIntento).where(
            WompiIntento.referencia == transaction.reference
        ))
        if intent is None:
            raise ReconciliacionRequerida(
                "La referencia no pertenece a un intento registrado; requiere conciliación manual"
            )
        compra = await repository.get_compra_con_reservas(session, intent.id_compra, bloquear=True)
        if compra is None:
            raise ReconciliacionRequerida("La compra del intento ya no existe")
        # Releer el intento bajo bloqueo: evita conciliar dos veces en paralelo.
        # `populate_existing` hace efectiva esa relectura: sin él la identidad ORM
        # conservaría el estado previo al bloqueo y clasificaría mal el cobro.
        intent = await session.scalar(select(WompiIntento).where(
            WompiIntento.id_intento == intent.id_intento
        ).with_for_update().execution_options(populate_existing=True))

        fila = await session.scalar(select(WompiTransaccion).where(
            WompiTransaccion.id_externo == transaction.id
        ).with_for_update())
        if fila is not None:
            if fila.id_intento != intent.id_intento:
                raise ReconciliacionRequerida("El identificador externo pertenece a otro intento")
            # Evento repetido o fuera de orden: solo se conserva el estado más avanzado.
            fila.estado = _avanzar(fila.estado, estado)
            return "REPETIDA"

        fila = WompiTransaccion(
            id_intento=intent.id_intento, id_externo=transaction.id,
            monto_centavos=transaction.amount_in_cents, moneda=transaction.currency,
            estado=estado,
        )
        session.add(fila)
        await session.flush()

        if transaction.amount_in_cents != intent.monto_centavos or transaction.currency != intent.moneda:
            # Dinero cobrado con importe o moneda distintos a los esperados: se
            # conserva la observación, pero no se marca la compra como pagada.
            intent.estado_financiero = "CONCILIACION_MANUAL"
            intent.estado_operativo = "REVISION_MANUAL"
            intent.abierto = False
            await _incidencia(session, intent, fila, "Importe o moneda observados no coinciden con el intento")
            return "REVISION_MANUAL"

        if estado != "APROBADO":
            if estado == "ANULADO" and intent.estado_financiero == "APROBADO":
                await _incidencia(session, intent, fila, "Anulación informada después de una aprobación")
                return "REVISION_MANUAL"
            # Un rechazo individual no cierra el intento: el widget puede reintentar.
            return estado

        ahora = utils.utc_now()
        reservas, viaje = await _reservas_y_viaje(session, compra)
        if intent.estado_financiero == "APROBADO":
            # Cobro aprobado adicional sobre la misma referencia.
            await _obligacion(session, intent, fila, transaction.amount_in_cents)
            await _incidencia(session, intent, fila, "Cobro aprobado adicional sobre la misma referencia")
            return "COBRO_ADICIONAL"

        if await _emitir(session, compra, reservas, viaje, intent, ahora):
            return "EMITIDO"

        await _vencer(session, compra, reservas or [], ahora)
        intent.estado_financiero = "APROBADO"
        intent.estado_operativo = "REVISION_MANUAL"
        intent.abierto = False
        await _obligacion(session, intent, fila, transaction.amount_in_cents)
        await _incidencia(session, intent, fila, "Pago aprobado sin reserva vigente; no se emitieron tiquetes")
        return "REVISION_MANUAL"
