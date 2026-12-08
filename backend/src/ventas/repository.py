"""Consultas y bloqueos de ventas; el service controla la transacción."""

from datetime import datetime

from sqlalchemy import and_, case, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from cancelaciones.models import Cancelacion
from compartido.enums import EstadoCompra, EstadoReserva, EstadoSilla, EstadoTiquete
from despacho.models import Ciudad, Ruta, SillaBus, Viaje
from pagos.wompi_models import WompiIntento
from ventas.models import Compra, Pasajero, ReservaSilla, Tiquete


async def get_compra(session: AsyncSession, compra_id: int) -> Compra | None:
    return await session.scalar(
        select(Compra).where(Compra.id_compra == compra_id)
        .options(selectinload(Compra.pasajeros), selectinload(Compra.reservas))
        .execution_options(populate_existing=True)
    )


async def get_reservas_compra(session: AsyncSession, compra_id: int) -> list[ReservaSilla]:
    return list(await session.scalars(
        select(ReservaSilla).where(ReservaSilla.id_compra == compra_id)
        .order_by(ReservaSilla.id_reserva)
    ))


def _vigente(now: datetime):
    return or_(
        ReservaSilla.estado == EstadoReserva.CONFIRMADA,
        and_(ReservaSilla.estado == EstadoReserva.ACTIVA,
             ReservaSilla.fecha_hora_expiracion > now),
    )


async def sillas_ocupadas(
    session: AsyncSession, viaje_id: int, silla_ids: list[int], now: datetime
) -> set[int]:
    reservas = select(ReservaSilla.id_silla).where(
        ReservaSilla.id_viaje == viaje_id,
        ReservaSilla.id_silla.in_(silla_ids), _vigente(now),
    )
    tiquetes = select(Tiquete.id_silla).where(
        Tiquete.id_viaje == viaje_id, Tiquete.id_silla.in_(silla_ids),
        Tiquete.estado == EstadoTiquete.VENDIDO,
    )
    return set(await session.scalars(reservas.union(tiquetes)))


async def expirar_reservas_vencidas(
    session: AsyncSession, viaje_id: int | None, now: datetime, *, usuario_id: int | None = None
) -> int:
    """Bloquear compras antes de reservas, igual que debe hacer el flujo de pago.

    No confirma la transacción ni modifica compras pagadas. None procesa todos
    los viajes para el planificador; ``usuario_id`` restringe el vencimiento
    perezoso a las compras de un usuario (F2) sin cambiar el resto del filtro.
    """
    vencidas = [ReservaSilla.estado == EstadoReserva.ACTIVA,
                ReservaSilla.fecha_hora_expiracion <= now]
    if viaje_id is not None:
        vencidas.append(ReservaSilla.id_viaje == viaje_id)
    filtro = [Compra.estado == EstadoCompra.PENDIENTE_PAGO,
              exists().where(ReservaSilla.id_compra == Compra.id_compra, *vencidas)]
    if usuario_id is not None:
        filtro.append(Compra.id_usuario == usuario_id)
    compras = list(await session.scalars(
        select(Compra).where(*filtro).order_by(Compra.id_compra).with_for_update()
        .execution_options(populate_existing=True)
    ))
    if not compras:
        return 0
    ids = [compra.id_compra for compra in compras]
    result = await session.execute(
        update(ReservaSilla).where(ReservaSilla.id_compra.in_(ids), *vencidas)
        .values(estado=EstadoReserva.EXPIRADA)
    )
    await session.execute(
        update(Compra).where(
            Compra.id_compra.in_(ids),
            Compra.estado == EstadoCompra.PENDIENTE_PAGO,
            ~exists().where(ReservaSilla.id_compra == Compra.id_compra, _vigente(now)),
        ).values(estado=EstadoCompra.EXPIRADA)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount


async def get_compra_activa(
    session: AsyncSession, usuario_id: int, now: datetime
) -> Compra | None:
    """Compra activa según C1: PENDIENTE_PAGO con una reserva ACTIVA vigente.

    Con datos históricos duplicados devuelve la de mayor ``id_compra``.
    """
    return await session.scalar(
        select(Compra).where(
            Compra.id_usuario == usuario_id,
            Compra.estado == EstadoCompra.PENDIENTE_PAGO,
            exists().where(
                ReservaSilla.id_compra == Compra.id_compra,
                ReservaSilla.estado == EstadoReserva.ACTIVA,
                ReservaSilla.fecha_hora_expiracion > now,
            ),
        ).order_by(Compra.id_compra.desc()).limit(1)
        .options(selectinload(Compra.pasajeros), selectinload(Compra.reservas))
        .execution_options(populate_existing=True)
    )


async def get_intentos_wompi(session: AsyncSession, compra_id: int) -> list[WompiIntento]:
    """Todos los intentos Wompi de la compra.

    Se evalúan todos y no sólo el más reciente: un intento antiguo todavía
    cobrable no puede quedar oculto por otro posterior (S7 Casos C, D y G).
    """
    return list(await session.scalars(
        select(WompiIntento).where(WompiIntento.id_compra == compra_id)
        .order_by(WompiIntento.id_intento)
        .execution_options(populate_existing=True)
    ))


async def compra_tiene_tiquete_vendido(session: AsyncSession, compra_id: int) -> bool:
    """Un tiquete VENDIDO prueba que la compra ya se convirtió en viaje."""
    return await session.scalar(
        select(exists().where(
            Tiquete.id_compra == compra_id,
            Tiquete.estado == EstadoTiquete.VENDIDO,
        ))
    ) or False


async def get_nombres_ruta(session: AsyncSession, id_ruta: int) -> tuple[str, str]:
    """Municipios de origen y destino de una ruta en una sola consulta."""
    origen, destino = aliased(Ciudad), aliased(Ciudad)
    fila = (await session.execute(
        select(origen.nombre, destino.nombre)
        .select_from(Ruta)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .where(Ruta.id_ruta == id_ruta)
    )).one()
    return fila[0], fila[1]


def _tiquetes_query():
    origen, destino = aliased(Ciudad), aliased(Ciudad)
    return (
        select(Tiquete, Pasajero, SillaBus, Viaje, Ruta, Compra,
               origen.nombre, destino.nombre, Cancelacion)
        .join(Pasajero, Tiquete.id_pasajero == Pasajero.id_pasajero)
        .join(SillaBus, Tiquete.id_silla == SillaBus.id_silla)
        .join(Viaje, Tiquete.id_viaje == Viaje.id_viaje)
        .join(Ruta, Viaje.id_ruta == Ruta.id_ruta)
        .join(Compra, Tiquete.id_compra == Compra.id_compra)
        .join(origen, Ruta.id_origen == origen.id_ciudad)
        .join(destino, Ruta.id_destino == destino.id_ciudad)
        .outerjoin(Cancelacion, Tiquete.id_tiquete == Cancelacion.id_tiquete)
    )


async def get_tiquetes_usuario(session: AsyncSession, user_id: int) -> list[tuple]:
    return list((await session.execute(
        _tiquetes_query().where(Compra.id_usuario == user_id)
        .order_by(Tiquete.emitido_en.desc(), Tiquete.id_tiquete.desc())
    )).all())


async def get_tiquete(session: AsyncSession, tiquete_id: int) -> tuple | None:
    return (await session.execute(
        _tiquetes_query().where(Tiquete.id_tiquete == tiquete_id)
    )).one_or_none()


async def get_silla(session: AsyncSession, silla_id: int) -> SillaBus | None:
    return await session.get(SillaBus, silla_id)


async def get_sillas_viaje(
    session: AsyncSession, viaje_id: int, bus_id: int
) -> dict[int, SillaBus]:
    sillas = await session.scalars(
        select(SillaBus).join(Viaje, Viaje.id_bus == SillaBus.id_bus)
        .where(Viaje.id_viaje == viaje_id, SillaBus.id_bus == bus_id)
        .order_by(SillaBus.id_silla)
    )
    return {silla.id_silla: silla for silla in sillas}


async def get_reserva_por_silla(
    session: AsyncSession, viaje_id: int, silla_id: int
) -> ReservaSilla | None:
    return await session.scalar(select(ReservaSilla).where(
        ReservaSilla.id_viaje == viaje_id, ReservaSilla.id_silla == silla_id,
        ReservaSilla.estado.in_([EstadoReserva.ACTIVA, EstadoReserva.CONFIRMADA]),
    ))


async def get_viaje(session: AsyncSession, viaje_id: int, *, bloquear=False) -> Viaje | None:
    query = select(Viaje).where(Viaje.id_viaje == viaje_id).options(selectinload(Viaje.ruta))
    if bloquear:
        # PostgreSQL: FOR NO KEY UPDATE mantiene la exclusión entre compras
        # sin bloquear el KEY SHARE que usa la FK al emitir un tiquete.
        query = query.with_for_update(key_share=True)
    return await session.scalar(query.execution_options(populate_existing=True))


async def bloquear_sillas(session: AsyncSession, bus_id: int, ids: list[int]) -> list[SillaBus]:
    # Mismo modo que para Viaje y orden estable entre compras de varias sillas.
    return list(await session.scalars(
        select(SillaBus).where(SillaBus.id_bus == bus_id, SillaBus.id_silla.in_(ids))
        .order_by(SillaBus.id_silla).with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ))


async def get_reserva(session: AsyncSession, reserva_id: int) -> ReservaSilla | None:
    return await session.get(ReservaSilla, reserva_id)


def _ocupacion_por_silla(now: datetime):
    # La silla es del conteo/mapa y el viaje puede estar un nivel más afuera.
    # Correlacionar ambos explícitamente evita consultar otro viaje del mismo bus.
    reserva = select(ReservaSilla.estado).where(
        ReservaSilla.id_viaje == Viaje.id_viaje,
        ReservaSilla.id_silla == SillaBus.id_silla,
        _vigente(now),
    ).correlate(Viaje, SillaBus)
    vendido = select(1).where(
        Tiquete.id_viaje == Viaje.id_viaje,
        Tiquete.id_silla == SillaBus.id_silla,
        Tiquete.estado == EstadoTiquete.VENDIDO,
    ).correlate(Viaje, SillaBus).exists()
    return reserva, vendido


def silla_disponible(now: datetime):
    reserva, vendido = _ocupacion_por_silla(now)
    return and_(
        SillaBus.estado == EstadoSilla.HABILITADA,
        ~reserva.with_only_columns(1).exists(),
        ~vendido,
    )


def sillas_mapa_stmt(viaje_id: int, now: datetime):
    reserva, vendido = _ocupacion_por_silla(now)
    # El índice parcial garantiza como máximo una reserva que cumpla _vigente.
    estado_reserva = reserva.with_only_columns(case(
        (ReservaSilla.estado == EstadoReserva.CONFIRMADA, "OCUPADA"),
        else_="RESERVADA",
    )).scalar_subquery()
    estado_mapa = case(
        (SillaBus.estado != EstadoSilla.HABILITADA, "INHABILITADA"),
        (vendido, "OCUPADA"),
        else_=func.coalesce(estado_reserva, "LIBRE"),
    )
    return (
        select(SillaBus, estado_mapa.label("estado_mapa"))
        .join(Viaje, Viaje.id_bus == SillaBus.id_bus)
        .where(Viaje.id_viaje == viaje_id)
        .order_by(SillaBus.id_silla)
    )


async def mapa_ocupacion(session: AsyncSession, viaje_id: int, now: datetime) -> dict[int, str]:
    rows = await session.execute(sillas_mapa_stmt(viaje_id, now))
    return {
        silla.id_silla: estado
        for silla, estado in rows.all()
        if estado in ("OCUPADA", "RESERVADA")
    }
