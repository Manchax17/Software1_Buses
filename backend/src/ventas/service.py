"""Reglas de reservas temporales y consulta de compras y tiquetes."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from compartido import utils
from compartido.database import SessionFactory
from compartido.enums import (
    EstadoCompra,
    EstadoPago,
    EstadoReserva,
    EstadoSilla,
    EstadoViaje,
    RolUsuario,
)
from compartido.exceptions import ConflictError, NotFoundError, PermissionError
from despacho.schemas import SillaMapaOut
from pagos.models import Pago
from pagos.repository import get_compra_con_reservas, get_pago_por_compra, get_reservas_compra
from pagos.wompi_models import WompiIntento
from usuarios.models import Usuario
from ventas import repository
from ventas.models import Compra, Pasajero, ReservaSilla
from ventas.schemas import (
    AbandonoOut,
    CompraCreate,
    CompraOut,
    CompraPendienteOut,
    PasajeroOut,
    ReservaOut,
    TiqueteOut,
)

# F4.1: clave del bloqueo consultivo por usuario; la libera el commit o el rollback.
BLOQUEO_COMPRA_USUARIO = 7311

# Estados de intento Wompi que aún pueden cobrarse (Caso C, D y G).
ESTADOS_INTENTO_VIVO = ("PENDIENTE", "APROBADO", "CONCILIACION_MANUAL")


class CompraActivaExistente(ConflictError):
    """El usuario ya tiene una compra con reservas vigentes (C3)."""

    code = "compra_activa_existente"


class AbandonoNoSeguro(ConflictError):
    """Existe actividad financiera que impide liberar las sillas (C2)."""

    code = "abandono_no_seguro"


def _autorizar(compra: Compra, user: Usuario) -> None:
    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No tienes permiso para consultar esta compra")


async def _compra_out(session: AsyncSession, compra: Compra) -> CompraOut:
    reservas = sorted(compra.reservas, key=lambda reserva: reserva.id_reserva)
    if not reservas:
        raise ConflictError("La compra no tiene reservas asociadas")
    viaje = await repository.get_viaje(session, reservas[0].id_viaje)
    sillas = await repository.get_sillas_viaje(session, viaje.id_viaje, viaje.id_bus)
    return CompraOut(
        id_compra=compra.id_compra, id_usuario=compra.id_usuario,
        fecha_hora=compra.fecha_hora, total=compra.total, estado=compra.estado,
        id_viaje=reservas[0].id_viaje,
        pasajeros=[PasajeroOut.model_validate(p) for p in sorted(compra.pasajeros, key=lambda p: p.id_pasajero)],
        reservas=[ReservaOut(
            id_reserva=r.id_reserva, id_viaje=r.id_viaje, id_silla=r.id_silla,
            numero_silla=sillas[r.id_silla].numero if r.id_silla in sillas else None,
            estado=r.estado, fecha_hora_expiracion=r.fecha_hora_expiracion,
        ) for r in reservas],
    )


async def crear_compra(session: AsyncSession, user: Usuario, data: CompraCreate) -> CompraOut:
    """Confirmar compra y reservas juntas, incluso con el autobegin de autenticación."""
    try:
        # F4.1: primera sentencia de la transacción. Serializa la creación de
        # compras del mismo usuario sin índice único sobre estado (S8).
        await session.execute(
            text("SELECT pg_advisory_xact_lock(CAST(:clave AS integer), CAST(:usuario AS integer))"),
            {"clave": BLOQUEO_COMPRA_USUARIO, "usuario": user.id_usuario},
        )
        viaje = await repository.get_viaje(session, data.id_viaje, bloquear=True)
        if viaje is None:
            raise NotFoundError("Viaje no encontrado")
        if viaje.estado != EstadoViaje.PROGRAMADO:
            raise ConflictError("El viaje debe estar PROGRAMADO")
        ids = [p.id_silla for p in data.pasajeros]
        sillas = await repository.bloquear_sillas(session, viaje.id_bus, ids)
        corte_expiracion = datetime.now(UTC)
        if viaje.fecha_hora_salida <= corte_expiracion:
            raise ConflictError("El viaje ya inició")
        if len(sillas) != len(ids) or any(s.estado != EstadoSilla.HABILITADA for s in sillas):
            raise ConflictError("Las sillas deben estar habilitadas y pertenecer al bus del viaje")
        # F2 y F4.2: una sola pasada global y ordenada del vencimiento perezoso,
        # después de bloquear viaje y sillas para conservar el orden documentado
        # viaje → compra (S8). Antes se tomaban dos conjuntos acotados en orden
        # opuesto —las compras del usuario y todas las del viaje destino— y dos
        # usuarios con compras vencidas cruzadas se bloqueaban mutuamente. El
        # planificador recorre este mismo orden ascendente de id_compra, así que
        # un único conjunto ordenado no forma ciclo.
        await repository.expirar_reservas_vencidas(session, None, corte_expiracion)
        # F4.3 y C1: la compra activa se decide con la hora real, no con el corte
        # anterior. Mientras esta petición esperaba los bloqueos de viaje y sillas
        # pueden haber vencido reservas propias; contarlas como activas bloquearía
        # una compra nueva legítima con 409 (R3-001/R4-001).
        ahora_compra_activa = datetime.now(UTC)
        activa = await repository.get_compra_activa(
            session, user.id_usuario, ahora_compra_activa
        )
        if activa is not None:
            raise CompraActivaExistente(
                f"Ya tienes una compra pendiente (id {activa.id_compra}). "
                "Continúa con el pago o abandónala antes de crear otra"
            )
        # Usar el mismo corte para no dar por libres reservas que no se expiraron.
        ocupadas = await repository.sillas_ocupadas(session, viaje.id_viaje, ids, corte_expiracion)
        # Expirar reservas puede esperar a que otra transacción libere una compra.
        now = datetime.now(UTC)
        if viaje.fecha_hora_salida <= now:
            raise ConflictError("El viaje ya inició")
        if ocupadas:
            raise ConflictError("Una o más sillas ya están reservadas u ocupadas")
        compra = Compra(
            id_usuario=user.id_usuario, fecha_hora=now,
            total=viaje.ruta.tarifa_base * len(ids), estado=EstadoCompra.PENDIENTE_PAGO,
            pasajeros=[Pasajero(nombre=p.nombre, documento=p.documento) for p in data.pasajeros],
            reservas=[ReservaSilla(
                id_viaje=viaje.id_viaje, id_silla=id_silla, estado=EstadoReserva.ACTIVA,
                fecha_hora_reserva=now, fecha_hora_expiracion=now + timedelta(minutes=10),
            ) for id_silla in ids],
        )
        session.add(compra)
        await session.flush()
        response = await _compra_out(session, compra)
        await session.commit()
        return response
    except IntegrityError as exc:
        await session.rollback()
        # Los índices parciales son una segunda barrera contra la sobreventa.
        if 'uq_reserva_silla_activa_confirmada' in str(exc.orig):
            raise ConflictError("Una o más sillas ya están reservadas") from exc
        raise
    except Exception:
        await session.rollback()
        raise


async def obtener_compra(session: AsyncSession, compra_id: int, user: Usuario) -> CompraOut:
    compra = await repository.get_compra(session, compra_id)
    if compra is None:
        raise NotFoundError("Compra no encontrada")
    _autorizar(compra, user)
    try:
        for viaje_id in sorted({r.id_viaje for r in compra.reservas}):
            await repository.expirar_reservas_vencidas(session, viaje_id, datetime.now(UTC))
        compra = await repository.get_compra(session, compra_id)
        response = await _compra_out(session, compra)
        await session.commit()
        return response
    except Exception:
        await session.rollback()
        raise


async def _actividad_financiera(
    session: AsyncSession, compra_id: int
) -> tuple[Pago | None, list[WompiIntento]]:
    """Estado almacenado de la compra; nunca se consulta la pasarela aquí (F1)."""
    return (
        await get_pago_por_compra(session, compra_id),
        await repository.get_intentos_wompi(session, compra_id),
    )


def _estado_financiero(pago: Pago | None, intentos: list[WompiIntento]) -> str | None:
    """Resumen financiero del C1 a partir de la actividad ya persistida."""
    estados = {intento.estado_financiero for intento in intentos}
    if (pago is not None and pago.estado == EstadoPago.APROBADO) or "APROBADO" in estados:
        return "APROBADO"
    if "CONCILIACION_MANUAL" in estados:
        return "CONCILIACION_MANUAL"
    if (pago is not None and pago.estado == EstadoPago.PENDIENTE) or "PENDIENTE" in estados:
        return "PENDIENTE"
    if pago is not None and pago.estado == EstadoPago.RECHAZADO:
        return "RECHAZADO"
    return None


async def _evaluar_abandono(
    session: AsyncSession,
    compra: Compra,
    reservas: list[ReservaSilla],
    ahora: datetime,
) -> tuple[bool, str | None, str | None]:
    """F1: evaluación única de abandono, compartida por C1 y C2.

    Devuelve ``(puede_abandonar, motivo_no_abandonable, estado_financiero)``: es
    la única fuente de esos campos del C1 y de la decisión del abandono. La
    primera regla que aplica decide y la negativa es siempre segura: no se abre
    ninguna petición HTTP externa con bloqueos de PostgreSQL tomados.
    """
    pago, intentos = await _actividad_financiera(session, compra.id_compra)
    estado_financiero = _estado_financiero(pago, intentos)
    if compra.estado == EstadoCompra.ABANDONADA:
        return False, "La compra ya había sido abandonada", estado_financiero
    if compra.estado in (EstadoCompra.EXPIRADA, EstadoCompra.RECHAZADA):
        return (
            False,
            "La compra ya no está activa y sus sillas ya están disponibles",
            estado_financiero,
        )
    if (
        compra.estado == EstadoCompra.PAGADA
        or any(reserva.estado == EstadoReserva.CONFIRMADA for reserva in reservas)
        or await repository.compra_tiene_tiquete_vendido(session, compra.id_compra)
    ):
        pagada = "La compra ya fue pagada. Usa la cancelación de tiquetes"
        return False, pagada, estado_financiero
    if pago is not None and pago.estado == EstadoPago.APROBADO:
        return False, "La compra ya fue pagada. Usa la cancelación de tiquetes", estado_financiero
    if any(intento.abierto or intento.estado_financiero in ESTADOS_INTENTO_VIVO
           for intento in intentos):
        return False, (
            "La referencia de pago externa todavía puede cobrarse: las sillas se "
            "conservan hasta la expiración de la reserva"
        ), estado_financiero
    if pago is not None and pago.estado == EstadoPago.PENDIENTE:
        return False, "Hay un pago en curso", estado_financiero
    activas = [reserva for reserva in reservas if reserva.estado == EstadoReserva.ACTIVA]
    # Sin reservas ACTIVA no hay silla retenida: el abandono no puede perder nada.
    if activas and all(reserva.fecha_hora_expiracion <= ahora for reserva in activas):
        return (
            False,
            "Las reservas vencieron: la compra se libera por vencimiento",
            estado_financiero,
        )
    return True, None, estado_financiero


async def _compra_pendiente_out(
    session: AsyncSession, compra: Compra, ahora: datetime
) -> CompraPendienteOut:
    base = await _compra_out(session, compra)
    reservas = sorted(compra.reservas, key=lambda reserva: reserva.id_reserva)
    viaje = await repository.get_viaje(session, base.id_viaje)
    origen, destino = await repository.get_nombres_ruta(session, viaje.id_ruta)
    activas = [reserva for reserva in reservas if reserva.estado == EstadoReserva.ACTIVA]
    puede_abandonar, motivo, estado_financiero = await _evaluar_abandono(
        session, compra, reservas, ahora
    )
    return CompraPendienteOut(
        **base.model_dump(),
        origen=origen,
        destino=destino,
        fecha_hora_salida=viaje.fecha_hora_salida,
        fecha_hora_expiracion=min(
            reserva.fecha_hora_expiracion for reserva in (activas or reservas)
        ),
        estado_financiero=estado_financiero,
        puede_continuar=(
            compra.estado == EstadoCompra.PENDIENTE_PAGO
            and viaje.estado == EstadoViaje.PROGRAMADO
            and viaje.fecha_hora_salida > ahora
            and any(
                reserva.estado == EstadoReserva.ACTIVA
                and reserva.fecha_hora_expiracion > ahora
                for reserva in reservas
            )
        ),
        puede_abandonar=puede_abandonar,
        motivo_no_abandonable=motivo,
    )


async def obtener_compra_pendiente(
    session: AsyncSession, user: Usuario
) -> CompraPendienteOut | None:
    """Compra activa del usuario autenticado (C1); nunca responde 404."""
    try:
        await repository.expirar_reservas_vencidas(
            session, None, datetime.now(UTC), usuario_id=user.id_usuario
        )
        ahora = datetime.now(UTC)
        compra = await repository.get_compra_activa(session, user.id_usuario, ahora)
        if compra is None:
            await session.commit()
            return None
        response = await _compra_pendiente_out(session, compra, ahora)
        # El vencimiento perezoso sólo marca reservas ya vencidas: nunca extiende
        # fecha_hora_expiracion, así que confirmarlo no reinicia el temporizador.
        await session.commit()
        return response
    except Exception:
        await session.rollback()
        raise


async def abandonar_compra(session: AsyncSession, compra_id: int, user: Usuario) -> AbandonoOut:
    """Abandonar una compra no completada y liberar sus sillas (C2, F1, F3).

    Orden de bloqueos: compra FOR UPDATE → reserva_silla FOR UPDATE → lectura de
    pago e intentos. No se toma el bloqueo consultivo (F4.5) ni se ejecuta una
    pasada global de vencimiento: el punto de serialización es la fila de la
    compra y el vencimiento se aplica acotado a ella, sin bloquear filas ajenas.
    Sin reembolsos, transacciones ni tiquetes, y sin borrar filas. Toda salida
    correcta —repetición idempotente, compra ya terminal o abandono real— pasa
    por el único commit del final, de modo que ninguna pierde sus escrituras ni
    retiene bloqueos hasta el cierre de la sesión.
    """
    try:
        compra = await get_compra_con_reservas(session, compra_id, bloquear=True)
        if compra is None or (
            compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR
        ):
            # Mismo criterio de propiedad que obtener_compra, sin filtrar existencia.
            raise NotFoundError("Compra no encontrada")
        reservas = await get_reservas_compra(session, compra_id, bloquear=True)
        ahora = datetime.now(UTC)
        # F2: vencimiento acotado a esta compra, ya con sus filas bloqueadas. Es la
        # misma regla del planificador —reservas ACTIVA vencidas → EXPIRADA y
        # compra PENDIENTE_PAGO sin reservas vigentes → EXPIRADA— sin tocar filas
        # ajenas ni invertir el orden de bloqueos de crear_compra.
        activas = [reserva for reserva in reservas if reserva.estado == EstadoReserva.ACTIVA]
        if (
            compra.estado == EstadoCompra.PENDIENTE_PAGO
            and activas
            and all(reserva.fecha_hora_expiracion <= ahora for reserva in activas)
        ):
            for reserva in activas:
                reserva.estado = EstadoReserva.EXPIRADA
            compra.estado = EstadoCompra.EXPIRADA
        if compra.estado == EstadoCompra.ABANDONADA:
            # Repetición idempotente: no se escribe nada y las sillas ya no se retienen.
            respuesta = AbandonoOut(
                id_compra=compra.id_compra,
                estado=compra.estado,
                abandonada=True,
                sillas_liberadas=[],
                fecha_hora_abandono=compra.fecha_hora_abandono,
                mensaje="La compra ya estaba abandonada y sus sillas siguen disponibles",
            )
        elif compra.estado in (EstadoCompra.EXPIRADA, EstadoCompra.RECHAZADA):
            # S7 Caso B: la compra ya es terminal y sus sillas ya están libres. Se
            # responde 200 sin liberar nada, conservando el historial financiero.
            respuesta = AbandonoOut(
                id_compra=compra.id_compra,
                estado=compra.estado,
                abandonada=False,
                sillas_liberadas=[],
                fecha_hora_abandono=compra.fecha_hora_abandono,
                mensaje="La compra ya no está activa y sus sillas ya están disponibles",
            )
        else:
            puede_abandonar, motivo, _ = await _evaluar_abandono(session, compra, reservas, ahora)
            if not puede_abandonar:
                raise AbandonoNoSeguro(motivo)
            liberadas = [
                reserva.id_silla for reserva in reservas if reserva.estado == EstadoReserva.ACTIVA
            ]
            for reserva in reservas:
                if reserva.estado == EstadoReserva.ACTIVA:
                    reserva.estado = EstadoReserva.LIBERADA
            compra.estado = EstadoCompra.ABANDONADA
            compra.fecha_hora_abandono = ahora
            respuesta = AbandonoOut(
                id_compra=compra.id_compra,
                estado=compra.estado,
                abandonada=True,
                sillas_liberadas=liberadas,
                fecha_hora_abandono=compra.fecha_hora_abandono,
                mensaje="La compra fue abandonada y sus sillas vuelven a estar disponibles",
            )
        # Punto único de confirmación: las tres salidas correctas escriben aquí.
        await session.commit()
        return respuesta
    except Exception:
        await session.rollback()
        raise


def _tiquete_out(row: tuple) -> TiqueteOut:
    t, pasajero, silla, viaje, ruta, compra, origen, destino, cancelacion = row
    return TiqueteOut(
        id_tiquete=t.id_tiquete, codigo_tiquete=t.codigo_tiquete,
        id_compra=t.id_compra, id_viaje=t.id_viaje, id_pasajero=t.id_pasajero,
        nombre_pasajero=pasajero.nombre, documento_pasajero=pasajero.documento,
        id_silla=t.id_silla, numero_silla=silla.numero, precio=t.precio,
        estado=t.estado, emitido_en=t.emitido_en, origen=origen, destino=destino,
        fecha_hora_salida=viaje.fecha_hora_salida, fecha_hora_llegada=viaje.fecha_hora_llegada,
        fecha_cancelacion=cancelacion.fecha_hora if cancelacion else None,
        porcentaje_reembolso=cancelacion.porcentaje_reembolso if cancelacion else None,
        monto_reembolso=cancelacion.monto_reembolso if cancelacion else None,
    )


async def mis_tiquetes(session: AsyncSession, user: Usuario) -> list[TiqueteOut]:
    return [_tiquete_out(row) for row in await repository.get_tiquetes_usuario(session, user.id_usuario)]


async def obtener_tiquete(session: AsyncSession, tiquete_id: int, user: Usuario) -> TiqueteOut:
    row = await repository.get_tiquete(session, tiquete_id)
    if row is None:
        raise NotFoundError("Tiquete no encontrado")
    _autorizar(row[5], user)
    return _tiquete_out(row)


async def consultar_disponibilidad(session: AsyncSession, viaje_id: int) -> list[SillaMapaOut]:
    viaje = await repository.get_viaje(session, viaje_id)
    if viaje is None:
        raise NotFoundError("Viaje no encontrado")
    sillas = await repository.get_sillas_viaje(session, viaje_id, viaje.id_bus)
    ocupacion = await repository.mapa_ocupacion(session, viaje_id, utils.utc_now())
    return [SillaMapaOut(
        id_silla=s.id_silla, numero=s.numero,
        estado='INHABILITADA' if s.estado != EstadoSilla.HABILITADA else ocupacion.get(s.id_silla, 'LIBRE'),
    ) for s in sillas.values()]


async def obtener_reserva(session: AsyncSession, reserva_id: int, user: Usuario) -> ReservaOut:
    reserva = await repository.get_reserva(session, reserva_id)
    if reserva is None:
        raise NotFoundError("Reserva no encontrada")
    compra = await obtener_compra(session, reserva.id_compra, user)
    return next(r for r in compra.reservas if r.id_reserva == reserva_id)


async def expire_reservations(session: AsyncSession | None = None) -> int:
    if session is None:
        async with SessionFactory() as own_session:
            return await expire_reservations(own_session)
    try:
        total = await repository.expirar_reservas_vencidas(session, None, datetime.now(UTC))
        await session.commit()
        return total
    except Exception:
        await session.rollback()
        raise


# Nombres de la guía; se conservan también los contratos del router y del job.
crear_reserva = crear_compra
listar_mis_tiquetes = mis_tiquetes
expirar_reservas_vencidas = expire_reservations
