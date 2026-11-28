"""Reglas de cancelación y cálculo de reembolsos.

Regla de negocio:
- Más de 24 horas de anticipación: 90 %.
- Entre 2 y 24 horas, ambas incluidas: 50 %.
- Menos de 2 horas: 0 %.

Todos los cálculos usan ``Decimal``, nunca punto flotante.
"""

import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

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
from compartido.exceptions import ConflictError, NotFoundError, PermissionError
from compartido.utils import utc_now
from pagos.models import TransaccionPago
from usuarios.models import Usuario
from ventas import repository as ventas_repository

CENTAVOS = Decimal("0.01")


def calcular_reembolso(
    precio: Decimal, salida: datetime, ahora: datetime
) -> tuple[Decimal, Decimal, Decimal]:
    """Devuelve (anticipacion_horas, porcentaje, monto).

    La diferencia se calcula con días, segundos y microsegundos del
    ``timedelta`` convertidos a ``Decimal``; no se usa ``total_seconds()``
    (float) para no perder exactitud en los valores frontera.
    """

    delta = salida - ahora
    total_segundos = (
        Decimal(delta.days) * Decimal(86400)
        + Decimal(delta.seconds)
        + Decimal(delta.microseconds) / Decimal(1_000_000)
    )
    horas_exactas = total_segundos / Decimal(3600)
    horas = max(horas_exactas, Decimal("0")).quantize(
        CENTAVOS, rounding=ROUND_HALF_UP
    )

    # Los umbrales se comparan con el valor exacto, no con el redondeado a dos
    # decimales que se muestra al usuario.
    if horas_exactas > Decimal("24"):
        porcentaje = Decimal("90.00")
    elif horas_exactas >= Decimal("2"):
        porcentaje = Decimal("50.00")
    else:
        porcentaje = Decimal("0.00")

    monto = (precio * porcentaje / Decimal("100")).quantize(
        CENTAVOS, rounding=ROUND_HALF_UP
    )
    return horas, porcentaje, monto


def _verificar_propietario(row: tuple, user: Usuario) -> None:
    compra = row[-1]
    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No puede operar un tiquete ajeno")


async def cotizar(
    session: AsyncSession, tiquete_id: int, user: Usuario
) -> CotizacionOut:
    row = await ventas_repository.get_tiquete(session, tiquete_id)
    if row is None:
        raise NotFoundError("El tiquete no existe")
    _verificar_propietario(row, user)
    tiquete = row[0]
    viaje = row[3]
    if tiquete.estado != EstadoTiquete.VENDIDO:
        raise ConflictError("El tiquete no está vigente")
    existente = await repository.get_cancelacion(session, tiquete_id)
    if existente is not None:
        raise ConflictError("El tiquete ya fue cancelado")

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
    row = await ventas_repository.get_tiquete(session, tiquete_id)
    if row is None:
        raise NotFoundError("El tiquete no existe")
    _verificar_propietario(row, user)
    tiquete = row[0]
    viaje = row[3]
    if tiquete.estado != EstadoTiquete.VENDIDO:
        raise ConflictError("El tiquete no está vigente")

    existente = await repository.get_cancelacion(session, tiquete_id)
    if existente is not None:
        raise ConflictError("El tiquete ya fue cancelado")

    ahora = utc_now()
    horas, porcentaje, monto = calcular_reembolso(
        tiquete.precio, viaje.fecha_hora_salida, ahora
    )

    pago = await repository.get_pago_compra(session, tiquete.id_compra)
    if pago is None:
        raise ConflictError("El tiquete no tiene un pago asociado")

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
        session, tiquete.id_viaje, tiquete.id_silla
    )
    if reserva is not None:
        reserva.estado = EstadoReserva.LIBERADA

    if monto > 0:
        session.add(
            TransaccionPago(
                id_pago=pago.id_pago,
                tipo=TipoTransaccion.REEMBOLSO,
                referencia_pasarela=f"REF-{uuid.uuid4().hex[:20].upper()}",
                monto=monto,
                estado=EstadoTransaccion.APROBADA,
                mensaje_respuesta="Reembolso simulado aprobado",
                fecha_hora=ahora,
            )
        )

    await session.commit()
    await session.refresh(cancelacion)
    return CancelacionOut(
        id_cancelacion=cancelacion.id_cancelacion,
        id_tiquete=cancelacion.id_tiquete,
        fecha_hora=cancelacion.fecha_hora,
        anticipacion_horas=cancelacion.anticipacion_horas,
        porcentaje_reembolso=cancelacion.porcentaje_reembolso,
        monto_reembolso=cancelacion.monto_reembolso,
        estado=cancelacion.estado,
    )
