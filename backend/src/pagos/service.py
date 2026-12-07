"""Reglas de negocio de pagos.

Responsable: Jefferson.
"""

import asyncio
from decimal import ROUND_HALF_UP, Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.enums import (
    EstadoCompra,
    EstadoPago,
    EstadoReserva,
    EstadoTiquete,
    EstadoTransaccion,
    MetodoPago,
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
from pagos import repository
from pagos.models import DatosPSE, DatosTarjeta, Pago, TransaccionPago
from pagos.schemas import PagoOut, PagoSimuladoRequest
from pagos.wompi_models import WompiIntento
from usuarios.models import Usuario
from ventas.models import Compra, ReservaSilla, Tiquete

CENTAVOS = Decimal("0.01")
PAYMENT_TIMEOUT_SECONDS = 30


class PasarelaTimeoutError(DomainError):
    """La pasarela simulada excedió el tiempo máximo de espera."""

    status_code = 504
    code = "pasarela_timeout"


def _referencia_pasarela() -> str:
    return f"SIM-{uuid4().hex[:24].upper()}"


def _pago_out(
    pago: Pago,
    *,
    referencia: str | None = None,
    mensaje: str | None = None,
) -> PagoOut:
    if referencia is None:
        transacciones = sorted(
            pago.transacciones, key=lambda item: item.id_transaccion or 0
        )
        transaccion = next(
            (item for item in transacciones if item.tipo == TipoTransaccion.PAGO),
            None,
        )
        referencia = (
            transaccion.referencia_pasarela
            if transaccion is not None
            else f"SIM-{pago.id_pago}"
        )
        mensaje = transaccion.mensaje_respuesta if transaccion is not None else None

    return PagoOut(
        id_pago=pago.id_pago,
        id_compra=pago.id_compra,
        monto=pago.monto,
        metodo=pago.metodo,
        estado=pago.estado,
        fecha_hora=pago.fecha_hora,
        referencia_pasarela=referencia,
        mensaje=mensaje,
    )


async def _simular_pasarela(data: PagoSimuladoRequest) -> bool:
    """Simular la respuesta de la pasarela sin mover dinero real.

    Se rechaza con los últimos cuatro dígitos ``0000`` o cuando el token o la
    referencia contienen ``RECHAZ``; cualquier otro dato se aprueba.
    """

    await asyncio.sleep(0)
    if data.metodo == MetodoPago.TARJETA:
        assert data.tarjeta is not None  # garantizado por PagoSimuladoRequest
        return not (
            data.tarjeta.ultimos4 == "0000"
            or "RECHAZ" in data.tarjeta.token_tarjeta.upper()
        )

    assert data.pse is not None  # garantizado por PagoSimuladoRequest
    return "RECHAZ" not in data.pse.referencia_pse.upper()


def _guardar_datos_metodo(pago: Pago, data: PagoSimuladoRequest) -> None:
    """Guardar únicamente los datos tokenizados del método de pago."""

    if data.metodo == MetodoPago.TARJETA:
        assert data.tarjeta is not None
        pago.datos_tarjeta = DatosTarjeta(
            token_tarjeta=data.tarjeta.token_tarjeta,
            ultimos4=data.tarjeta.ultimos4,
            franquicia=data.tarjeta.franquicia,
        )
        pago.datos_pse = None
        return

    assert data.pse is not None
    pago.datos_pse = DatosPSE(
        banco=data.pse.banco,
        referencia_pse=data.pse.referencia_pse,
    )
    pago.datos_tarjeta = None


async def _emitir_tiquetes(
    session: AsyncSession,
    compra: Compra,
    reservas: list[ReservaSilla],
    ahora,
) -> None:
    """Emitir un tiquete por cada reserva confirmada de la compra."""

    pasajeros = sorted(compra.pasajeros, key=lambda item: item.id_pasajero)
    if len(pasajeros) != len(reservas):
        raise ConflictError(
            "La compra no tiene una reserva por cada pasajero; no se pueden emitir tiquetes"
        )

    precio_unitario = (compra.total / len(reservas)).quantize(
        CENTAVOS, rounding=ROUND_HALF_UP
    )
    for pasajero, reserva in zip(pasajeros, reservas, strict=True):
        session.add(
            Tiquete(
                codigo_tiquete=str(uuid4()),
                id_compra=compra.id_compra,
                id_viaje=reserva.id_viaje,
                id_pasajero=pasajero.id_pasajero,
                id_silla=reserva.id_silla,
                precio=precio_unitario,
                estado=EstadoTiquete.VENDIDO,
                emitido_en=ahora,
            )
        )


async def pagar_simulado(
    session: AsyncSession, user: Usuario, data: PagoSimuladoRequest
) -> PagoOut:
    """Procesar un pago simulado y confirmar la compra de forma atómica."""

    try:
        compra = await repository.get_compra_con_reservas(
            session, data.id_compra, bloquear=True
        )
        if compra is None:
            raise NotFoundError("Compra no encontrada")

        if compra.id_usuario != user.id_usuario:
            raise PermissionError("No tienes permiso para pagar esta compra")

        # La compra sigue bloqueada: el inicio Wompi usa el mismo bloqueo.
        if await session.scalar(select(WompiIntento.id_intento).where(
            WompiIntento.id_compra == compra.id_compra
        ).limit(1)) is not None:
            raise ConflictError("La compra fue iniciada mediante Wompi")

        pago = await repository.get_pago_por_compra(session, compra.id_compra)
        # La compra tiene un único pago. Si ya fue aprobado o rechazado, la
        # operación es idempotente y no se vuelve a cobrar ni a emitir tiquetes.
        if pago is not None and pago.estado in {
            EstadoPago.APROBADO,
            EstadoPago.RECHAZADO,
        }:
            return _pago_out(pago)

        if compra.estado != EstadoCompra.PENDIENTE_PAGO:
            raise ConflictError("La compra no está pendiente de pago")

        reservas = await repository.get_reservas_compra(
            session, compra.id_compra, bloquear=True
        )
        if not reservas:
            raise ConflictError("La compra no tiene reservas asociadas")

        ahora = utc_now()
        vencidas = [
            reserva
            for reserva in reservas
            if reserva.estado == EstadoReserva.ACTIVA
            and reserva.fecha_hora_expiracion <= ahora
        ]
        if vencidas:
            for reserva in vencidas:
                reserva.estado = EstadoReserva.EXPIRADA
            compra.estado = EstadoCompra.EXPIRADA
            await session.commit()
            raise ConflictError("La reserva venció antes de completar el pago")

        if any(reserva.estado != EstadoReserva.ACTIVA for reserva in reservas):
            raise ConflictError("Una o más reservas ya no están disponibles")

        try:
            aprobado = await asyncio.wait_for(
                _simular_pasarela(data), timeout=PAYMENT_TIMEOUT_SECONDS
            )
        except TimeoutError as exc:
            raise PasarelaTimeoutError(
                "La pasarela simulada superó el tiempo máximo de 30 segundos"
            ) from exc

        estado_pago = EstadoPago.APROBADO if aprobado else EstadoPago.RECHAZADO
        estado_transaccion = (
            EstadoTransaccion.APROBADA if aprobado else EstadoTransaccion.RECHAZADA
        )
        mensaje = (
            "Pago aprobado (simulación)"
            if aprobado
            else "Pago rechazado por la pasarela simulada"
        )

        if pago is None:
            pago = Pago(
                id_compra=compra.id_compra,
                monto=compra.total,
                metodo=data.metodo,
                estado=estado_pago,
                fecha_hora=ahora,
            )
            session.add(pago)
            await session.flush()
        else:
            pago.monto = compra.total
            pago.metodo = data.metodo
            pago.estado = estado_pago
            pago.fecha_hora = ahora

        _guardar_datos_metodo(pago, data)

        referencia = _referencia_pasarela()
        # Se agrega la transacción por su clave foránea para no forzar la carga
        # diferida de ``pago.transacciones`` dentro del contexto asíncrono.
        session.add(
            TransaccionPago(
                id_pago=pago.id_pago,
                tipo=TipoTransaccion.PAGO,
                referencia_pasarela=referencia,
                monto=compra.total,
                estado=estado_transaccion,
                mensaje_respuesta=mensaje,
                fecha_hora=ahora,
            )
        )

        if aprobado:
            compra.estado = EstadoCompra.PAGADA
            for reserva in reservas:
                reserva.estado = EstadoReserva.CONFIRMADA
            await _emitir_tiquetes(session, compra, reservas, ahora)
        else:
            compra.estado = EstadoCompra.RECHAZADA
            for reserva in reservas:
                reserva.estado = EstadoReserva.LIBERADA

        await session.commit()
        return _pago_out(pago, referencia=referencia, mensaje=mensaje)
    except IntegrityError as exc:
        await session.rollback()
        pago = await repository.get_pago_por_compra(session, data.id_compra)
        if pago is not None:
            return _pago_out(pago)
        raise ConflictError("No fue posible registrar el pago") from exc
    except DomainError:
        await session.rollback()
        raise


async def obtener_pago(
    session: AsyncSession, compra_id: int, user: Usuario
) -> PagoOut:
    """Devolver el resultado del pago de una compra propia o administrada."""

    compra = await repository.get_compra_con_reservas(session, compra_id)
    if compra is None:
        raise NotFoundError("Compra no encontrada")

    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No tienes permiso para consultar este pago")

    pago = await repository.get_pago_por_compra(session, compra_id)
    if pago is None:
        raise NotFoundError("La compra no tiene un pago registrado")

    return _pago_out(pago)
