"""Capa HTTP de Wompi Sandbox: inicio, estado, webhook, incidencias y reembolsos.

El proveedor se sustituye por un doble local; nunca se abre la red, ni AWS.
"""

import asyncio
import hashlib
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from pagos import wompi_api
from pagos.models import TransaccionPago
from pagos.wompi_client import Transaction, WompiError
from pagos.wompi_models import (
    WompiIncidencia,
    WompiIntento,
    WompiObligacionReembolso,
    WompiTransaccion,
)
from test_trip_availability_postgres import (
    age_hold,
    api,
    body,
    buy,
    db,
    fleet,
    now,
    pay,
    postgres18,
)

pytestmark = pytest.mark.integration

EVENTOS = "test_events_sandbox"
INTEGRIDAD = "test_integrity_sandbox"
PUBLICA = "pub_test_sandbox"
PRIVADA = "prv_test_sandbox"
TIMESTAMP = 1_700_000_000
# total de una silla = tarifa base 42750.35; 90 % redondeado a centavos.
MONTO_90_CENTAVOS = 3_847_532
WEBHOOK = "/api/pagos/wompi/webhook"
INCIDENCIAS = "/api/admin/incidencias-financieras"


@pytest.fixture
def wompi(monkeypatch, db):
    """Activar Sandbox con doble del proveedor y sesiones de la base aislada."""
    for campo, valor in (
        ("wompi_enabled", True),
        ("wompi_public_key", PUBLICA),
        ("wompi_private_key", PRIVADA),
        ("wompi_integrity_secret", INTEGRIDAD),
        ("wompi_events_secret", EVENTOS),
    ):
        monkeypatch.setattr(wompi_api.settings, campo, valor)
    monkeypatch.setattr(wompi_api, "SessionFactory", db)
    estado = SimpleNamespace(proveedor={}, llamadas=[])

    class Cliente:
        def __init__(self, private_key, timeout=10):
            estado.clave, estado.timeout = private_key, timeout

        async def get_transaction(self, transaction_id):
            estado.llamadas.append(transaction_id)
            valor = estado.proveedor.get(transaction_id)
            if isinstance(valor, BaseException):
                raise valor
            if valor is None:
                raise WompiError("proveedor no disponible")
            return valor

    monkeypatch.setattr(wompi_api, "WompiClient", Cliente)
    return estado


def evento(transaction_id, referencia, monto, *, status="APPROVED", environment="test",
           timestamp=TIMESTAMP, secret=EVENTOS,
           propiedades=("transaction.id", "transaction.status", "transaction.amount_in_cents")):
    valores = {"transaction.id": transaction_id, "transaction.status": status,
               "transaction.amount_in_cents": monto}
    firma = hashlib.sha256(
        ("".join(str(valores[p]) for p in propiedades) + str(timestamp) + secret).encode()
    ).hexdigest()
    cuerpo = json.dumps({
        "event": "transaction.updated",
        "environment": environment,
        "data": {"transaction": {"id": transaction_id, "reference": referencia,
                                 "status": status, "amount_in_cents": monto}},
        "timestamp": timestamp,
        "signature": {"properties": list(propiedades), "checksum": firma},
    }).encode()
    return cuerpo, firma


async def webhook(api, cuerpo, firma):
    headers = {"content-type": "application/json"}
    if firma is not None:
        headers["X-Event-Checksum"] = firma
    return await api.post(WEBHOOK, content=cuerpo, headers=headers)


async def iniciar(api, headers, compra, status=201):
    respuesta = await api.post("/api/pagos/wompi/iniciar", headers=headers,
                               json={"id_compra": compra})
    return body(respuesta, status)


async def compra_pendiente(api, fleet, seats=1, **kwargs):
    trip = await fleet.trip(**kwargs)
    compra = body(await buy(api, fleet.buyer, trip, fleet.seats[:seats]), 201)["id_compra"]
    return compra, trip


def aprobado(wompi, id_externo, referencia, monto, *, status="APPROVED",
             reference=None, amount=None):
    wompi.proveedor[id_externo] = Transaction(
        id_externo, referencia if reference is None else reference, status,
        monto if amount is None else amount, "COP",
    )


async def test_iniciar_deshabilitado_responde_409(monkeypatch, db, api, fleet):
    monkeypatch.setattr(wompi_api.settings, "wompi_enabled", False)
    compra, _ = await compra_pendiente(api, fleet)
    respuesta = await api.post("/api/pagos/wompi/iniciar", headers=fleet.buyer,
                               json={"id_compra": compra})
    assert body(respuesta, 409) == {
        "code": "conflicto",
        "detail": "La integración de pagos Wompi está deshabilitada",
    }
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiIntento)) == 0


async def test_iniciar_autoriza_solo_al_dueno(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    assert body(await api.post("/api/pagos/wompi/iniciar", headers=fleet.other,
                               json={"id_compra": compra}), 403)["code"] == "sin_permiso"
    datos = await iniciar(api, fleet.buyer, compra)
    assert datos["id_compra"] == compra
    assert datos["monto_centavos"] == 4_275_035
    assert datos["moneda"] == "COP"
    assert datos["entorno"] == "sandbox"
    assert datos["llave_publica"] == PUBLICA
    assert set(datos) == {"id_compra", "referencia", "monto_centavos", "moneda",
                          "llave_publica", "firma_integridad", "entorno"}
    texto = json.dumps(datos)
    assert PRIVADA not in texto and INTEGRIDAD not in texto and EVENTOS not in texto
    assert wompi.llamadas == []


async def test_firma_de_integridad_coincide_con_la_concatenacion_oficial(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    esperada = hashlib.sha256(
        f"{datos['referencia']}{datos['monto_centavos']}COP{INTEGRIDAD}".encode()
    ).hexdigest()
    assert datos["firma_integridad"] == esperada


async def test_inicio_duplicado_y_concurrente_conserva_una_referencia(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    primero = await iniciar(api, fleet.buyer, compra)
    segundo = await iniciar(api, fleet.buyer, compra)
    assert primero["referencia"] == segundo["referencia"]
    async with asyncio.timeout(20), asyncio.TaskGroup() as grupo:
        tareas = [grupo.create_task(iniciar(api, fleet.buyer, compra)) for _ in range(2)]
    assert {tarea.result()["referencia"] for tarea in tareas} == {primero["referencia"]}
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiIntento)) == 1
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 0


async def test_estado_autoriza_y_explica_el_resultado(api, db, fleet, wompi, now):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    ruta = f"/api/pagos/wompi/estado/{compra}"
    assert body(await api.get(ruta, headers=fleet.buyer)) == {
        "id_compra": compra,
        "referencia": datos["referencia"],
        "estado_financiero": "PENDIENTE",
        "estado_operativo": "PENDIENTE",
        "mensaje": "Estamos esperando la confirmación del pago.",
        "tickets": [],
    }
    assert body(await api.get(ruta, headers=fleet.admin))["referencia"] == datos["referencia"]
    respuesta = await api.get(ruta, headers=fleet.other)
    assert body(respuesta, 403)["code"] == "sin_permiso"
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    assert body(await api.get(ruta, headers=fleet.buyer)) == {
        "id_compra": compra,
        "referencia": datos["referencia"],
        "estado_financiero": "APROBADO",
        "estado_operativo": "EMITIDO",
        "mensaje": "Pago confirmado. Tus tiquetes están disponibles.",
        "tickets": [{
            "codigo_tiquete": body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))[0][
                "codigo_tiquete"],
            "id_silla": fleet.seats[0],
            "estado": "VENDIDO",
        }],
    }
    sin_intento, _ = await compra_pendiente(api, fleet, departure=now + timedelta(days=9))
    respuesta = await api.get(f"/api/pagos/wompi/estado/{sin_intento}", headers=fleet.buyer)
    assert body(respuesta, 404)["code"] == "no_encontrado"


async def test_webhook_rechaza_firma_invalida_y_eventos_malformados(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    cuerpo, _ = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    rechazo = await webhook(api, cuerpo, "0" * 64)
    assert body(rechazo, 401) == {"code": "evento_no_autenticado", "detail": "Evento no autenticado"}
    sin_checksum = json.loads(cuerpo)
    del sin_checksum["signature"]["checksum"]
    assert body(await webhook(api, json.dumps(sin_checksum).encode(), None), 401)["code"] == (
        "evento_no_autenticado"
    )
    assert body(await webhook(api, b"no-es-json", None), 422)["code"] == "evento_invalido"
    assert body(await webhook(api, b"{}", None), 422)["code"] == "evento_invalido"
    grande = b"{" + b" " * 66_000 + b"}"
    assert body(await webhook(api, grande, None), 413)["code"] == "evento_demasiado_grande"
    otro_ambiente, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"],
                                  environment="prod")
    assert body(await webhook(api, otro_ambiente, firma), 422)["code"] == "evento_invalido"
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 0


async def test_webhook_desconocido_responde_404_y_proveedor_503(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    cuerpo, firma = evento("41000-9", "WOMPI-desconocida", datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma), 404)["code"] == "no_encontrado"
    assert wompi.llamadas == []
    wompi.proveedor["41000-1"] = WompiError("tiempo de espera agotado")
    cuerpo, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma), 503)["code"] == "proveedor_no_disponible"
    aprobado(wompi, "41000-1", "WOMPI-otra-cualquiera", datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma), 503)["code"] == "proveedor_no_disponible"
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 0


async def test_webhook_aprobado_emite_una_vez_y_es_idempotente(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    orden = body(await api.get(f"/api/compras/{compra}", headers=fleet.buyer))
    assert (orden["estado"], orden["reservas"][0]["estado"]) == ("PAGADA", "CONFIRMADA")
    assert len(body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))) == 1
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 1
        assert await session.scalar(select(func.count()).select_from(WompiIncidencia)) == 0
        assert await session.scalar(select(func.count()).select_from(WompiObligacionReembolso)) == 0
    respuesta = await pay(api, fleet.buyer, compra)
    assert body(respuesta, 409)["detail"] == "La compra fue iniciada mediante Wompi"


async def test_webhook_segundo_cobro_aprobado_genera_obligacion_e_incidencia(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    aprobado(wompi, "41000-2", datos["referencia"], datos["monto_centavos"])
    segundo, segunda_firma = evento("41000-2", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, segundo, segunda_firma)) == {"recibido": True}
    assert body(await webhook(api, segundo, segunda_firma)) == {"recibido": True}
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiTransaccion)) == 2
        incidencias = (await session.scalars(select(WompiIncidencia))).all()
        obligaciones = (await session.scalars(select(WompiObligacionReembolso))).all()
        assert len(incidencias) == 1 and len(obligaciones) == 1
        assert (obligaciones[0].monto_centavos, obligaciones[0].estado) == (
            datos["monto_centavos"], "PENDIENTE",
        )
        aprobada = await session.scalar(select(WompiTransaccion.id_externo).where(
            WompiTransaccion.id_transaccion == obligaciones[0].id_transaccion))
        assert aprobada == "41000-2"
    assert len(body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))) == 1
    filas = body(await api.get(INCIDENCIAS, headers=fleet.admin))
    assert len(filas) == 1
    assert filas[0] == {
        "id_incidencia": incidencias[0].id_incidencia,
        "id_compra": compra,
        "referencia": datos["referencia"],
        # La incidencia pertenece al cobro adicional, no al que emitió tiquetes.
        "id_externo": "41000-2",
        "monto_centavos": datos["monto_centavos"],
        "motivo": "Cobro aprobado adicional sobre la misma referencia",
        "estado": "PENDIENTE",
        "creado_en": filas[0]["creado_en"],
    }


async def test_incidencia_de_cobro_adicional_reporta_el_cobro_extra(api, db, fleet, wompi):
    """La incidencia del segundo cobro aprobado describe el cobro extra."""
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    primero, primera_firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, primero, primera_firma)) == {"recibido": True}
    aprobado(wompi, "41000-2", datos["referencia"], datos["monto_centavos"])
    segundo, segunda_firma = evento("41000-2", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, segundo, segunda_firma)) == {"recibido": True}
    async with db() as session:
        (incidencia,) = (await session.scalars(select(WompiIncidencia))).all()
        extra = await session.get(WompiTransaccion, incidencia.id_transaccion)
        # La incidencia queda enlazada al segundo cobro, no al que emitió tiquetes.
        assert (extra.id_externo, extra.estado) == ("41000-2", "APROBADO")
        monto_extra = extra.monto_centavos
    (fila,) = body(await api.get(INCIDENCIAS, headers=fleet.admin))
    # La interfaz debe describir el cobro adicional: identificador externo e importe.
    assert (fila["id_externo"], fila["monto_centavos"]) == ("41000-2", monto_extra)
    assert fila["motivo"] == "Cobro aprobado adicional sobre la misma referencia"


async def test_webhook_aprobacion_tardia_no_emite_tiquetes(api, db, fleet, wompi, now):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    await age_hold(db, compra, now)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    assert body(await api.get("/api/mis-tiquetes", headers=fleet.buyer)) == []
    estado = body(await api.get(f"/api/pagos/wompi/estado/{compra}", headers=fleet.buyer))
    assert (estado["estado_financiero"], estado["estado_operativo"], estado["tickets"]) == (
        "APROBADO", "REVISION_MANUAL", [],
    )
    assert estado["mensaje"] == (
        "El pago fue aprobado pero no se pudieron emitir los tiquetes. "
        "Un asesor revisará el caso y la devolución."
    )
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiIncidencia)) == 1
        obligaciones = (await session.scalars(select(WompiObligacionReembolso))).all()
        assert len(obligaciones) == 1
        assert (obligaciones[0].monto_centavos, obligaciones[0].estado) == (
            datos["monto_centavos"], "PENDIENTE",
        )


async def test_incidencias_financieras_solo_administracion_y_sin_mutaciones(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    assert body(await api.get(INCIDENCIAS), 401)["code"] == "no_autenticado"
    assert body(await api.get(INCIDENCIAS, headers=fleet.buyer), 403)["code"] == "sin_permiso"
    assert body(await api.get(INCIDENCIAS, headers=fleet.admin)) == []
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    aprobado(wompi, "41000-2", datos["referencia"], datos["monto_centavos"])
    segundo, segunda_firma = evento("41000-2", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, segundo, segunda_firma)) == {"recibido": True}
    assert len(body(await api.get(f"{INCIDENCIAS}?estado=PENDIENTE", headers=fleet.admin))) == 1
    assert body(await api.get(f"{INCIDENCIAS}?estado=RESUELTA", headers=fleet.admin)) == []
    assert body(await api.get(f"{INCIDENCIAS}?estado=OTRO", headers=fleet.admin), 422)
    assert body(await api.post(INCIDENCIAS, headers=fleet.admin), 405)
    assert body(await api.post(f"{INCIDENCIAS}/1/confirmar", headers=fleet.admin), 404)


async def test_cancelacion_wompi_registra_obligacion_sin_afirmar_devolucion(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    datos = await iniciar(api, fleet.buyer, compra)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-1", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    (tiquete,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    cancelacion = body(await api.post(f"/api/cancelaciones/{tiquete['id_tiquete']}",
                                      headers=fleet.buyer), 201)
    # El monto es la cotización de la regla del 90 %; no afirma que el dinero volvió.
    assert (cancelacion["estado"], cancelacion["porcentaje_reembolso"],
            cancelacion["monto_reembolso"]) == ("PROCESADA", "90.00", "38475.32")
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(TransaccionPago)) == 0
        obligaciones = (await session.scalars(select(WompiObligacionReembolso))).all()
        assert len(obligaciones) == 1
        obligacion = obligaciones[0]
        assert (obligacion.monto_centavos, obligacion.estado) == (MONTO_90_CENTAVOS, "PENDIENTE")
        assert await session.scalar(select(WompiTransaccion.id_externo).where(
            WompiTransaccion.id_transaccion == obligacion.id_transaccion)) == "41000-1"
        assert await session.scalar(select(func.count()).select_from(WompiIncidencia)) == 0
    orden = body(await api.get(f"/api/compras/{compra}", headers=fleet.buyer))
    assert (orden["estado"], orden["reservas"][0]["estado"]) == ("PAGADA", "LIBERADA")
    assert body(await api.post(f"/api/cancelaciones/{tiquete['id_tiquete']}",
                               headers=fleet.buyer), 409)


async def test_cancelacion_wompi_sin_monto_no_registra_obligacion(api, db, fleet, wompi, now):
    compra, _ = await compra_pendiente(api, fleet, departure=now + timedelta(hours=1))
    datos = await iniciar(api, fleet.buyer, compra)
    aprobado(wompi, "41000-7", datos["referencia"], datos["monto_centavos"])
    cuerpo, firma = evento("41000-7", datos["referencia"], datos["monto_centavos"])
    assert body(await webhook(api, cuerpo, firma)) == {"recibido": True}
    (tiquete,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    cancelacion = body(await api.post(f"/api/cancelaciones/{tiquete['id_tiquete']}",
                                      headers=fleet.buyer), 201)
    assert (cancelacion["porcentaje_reembolso"], cancelacion["monto_reembolso"]) == (
        "0.00", "0.00",
    )
    async with db() as session:
        assert await session.scalar(select(func.count()).select_from(WompiObligacionReembolso)) == 0
        assert await session.scalar(select(func.count()).select_from(TransaccionPago)) == 0


async def test_cancelacion_simulada_conserva_el_reembolso_simulado(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    assert body(await pay(api, fleet.buyer, compra), 201)["estado"] == "APROBADO"
    (tiquete,) = body(await api.get("/api/mis-tiquetes", headers=fleet.buyer))
    cancelacion = body(await api.post(f"/api/cancelaciones/{tiquete['id_tiquete']}",
                                      headers=fleet.buyer), 201)
    assert (cancelacion["porcentaje_reembolso"], cancelacion["monto_reembolso"]) == (
        "90.00", "38475.32",
    )
    async with db() as session:
        reembolsos = (await session.scalars(select(TransaccionPago).where(
            TransaccionPago.tipo == "REEMBOLSO"))).all()
        assert [(r.estado, r.mensaje_respuesta) for r in reembolsos] == [
            ("APROBADA", "Reembolso simulado registrado")
        ]
        assert await session.scalar(select(func.count()).select_from(WompiObligacionReembolso)) == 0
