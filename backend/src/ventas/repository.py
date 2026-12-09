"""Acceso a datos de ventas.

Responsable: Raúl Duván. Completar los TODO sin cambiar los contratos públicos.
"""
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from cancelaciones.models import Cancelacion
from compartido.exceptions import PendingFeatureError
from despacho.models import Ciudad, Ruta, SillaBus, Viaje
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete

_PENDING_DETAIL = "Funcionalidad pendiente: ventas."


async def get_compra(session: AsyncSession, compra_id: int) -> Compra | None:
    """TODO: Cargar la compra por ID con pasajeros y reservas."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_reservas_compra(
    session: AsyncSession, compra_id: int
) -> list[ReservaSilla]:
    """TODO: Consultar las reservas asociadas al ID de compra."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def sillas_ocupadas(
    session: AsyncSession, viaje_id: int, silla_ids: list[int], now: datetime
) -> set[int]:
    """TODO: Unir reservas vigentes y tiquetes vendidos para las sillas solicitadas."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def expirar_reservas_vencidas(
    session: AsyncSession, viaje_id: int, now: datetime
) -> int:
    """TODO: Actualizar solo reservas activas vencidas de ese viaje sin confirmar la transacción."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_tiquetes_usuario(
    session: AsyncSession, user_id: int
) -> list[tuple]:
    """Consultar tiquetes propios con datos del viaje y su cancelación opcional."""

    origen = aliased(Ciudad)
    destino = aliased(Ciudad)

    stmt = (
        select(
            Tiquete,
            Pasajero.nombre.label("nombre_pasajero"),
            Pasajero.documento.label("documento_pasajero"),
            SillaBus.numero.label("numero_silla"),
            origen.nombre.label("origen"),
            destino.nombre.label("destino"),
            Viaje.fecha_hora_salida,
            Viaje.fecha_hora_llegada,
            Cancelacion.fecha_hora.label("fecha_cancelacion"),
            Cancelacion.porcentaje_reembolso,
            Cancelacion.monto_reembolso,
        )
        .join(Compra, Tiquete.id_compra == Compra.id_compra)
        .join(Pasajero, Tiquete.id_pasajero == Pasajero.id_pasajero)
        .join(SillaBus, Tiquete.id_silla == SillaBus.id_silla)
        .join(Viaje, Tiquete.id_viaje == Viaje.id_viaje)
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .outerjoin(
            Cancelacion,
            Tiquete.id_tiquete == Cancelacion.id_tiquete,
        )
        .where(Compra.id_usuario == user_id)
        .order_by(Tiquete.emitido_en.desc())
    )

    result = await session.execute(stmt)
    return list(result.all())


async def get_tiquete(
    session: AsyncSession, tiquete_id: int
) -> tuple | None:
    """TODO: Consultar el tiquete con pasajero, asiento, viaje, ruta y compra."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_silla(session: AsyncSession, silla_id: int) -> SillaBus | None:
    """TODO: Consultar la silla por su clave primaria."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_sillas_viaje(
    session: AsyncSession, viaje_id: int, bus_id: int
) -> dict[int, SillaBus]:
    """TODO: Consultar las sillas del bus y devolverlas en un mapa por ID de silla."""
    raise PendingFeatureError(_PENDING_DETAIL)


async def get_reserva_por_silla(
    session: AsyncSession, viaje_id: int, silla_id: int
) -> ReservaSilla | None:
    """TODO: Buscar una reserva activa o confirmada para el par viaje/silla."""
    raise PendingFeatureError(_PENDING_DETAIL)
