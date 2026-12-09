"""Reglas de negocio de ventas.

Responsable: Raúl Duván. Completar los TODO sin cambiar los contratos públicos.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from compartido.exceptions import PendingFeatureError
from usuarios.models import Usuario
from ventas import repository  # noqa: F401 - registra los modelos del módulo
from ventas.schemas import CompraCreate, CompraOut, TiqueteOut

_PENDING_DETAIL = "Funcionalidad pendiente: ventas."


async def crear_compra(
    session: AsyncSession, user: Usuario, data: CompraCreate
) -> CompraOut:
    """TODO: Validar viaje, pasajeros y sillas; reservar sin sobreventa en una transacción."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def obtener_compra(
    session: AsyncSession, compra_id: int, user: Usuario
) -> CompraOut:
    """TODO: Verificar el propietario o rol de administrador y mostrar las reservas de la compra."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def mis_tiquetes(
    session: AsyncSession, user: Usuario
) -> list[TiqueteOut]:
    """Devolver los tiquetes del usuario con asiento, viaje y cancelación."""

    filas = await repository.get_tiquetes_usuario(
        session,
        user.id_usuario,
    )

    return [
        TiqueteOut(
            id_tiquete=tiquete.id_tiquete,
            codigo_tiquete=tiquete.codigo_tiquete,
            id_compra=tiquete.id_compra,
            id_viaje=tiquete.id_viaje,
            id_pasajero=tiquete.id_pasajero,
            nombre_pasajero=nombre_pasajero,
            documento_pasajero=documento_pasajero,
            id_silla=tiquete.id_silla,
            numero_silla=str(numero_silla),
            precio=tiquete.precio,
            estado=tiquete.estado,
            emitido_en=tiquete.emitido_en,
            origen=origen,
            destino=destino,
            fecha_hora_salida=fecha_hora_salida,
            fecha_hora_llegada=fecha_hora_llegada,
            fecha_cancelacion=fecha_cancelacion,
            porcentaje_reembolso=porcentaje_reembolso,
            monto_reembolso=monto_reembolso,
        )
        for (
            tiquete,
            nombre_pasajero,
            documento_pasajero,
            numero_silla,
            origen,
            destino,
            fecha_hora_salida,
            fecha_hora_llegada,
            fecha_cancelacion,
            porcentaje_reembolso,
            monto_reembolso,
        ) in filas
    ]


async def expire_reservations(session: AsyncSession | None = None) -> int:
    """
    TODO: Expirar reservas vencidas y compras sin reservas vigentes;
    coordinar la reactivación del job.
    """
    raise PendingFeatureError(_PENDING_DETAIL)
