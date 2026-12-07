"""Capa HTTP local de Wompi Sandbox: inicio, estado, webhook, conciliación e
incidencias.

El proveedor se consulta solo con el identificador autenticado del evento o con
el identificador indicado por un administrador, y siempre fuera de cualquier
transacción o bloqueo de base de datos. Ninguna respuesta incluye secretos,
identificadores del proveedor ni payloads completos.
"""

import json
import re
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from compartido.auth import AdminUser, CurrentUser
from compartido.config import settings
from compartido.database import SessionFactory, get_session
from compartido.enums import EstadoTiquete, RolUsuario
from compartido.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionError,
)
from pagos import repository
from pagos.wompi_client import WompiClient, WompiError
from pagos.wompi_intents import iniciar_intento
from pagos.wompi_models import (
    WompiConciliacion,
    WompiIncidencia,
    WompiIntento,
    WompiTransaccion,
)
from pagos.wompi_security import (
    MAX_EVENT_BYTES,
    _ID,
    read_event_body,
    verify_event,
    widget_integrity,
)
from pagos.wompi_settlement import ReconciliacionRequerida, conciliar
from ventas.models import Compra

router = APIRouter(prefix="/pagos/wompi", tags=["pagos"])
admin_router = APIRouter(prefix="/admin", tags=["administración"])

_REFERENCIA = re.compile(r"[A-Za-z0-9_-]{1,128}")
_MENSAJES = {
    "PENDIENTE": "Estamos esperando la confirmación del pago.",
    "EMITIDO": "Pago confirmado. Tus tiquetes están disponibles.",
    "REVISION_MANUAL": (
        "El pago fue aprobado pero no se pudieron emitir los tiquetes. "
        "Un asesor revisará el caso y la devolución."
    ),
}


class EventoNoAutenticadoError(DomainError):
    """Firma ausente o inválida; el detalle no se revela al remitente."""

    status_code = 401
    code = "evento_no_autenticado"


class EventoInvalidoError(DomainError):
    status_code = 422
    code = "evento_invalido"


class EventoDemasiadoGrandeError(DomainError):
    status_code = 413
    code = "evento_demasiado_grande"


class ProveedorNoDisponibleError(DomainError):
    status_code = 503
    code = "proveedor_no_disponible"


class IniciarRequest(BaseModel):
    id_compra: int = Field(gt=0)


class ConciliarRequest(BaseModel):
    id_externo: str

    @field_validator("id_externo")
    @classmethod
    def _identificador_del_proveedor(cls, valor: str) -> str:
        # Mismo formato que el adaptador; el cuerpo no aporta importe ni estado.
        if len(valor) > 128 or not _ID.fullmatch(valor):
            raise ValueError("El identificador externo no tiene el formato del proveedor")
        return valor


class InicioOut(BaseModel):
    id_compra: int
    referencia: str
    monto_centavos: int
    moneda: str
    llave_publica: str
    firma_integridad: str
    entorno: Literal["sandbox"] = "sandbox"


class TicketOut(BaseModel):
    codigo_tiquete: str
    id_silla: int
    estado: str


class EstadoOut(BaseModel):
    id_compra: int
    referencia: str
    estado_financiero: str
    estado_operativo: str
    mensaje: str
    tickets: list[TicketOut]


class ConciliacionOut(BaseModel):
    resultado: str
    id_compra: int
    referencia: str


class IncidenciaOut(BaseModel):
    id_incidencia: int
    id_compra: int
    referencia: str
    id_externo: str | None
    monto_centavos: int
    motivo: str
    estado: str
    creado_en: datetime


@router.post(
    "/iniciar",
    response_model=InicioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Iniciar el Widget de Wompi Sandbox para una compra propia",
)
async def iniciar(
    data: IniciarRequest,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> InicioOut:
    if not settings.wompi_enabled:
        raise ConflictError("La integración de pagos Wompi está deshabilitada")
    # La referencia queda persistida antes de entregar los parámetros del Widget.
    intento = await iniciar_intento(session, user, data.id_compra)
    try:
        firma = widget_integrity(
            intento.referencia, intento.monto_centavos, settings.wompi_integrity_secret
        )
    except ValueError as exc:
        raise ConflictError("La configuración de Wompi no permite iniciar el pago") from exc
    return InicioOut(
        id_compra=intento.id_compra,
        referencia=intento.referencia,
        monto_centavos=intento.monto_centavos,
        moneda=intento.moneda,
        llave_publica=settings.wompi_public_key,
        firma_integridad=firma,
    )


@router.get(
    "/estado/{id_compra}",
    response_model=EstadoOut,
    summary="Consultar el estado del intento Wompi de una compra propia",
)
async def estado(
    id_compra: int,
    user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> EstadoOut:
    intento = await session.scalar(
        select(WompiIntento)
        .where(WompiIntento.id_compra == id_compra)
        .order_by(WompiIntento.id_intento.desc())
        .limit(1)
    )
    if intento is None:
        raise NotFoundError("La compra no tiene un intento de pago Wompi")
    compra = await session.get(Compra, id_compra)
    if compra is None:
        raise NotFoundError("Compra no encontrada")
    if compra.id_usuario != user.id_usuario and user.rol != RolUsuario.ADMINISTRADOR:
        raise PermissionError("No tienes permiso para consultar este pago")
    emitidos = [
        TicketOut(codigo_tiquete=tiquete.codigo_tiquete, id_silla=tiquete.id_silla,
                  estado=tiquete.estado.value)
        for tiquete in await repository.get_tiquetes_compra(session, id_compra)
        if tiquete.estado == EstadoTiquete.VENDIDO
    ]
    return EstadoOut(
        id_compra=id_compra,
        referencia=intento.referencia,
        estado_financiero=intento.estado_financiero,
        estado_operativo=intento.estado_operativo,
        mensaje=_MENSAJES[intento.estado_operativo],
        tickets=emitidos,
    )


def _referencia_del_evento(body: bytes) -> str:
    """Clasificar un evento no confiable antes de autenticarlo.

    Solo decide el código de respuesta: la ausencia, el ambiente y las
    propiedades firmadas se validan después con ``verify_event``.
    """
    try:
        evento = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise EventoInvalidoError("Evento inválido") from exc
    if (
        not isinstance(evento, dict)
        or evento.get("environment") != "test"
        or evento.get("event") != "transaction.updated"
        or not isinstance(evento.get("signature"), dict)
        or "timestamp" not in evento
    ):
        raise EventoInvalidoError("Evento inválido")
    data = evento.get("data")
    transaccion = data.get("transaction") if isinstance(data, dict) else None
    if not isinstance(transaccion, dict) or not isinstance(transaccion.get("id"), str):
        raise EventoInvalidoError("Evento inválido")
    referencia = transaccion.get("reference")
    if not isinstance(referencia, str) or not _REFERENCIA.fullmatch(referencia):
        raise EventoInvalidoError("Evento inválido")
    return referencia


@router.post(
    "/webhook",
    summary="Recibir la confirmación de una transacción de Wompi Sandbox",
)
async def webhook(request: Request) -> dict[str, bool]:
    if not settings.wompi_enabled:
        raise NotFoundError("Recurso no encontrado")
    secreto = settings.wompi_events_secret
    if not secreto:
        raise ProveedorNoDisponibleError("La verificación de eventos no está configurada")
    declarado = request.headers.get("content-length")
    if declarado is not None:
        try:
            excesivo = int(declarado) > MAX_EVENT_BYTES
        except ValueError:
            excesivo = False
        if excesivo:
            raise EventoDemasiadoGrandeError("El evento supera el tamaño permitido")
    try:
        body = await read_event_body(request.stream())
    except ValueError as exc:
        raise EventoInvalidoError("Evento inválido") from exc
    referencia = _referencia_del_evento(body)
    try:
        evento = verify_event(
            body, secreto, checksum=request.headers.get("x-event-checksum")
        )
    except ValueError as exc:
        raise EventoNoAutenticadoError("Evento no autenticado") from exc

    # La referencia del evento solo localiza nuestro propio intento; el
    # identificador usado contra el proveedor es el firmado.
    async with SessionFactory() as session:
        fila = (
            await session.execute(
                select(WompiIntento.referencia).where(
                    WompiIntento.referencia == referencia
                )
            )
        ).first()
    if fila is None:
        raise NotFoundError("No hay un intento registrado para la referencia")

    try:
        cliente = WompiClient(settings.wompi_private_key, settings.wompi_timeout_seconds)
        transaccion = await cliente.get_transaction(evento.transaction_id)
    except WompiError as exc:
        raise ProveedorNoDisponibleError(
            "El proveedor no confirmó la transacción; reintente"
        ) from exc
    if transaccion.reference != fila[0]:
        raise ProveedorNoDisponibleError("La transacción no coincide con el intento registrado")

    try:
        await conciliar(SessionFactory, transaccion)
    except ReconciliacionRequerida as exc:
        raise NotFoundError("No hay un intento registrado para la transacción") from exc
    except ConflictError as exc:
        raise ProveedorNoDisponibleError(
            "El resultado del proveedor no es procesable; reintente"
        ) from exc
    return {"recibido": True}


def _incidencias_query(estado: str | None):
    # El identificador y el importe son los del cobro que motivó la incidencia.
    consulta = (
        select(
            WompiIncidencia,
            WompiIntento.id_compra,
            WompiIntento.referencia,
            WompiTransaccion.id_externo,
            func.coalesce(WompiTransaccion.monto_centavos, WompiIntento.monto_centavos),
        )
        .join(WompiIntento, WompiIntento.id_intento == WompiIncidencia.id_intento)
        .join(
            WompiTransaccion,
            and_(
                WompiTransaccion.id_intento == WompiIncidencia.id_intento,
                WompiTransaccion.id_transaccion == WompiIncidencia.id_transaccion,
            ),
        )
        .order_by(WompiIncidencia.creado_en.desc(), WompiIncidencia.id_incidencia.desc())
    )
    if estado is not None:
        consulta = consulta.where(WompiIncidencia.estado == estado)
    return consulta


@admin_router.post(
    "/wompi/conciliar",
    response_model=ConciliacionOut,
    summary="Conciliar una transacción Wompi por su identificador externo",
)
async def conciliar_administrativa(data: ConciliarRequest, user: AdminUser) -> ConciliacionOut:
    if not settings.wompi_enabled:
        raise ConflictError("La integración de pagos Wompi está deshabilitada")
    # La consulta externa se hace sin sesión ni bloqueo de base de datos abiertos.
    try:
        cliente = WompiClient(settings.wompi_private_key, settings.wompi_timeout_seconds)
        transaccion = await cliente.get_transaction(data.id_externo)
    except WompiError as exc:
        raise ProveedorNoDisponibleError(
            "El proveedor no confirmó la transacción; reintente"
        ) from exc
    if transaccion.id != data.id_externo or transaccion.currency != "COP":
        raise ProveedorNoDisponibleError(
            "El proveedor no confirmó la transacción; reintente"
        )

    async with SessionFactory() as session:
        intento = await session.scalar(select(WompiIntento).where(
            WompiIntento.referencia == transaccion.reference
        ))
        if intento is None:
            raise NotFoundError("No hay un intento registrado para la transacción")
        if transaccion.amount_in_cents != intento.monto_centavos:
            raise ProveedorNoDisponibleError(
                "El importe observado no coincide con el intento; reintente"
            )
        id_intento, id_compra, referencia = (
            intento.id_intento, intento.id_compra, intento.referencia
        )

    try:
        resultado = await conciliar(SessionFactory, transaccion)
    except ConflictError as exc:
        raise ProveedorNoDisponibleError(
            "El resultado del proveedor no es procesable; reintente"
        ) from exc
    # Una fila de auditoría por solicitud exitosa; el efecto financiero es único.
    async with SessionFactory() as session, session.begin():
        session.add(WompiConciliacion(
            id_intento=id_intento, id_externo=transaccion.id,
            id_admin=user.id_usuario, resultado=resultado,
        ))
    return ConciliacionOut(resultado=resultado, id_compra=id_compra, referencia=referencia)


@admin_router.get(
    "/incidencias-financieras",
    response_model=list[IncidenciaOut],
    summary="Consultar las incidencias financieras de Wompi (solo lectura)",
)
async def incidencias_financieras(
    user: AdminUser,
    session: AsyncSession = Depends(get_session),
    estado: Annotated[Literal["PENDIENTE", "RESUELTA"] | None, Query()] = None,
) -> list[IncidenciaOut]:
    filas = await session.execute(_incidencias_query(estado))
    return [
        IncidenciaOut(
            id_incidencia=incidencia.id_incidencia,
            id_compra=id_compra,
            referencia=referencia,
            id_externo=externo,
            monto_centavos=monto,
            motivo=incidencia.motivo,
            estado=incidencia.estado,
            creado_en=incidencia.creado_en,
        )
        for incidencia, id_compra, referencia, externo, monto in filas.all()
    ]
