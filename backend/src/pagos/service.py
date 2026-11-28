"""Reglas del adaptador de pago simulado.

No se procesa dinero real. La aprobación es determinista para poder probar
ambos caminos: un token de tarjeta o una referencia PSE que contenga
``RECHAZ`` (o una tarjeta terminada en ``0000``) se rechaza.
"""

import uuid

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
from compartido.exceptions import ConflictError, NotFoundError, PermissionError
from compartido.utils import utc_now
from despacho import repository as despacho_repository
from pagos import repository
from pagos.models import DatosPSE, DatosTarjeta, Pago, TransaccionPago
from pagos.schemas import PagoOut, PagoSimuladoRequest
from usuarios.models import Usuario
from ventas.models import Tiquete


def _decidir_aprobacion(data: PagoSimuladoRequest) -> tuple[bool, str]:
    if data.metodo == MetodoPago.TARJETA and data.tarjeta is not None:
        rechazada = (
            "RECHAZ" in data.tarjeta.token_tarjeta.upper()
            or data.tarjeta.ultimos4 == "0000"
        )
        return (
            not rechazada,
            "Pago rechazado por el simulador" if rechazada else "Pago aprobado",
        )
    if data.pse is not None:
        rechazada = "RECHAZ" in data.pse.referencia_pse.upper()
        return (
            not rechazada,
            "Pago PSE rechazado por el simulador" if rechazada else "Pago PSE aprobado",
        )
    return False, "Datos de pago incompletos"


async def pagar_simulado(
    session: AsyncSession, user: Usuario, data: PagoSimuladoRequest
) -> PagoOut:
    compra = await repository.get_compra_con_reservas(session, data.id_compra)
    if compra is None:
        raise NotFoundError("La compra no existe")
    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No puede pagar una compra ajena")
    if compra.estado != EstadoCompra.PENDIENTE_PAGO:
        raise ConflictError("La compra ya no está pendiente de pago")

    now = utc_now()
    if not compra.reservas or any(
        reserva.estado != EstadoReserva.ACTIVA
        or reserva.fecha_hora_expiracion <= now
        for reserva in compra.reservas
    ):
        raise ConflictError("Las reservas de la compra vencieron o fueron liberadas")

    existing = await repository.get_pago_por_compra(session, compra.id_compra)
    if existing is not None:
        raise ConflictError("La compra ya tiene un pago registrado")

    aprobado, mensaje = _decidir_aprobacion(data)
    referencia = f"SIM-{uuid.uuid4().hex[:20].upper()}"
    pago = Pago(
        id_compra=compra.id_compra,
        monto=compra.total,
        metodo=data.metodo,
        estado=EstadoPago.APROBADO if aprobado else EstadoPago.RECHAZADO,
        fecha_hora=now,
    )
    session.add(pago)
    await session.flush()

    if data.metodo == MetodoPago.TARJETA and data.tarjeta is not None:
        session.add(
            DatosTarjeta(
                id_pago=pago.id_pago,
                token_tarjeta=data.tarjeta.token_tarjeta,
                ultimos4=data.tarjeta.ultimos4,
                franquicia=data.tarjeta.franquicia,
            )
        )
    elif data.pse is not None:
        session.add(
            DatosPSE(
                id_pago=pago.id_pago,
                banco=data.pse.banco,
                referencia_pse=data.pse.referencia_pse,
            )
        )

    session.add(
        TransaccionPago(
            id_pago=pago.id_pago,
            tipo=TipoTransaccion.PAGO,
            referencia_pasarela=referencia,
            monto=compra.total,
            estado=EstadoTransaccion.APROBADA if aprobado else EstadoTransaccion.RECHAZADA,
            mensaje_respuesta=mensaje,
            fecha_hora=now,
        )
    )

    if aprobado:
        compra.estado = EstadoCompra.PAGADA
        pasajeros = sorted(compra.pasajeros, key=lambda item: item.id_pasajero)
        reservas = sorted(compra.reservas, key=lambda item: item.id_reserva)
        if len(pasajeros) != len(reservas):
            raise ConflictError("La compra tiene pasajeros y reservas inconsistentes")
        viajes = {
            reserva.id_viaje
            for reserva in reservas
        }
        precios: dict[int, object] = {}
        for viaje_id in viajes:
            viaje = await despacho_repository.get_viaje(session, viaje_id)
            if viaje is None:
                raise NotFoundError("El viaje asociado a la reserva no existe")
            precios[viaje_id] = viaje.precio_pasaje
        for pasajero, reserva in zip(pasajeros, reservas, strict=True):
            reserva.estado = EstadoReserva.CONFIRMADA
            session.add(
                Tiquete(
                    codigo_tiquete=str(uuid.uuid4()),
                    id_compra=compra.id_compra,
                    id_viaje=reserva.id_viaje,
                    id_pasajero=pasajero.id_pasajero,
                    id_silla=reserva.id_silla,
                    precio=precios[reserva.id_viaje],
                    estado=EstadoTiquete.VENDIDO,
                    emitido_en=now,
                )
            )
    else:
        compra.estado = EstadoCompra.RECHAZADA
        for reserva in compra.reservas:
            reserva.estado = EstadoReserva.LIBERADA

    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("No fue posible registrar el pago") from exc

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


async def obtener_pago(
    session: AsyncSession, compra_id: int, user: Usuario
) -> PagoOut:
    pago = await repository.get_pago_por_compra(session, compra_id)
    if pago is None:
        raise NotFoundError("La compra no tiene un pago registrado")
    compra = await repository.get_compra_con_reservas(session, compra_id)
    if compra is None:
        raise NotFoundError("La compra no existe")
    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No puede consultar un pago ajeno")
    transaccion = None
    if pago.transacciones:
        transaccion = pago.transacciones[-1]
    return PagoOut(
        id_pago=pago.id_pago,
        id_compra=pago.id_compra,
        monto=pago.monto,
        metodo=pago.metodo,
        estado=pago.estado,
        fecha_hora=pago.fecha_hora,
        referencia_pasarela=transaccion.referencia_pasarela if transaccion else "",
        mensaje=transaccion.mensaje_respuesta if transaccion else None,
    )
