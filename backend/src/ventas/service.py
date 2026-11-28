"""Reglas de aplicación del subsistema de ventas."""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.config import settings
from compartido.enums import (
    EstadoCompra,
    EstadoReserva,
    EstadoSilla,
    EstadoViaje,
    RolUsuario,
)
from compartido.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionError,
)
from compartido.utils import utc_now
from despacho import repository as despacho_repository
from despacho.models import SillaBus
from usuarios.models import Usuario
from ventas import repository
from ventas.models import Compra, Pasajero, ReservaSilla
from ventas.schemas import (
    CompraCreate,
    CompraOut,
    PasajeroOut,
    ReservaOut,
    TiqueteOut,
)


async def _sillas_numeros(
    session: AsyncSession, silla_ids: list[int]
) -> dict[int, str]:
    if not silla_ids:
        return {}
    result = await session.execute(
        select(SillaBus.id_silla, SillaBus.numero).where(
            SillaBus.id_silla.in_(silla_ids)
        )
    )
    return {silla_id: numero for silla_id, numero in result.all()}


async def _compra_out(session: AsyncSession, compra: Compra) -> CompraOut:
    numeros = await _sillas_numeros(
        session, [reserva.id_silla for reserva in compra.reservas]
    )
    return CompraOut(
        id_compra=compra.id_compra,
        id_usuario=compra.id_usuario,
        fecha_hora=compra.fecha_hora,
        total=compra.total,
        estado=compra.estado,
        id_viaje=compra.reservas[0].id_viaje if compra.reservas else 0,
        pasajeros=[
            PasajeroOut.model_validate(pasajero) for pasajero in compra.pasajeros
        ],
        reservas=[
            ReservaOut(
                id_reserva=reserva.id_reserva,
                id_viaje=reserva.id_viaje,
                id_silla=reserva.id_silla,
                numero_silla=numeros.get(reserva.id_silla),
                estado=reserva.estado,
                fecha_hora_expiracion=reserva.fecha_hora_expiracion,
            )
            for reserva in compra.reservas
        ],
    )


async def crear_compra(
    session: AsyncSession, user: Usuario, data: CompraCreate
) -> CompraOut:
    # Se repite la validación de entrada en el servicio: el límite de cinco
    # pasajeros es una regla de negocio, no solo una restricción de Pydantic.
    if not 1 <= len(data.pasajeros) <= 5:
        raise DomainError("Se permiten entre 1 y 5 pasajeros por compra")

    now = utc_now()
    viaje = await despacho_repository.get_viaje(session, data.id_viaje)
    if viaje is None:
        raise NotFoundError("El viaje no existe")
    if viaje.estado != EstadoViaje.PROGRAMADO:
        raise ConflictError("El viaje no está disponible para compra")
    if viaje.fecha_hora_salida <= now:
        raise ConflictError("El viaje ya inició")

    silla_ids = [pasajero.id_silla for pasajero in data.pasajeros]
    if len(silla_ids) != len(set(silla_ids)):
        raise DomainError("Cada pasajero debe tener una silla distinta")
    sillas = await repository.get_sillas_viaje(session, viaje.id_viaje, viaje.id_bus)
    if len(sillas) == 0:
        raise ConflictError("El bus del viaje no tiene sillas configuradas")

    for silla_id in silla_ids:
        silla = sillas.get(silla_id)
        if silla is None:
            raise NotFoundError(f"La silla {silla_id} no pertenece al bus del viaje")
        if silla.estado != EstadoSilla.HABILITADA:
            raise ConflictError(f"La silla {silla.numero} está inhabilitada")

    # Si el planificador aún no corrió, las reservas vencidas siguen ACTIVA y
    # el índice único parcial las bloquearía. Se liberan en esta transacción.
    await repository.expirar_reservas_vencidas(session, viaje.id_viaje, now)

    ocupadas = await repository.sillas_ocupadas(
        session, viaje.id_viaje, silla_ids, now
    )
    if ocupadas:
        numeros = ", ".join(sorted(sillas[silla_id].numero for silla_id in ocupadas))
        raise ConflictError(f"Las sillas ya no están disponibles: {numeros}")

    total = Decimal(viaje.precio_pasaje) * len(data.pasajeros)
    compra = Compra(
        id_usuario=user.id_usuario,
        total=total,
        estado=EstadoCompra.PENDIENTE_PAGO,
    )
    session.add(compra)
    await session.flush()

    pasajeros: list[Pasajero] = []
    for item in data.pasajeros:
        pasajero = Pasajero(
            id_compra=compra.id_compra,
            nombre=item.nombre.strip(),
            documento=item.documento.strip(),
        )
        session.add(pasajero)
        pasajeros.append(pasajero)
    await session.flush()

    expiracion = now + timedelta(minutes=settings.reservation_minutes)
    for pasajero, item in zip(pasajeros, data.pasajeros, strict=True):
        session.add(
            ReservaSilla(
                id_compra=compra.id_compra,
                id_viaje=viaje.id_viaje,
                id_silla=item.id_silla,
                fecha_hora_reserva=now,
                fecha_hora_expiracion=expiracion,
                estado=EstadoReserva.ACTIVA,
            )
        )

    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(
            "Al menos una silla acaba de ser reservada por otro usuario"
        ) from exc

    stored = await repository.get_compra(session, compra.id_compra)
    assert stored is not None
    return await _compra_out(session, stored)


async def obtener_compra(
    session: AsyncSession, compra_id: int, user: Usuario
) -> CompraOut:
    compra = await repository.get_compra(session, compra_id)
    if compra is None:
        raise NotFoundError("La compra no existe")
    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No puede consultar una compra ajena")
    return await _compra_out(session, compra)


def _tiquete_out(row: tuple) -> TiqueteOut:
    (
        tiquete,
        pasajero,
        numero_silla,
        viaje,
        _ruta,
        origen,
        destino,
        *resto,
    ) = row
    fecha_cancelacion = resto[0] if len(resto) > 0 else None
    porcentaje_reembolso = resto[1] if len(resto) > 1 else None
    monto_reembolso = resto[2] if len(resto) > 2 else None
    return TiqueteOut(
        id_tiquete=tiquete.id_tiquete,
        codigo_tiquete=tiquete.codigo_tiquete,
        id_compra=tiquete.id_compra,
        id_viaje=tiquete.id_viaje,
        id_pasajero=tiquete.id_pasajero,
        nombre_pasajero=pasajero.nombre,
        documento_pasajero=pasajero.documento,
        id_silla=tiquete.id_silla,
        numero_silla=numero_silla,
        precio=tiquete.precio,
        estado=tiquete.estado,
        emitido_en=tiquete.emitido_en,
        origen=origen,
        destino=destino,
        fecha_hora_salida=viaje.fecha_hora_salida,
        fecha_hora_llegada=viaje.fecha_hora_llegada,
        fecha_cancelacion=fecha_cancelacion,
        porcentaje_reembolso=porcentaje_reembolso,
        monto_reembolso=monto_reembolso,
    )


async def mis_tiquetes(session: AsyncSession, user: Usuario) -> list[TiqueteOut]:
    rows = await repository.get_tiquetes_usuario(session, user.id_usuario)
    return [_tiquete_out(row) for row in rows]


async def expire_reservations(session: AsyncSession | None = None) -> int:
    """Marca reservas vencidas y compras pendientes sin reservas vigentes.

    Si no se entrega una sesión se crea una propia, para que APScheduler pueda
    ejecutar el job sin depender del ciclo de vida de una petición HTTP.
    """

    if session is None:
        from compartido.database import SessionFactory

        async with SessionFactory() as own_session:
            return await expire_reservations(own_session)

    now = utc_now()
    result = await session.execute(
        update(ReservaSilla)
        .where(
            ReservaSilla.estado == EstadoReserva.ACTIVA,
            ReservaSilla.fecha_hora_expiracion <= now,
        )
        .values(estado=EstadoReserva.EXPIRADA)
    )
    expired = result.rowcount or 0

    active_exists = exists(
        select(ReservaSilla.id_reserva).where(
            ReservaSilla.id_compra == Compra.id_compra,
            ReservaSilla.estado.in_(
                [EstadoReserva.ACTIVA.value, EstadoReserva.CONFIRMADA.value]
            ),
        )
    )
    await session.execute(
        update(Compra)
        .where(Compra.estado == EstadoCompra.PENDIENTE_PAGO, ~active_exists)
        .values(estado=EstadoCompra.EXPIRADA)
    )
    await session.commit()
    return expired
