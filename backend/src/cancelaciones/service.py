"""Reglas de negocio de cancelaciones.

Responsable: Jefferson.
"""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones import repository
from cancelaciones.models import Cancelacion
from cancelaciones.schemas import CancelacionOut, CotizacionOut
from compartido.enums import (
    EstadoCancelacion,
    EstadoReserva,
    EstadoTiquete,
    EstadoTransaccion,
    RolUsuario,
    TipoTransaccion,
)
from compartido.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionError,
)
from compartido.utils import utc_now
from despacho.models import Viaje
from pagos.models import TransaccionPago
from pagos.wompi_models import WompiIntento, WompiObligacionReembolso, WompiTransaccion
from usuarios.models import Usuario
from ventas.models import Compra, Tiquete

CENTAVOS = Decimal("0.01")
MICROSEGUNDOS_POR_HORA = 3_600_000_000
LIMITE_24_HORAS = 24 * MICROSEGUNDOS_POR_HORA
LIMITE_2_HORAS = 2 * MICROSEGUNDOS_POR_HORA


def _referencia_reembolso() -> str:
    return f"REF-{uuid4().hex[:24].upper()}"


async def _registrar_obligacion_wompi(
    session: AsyncSession, compra: Compra, monto: Decimal
) -> bool:
    """Registrar la devolución pendiente de una compra cobrada por Wompi.

    Devuelve ``True`` cuando la compra tiene un intento Wompi: en ese caso no
    existe un pago simulado y nunca se registra un reembolso ficticio. La
    obligación queda ``PENDIENTE`` porque el dinero no ha sido devuelto.
    """

    intento = await session.scalar(
        select(WompiIntento)
        .where(WompiIntento.id_compra == compra.id_compra)
        .order_by(WompiIntento.id_intento.desc())
        .limit(1)
    )
    if intento is None:
        return False
    centavos = int((monto * 100).to_integral_value())
    aprobado = (
        intento.estado_financiero == "APROBADO"
        or intento.estado_operativo == "EMITIDO"
    )
    if centavos <= 0 or not aprobado:
        return True
    id_transaccion = await session.scalar(
        select(WompiTransaccion.id_transaccion)
        .where(
            WompiTransaccion.id_intento == intento.id_intento,
            WompiTransaccion.estado == "APROBADO",
        )
        .order_by(WompiTransaccion.id_transaccion)
        .limit(1)
    )
    if id_transaccion is None:
        return True
    session.add(
        WompiObligacionReembolso(
            id_intento=intento.id_intento,
            id_transaccion=id_transaccion,
            monto_centavos=centavos,
            estado="PENDIENTE",
        )
    )
    return True


def calcular_reembolso(
    precio: Decimal, salida: datetime, ahora: datetime
) -> tuple[Decimal, Decimal, Decimal]:
    """Aplicar los umbrales de reembolso y redondear el monto a centavos.

    La franja del 50 % empieza exactamente a las 2 horas y termina incluido
    el límite de 24 horas. Cualquier anticipación menor a 2 horas, o un viaje
    que ya inició, no genera reembolso.
    """

    delta = salida - ahora
    total_microsegundos = (
        (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds
    )

    if total_microsegundos <= 0:
        return Decimal("0.00"), Decimal("0.00"), Decimal("0.00")

    if total_microsegundos > LIMITE_24_HORAS:
        porcentaje = Decimal("90.00")
    elif total_microsegundos >= LIMITE_2_HORAS:
        porcentaje = Decimal("50.00")
    else:
        porcentaje = Decimal("0.00")

    horas = (
        Decimal(total_microsegundos) / MICROSEGUNDOS_POR_HORA
    ).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    monto = (precio * porcentaje / Decimal("100")).quantize(
        CENTAVOS, rounding=ROUND_HALF_UP
    )
    return horas, porcentaje, monto


async def _cargar_tiquete(
    session: AsyncSession,
    tiquete_id: int,
    user: Usuario,
    *,
    bloquear: bool,
) -> tuple[Tiquete, Viaje, Compra]:
    row = await repository.get_tiquete(session, tiquete_id, bloquear=bloquear)
    if row is None:
        raise NotFoundError("Tiquete no encontrado")

    tiquete, viaje, compra = row
    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No tienes permiso para cancelar este tiquete")

    if tiquete.estado != EstadoTiquete.VENDIDO:
        raise ConflictError("El tiquete no está vigente para cancelación")

    if await repository.get_cancelacion(session, tiquete_id) is not None:
        raise ConflictError("El tiquete ya fue cancelado")

    return tiquete, viaje, compra


async def cotizar(
    session: AsyncSession, tiquete_id: int, user: Usuario
) -> CotizacionOut:
    """Calcular el reembolso sin modificar el tiquete ni la reserva."""

    tiquete, viaje, _ = await _cargar_tiquete(
        session, tiquete_id, user, bloquear=False
    )
    ahora = utc_now()
    horas, porcentaje, monto = calcular_reembolso(
        tiquete.precio, viaje.fecha_hora_salida, ahora
    )

    return CotizacionOut(
        id_tiquete=tiquete.id_tiquete,
        fecha_hora_salida=viaje.fecha_hora_salida,
        fecha_hora_consulta=ahora,
        anticipacion_horas=horas,
        porcentaje_reembolso=porcentaje,
        monto_reembolso=monto,
    )


async def cancelar(
    session: AsyncSession, tiquete_id: int, user: Usuario
) -> CancelacionOut:
    """Cancelar el tiquete, liberar la silla y registrar el reembolso."""

    try:
        tiquete, viaje, compra = await _cargar_tiquete(
            session, tiquete_id, user, bloquear=True
        )
        ahora = utc_now()
        horas, porcentaje, monto = calcular_reembolso(
            tiquete.precio, viaje.fecha_hora_salida, ahora
        )

        cancelacion = Cancelacion(
            id_tiquete=tiquete.id_tiquete,
            fecha_hora=ahora,
            anticipacion_horas=horas,
            porcentaje_reembolso=porcentaje,
            monto_reembolso=monto,
            estado=EstadoCancelacion.PROCESADA,
        )
        session.add(cancelacion)

        tiquete.estado = EstadoTiquete.CANCELADO

        reserva = await repository.get_reserva_confirmada(
            session, tiquete.id_viaje, tiquete.id_silla, bloquear=True
        )
        if reserva is not None:
            reserva.estado = EstadoReserva.LIBERADA

        # Una compra cobrada por Wompi no tiene pago simulado: se registra la
        # obligación pendiente y nunca se afirma que el dinero fue devuelto.
        if not await _registrar_obligacion_wompi(session, compra, monto):
            pago = await repository.get_pago_compra(session, compra.id_compra)
            if pago is not None and monto > 0:
                # El reembolso se registra como una transacción más del pago,
                # sin alterar el estado del cobro original ni el monto cobrado.
                session.add(
                    TransaccionPago(
                        id_pago=pago.id_pago,
                        tipo=TipoTransaccion.REEMBOLSO,
                        referencia_pasarela=_referencia_reembolso(),
                        monto=monto,
                        estado=EstadoTransaccion.APROBADA,
                        mensaje_respuesta="Reembolso simulado registrado",
                        fecha_hora=ahora,
                    )
                )

        await session.commit()
        return CancelacionOut(
            id_cancelacion=cancelacion.id_cancelacion,
            id_tiquete=cancelacion.id_tiquete,
            fecha_hora=cancelacion.fecha_hora,
            anticipacion_horas=cancelacion.anticipacion_horas,
            porcentaje_reembolso=cancelacion.porcentaje_reembolso,
            monto_reembolso=cancelacion.monto_reembolso,
            estado=cancelacion.estado,
        )
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("El tiquete ya fue cancelado") from exc
    except DomainError:
        await session.rollback()
        raise
