"""Inicio local de intentos Wompi. No llama a la red ni entrega credenciales."""

from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.enums import EstadoCompra, EstadoReserva, EstadoViaje
from compartido.exceptions import ConflictError, NotFoundError, PermissionError
from compartido.utils import utc_now
from despacho.models import Viaje
from pagos import repository
from pagos.wompi_models import WompiIntento
from usuarios.models import Usuario


async def iniciar_intento(session: AsyncSession, user: Usuario, compra_id: int) -> WompiIntento:
    """Bloquea compra y reservas, persiste la referencia y libera la transacción.

    El intento abierto permanece abierto incluso si una transacción del widget
    fue rechazada: el widget puede producir otro ID para la misma referencia.
    """
    try:
        compra = await repository.get_compra_con_reservas(session, compra_id, bloquear=True)
        if compra is None:
            raise NotFoundError("Compra no encontrada")
        if compra.id_usuario != user.id_usuario:
            raise PermissionError("No tienes permiso para pagar esta compra")
        if compra.estado != EstadoCompra.PENDIENTE_PAGO:
            raise ConflictError("La compra no está pendiente de pago")
        pago = await repository.get_pago_por_compra(session, compra_id)
        if pago is not None:
            raise ConflictError("La compra ya tiene un pago registrado")
        reservas = await repository.get_reservas_compra(session, compra_id, bloquear=True)
        ahora = utc_now()
        if not reservas or len(reservas) != len(compra.pasajeros):
            raise ConflictError("La compra no tiene reservas válidas")
        if any(r.estado != EstadoReserva.ACTIVA or r.fecha_hora_expiracion <= ahora for r in reservas):
            raise ConflictError("Una o más reservas ya no están disponibles")
        viajes = {r.id_viaje for r in reservas}
        if len(viajes) != 1:
            raise ConflictError("Las reservas no pertenecen al mismo viaje")
        viaje = await session.get(Viaje, next(iter(viajes)), populate_existing=True)
        if viaje is None or viaje.estado != EstadoViaje.PROGRAMADO or viaje.fecha_hora_salida <= ahora:
            raise ConflictError("El viaje no está disponible")
        cents = compra.total * 100
        if cents <= 0 or cents != cents.to_integral_value():
            raise ConflictError("El importe de la compra no es válido")
        intent = await session.scalar(select(WompiIntento).where(
            WompiIntento.id_compra == compra_id,
            or_(WompiIntento.abierto.is_(True), WompiIntento.estado_financiero.in_(
                ("PENDIENTE", "APROBADO", "CONCILIACION_MANUAL")
            )),
        ))
        if intent is None:
            intent = WompiIntento(id_compra=compra_id, referencia=f"WOMPI-{uuid4().hex}",
                                  monto_centavos=int(cents), moneda="COP")
            session.add(intent)
            # Dos altas que salten el bloqueo de compra chocan contra el índice
            # único parcial: se informa como conflicto, nunca como error 500.
            try:
                await session.flush()
            except IntegrityError as exc:
                raise ConflictError("Ya existe un intento de pago para esta compra") from exc
        elif not intent.abierto:
            raise ConflictError("La compra tiene un intento pendiente de conciliación")
        elif intent.estado_financiero == "APROBADO":
            raise ConflictError("La compra ya tiene un pago aprobado")
        elif intent.monto_centavos != int(cents) or intent.moneda != "COP":
            raise ConflictError("El importe del intento no coincide con la compra")
        await session.commit()
        return intent
    except Exception:
        await session.rollback()
        raise
