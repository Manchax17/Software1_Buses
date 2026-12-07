"""Conciliación administrativa de Wompi Sandbox sobre PostgreSQL 18.

El proveedor se sustituye por un doble local; nunca se abre la red. Se verifica
también que la consulta externa ocurre sin sesión de base de datos abierta.
"""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from pagos import wompi_api
from pagos.wompi_client import Transaction, WompiError
from pagos.wompi_models import (
    WompiConciliacion,
    WompiIncidencia,
    WompiIntento,
    WompiObligacionReembolso,
    WompiTransaccion,
)
from test_trip_availability_postgres import (
    api,
    body,
    buy,
    db,
    fleet,
    now,
    postgres18,
)
from usuarios.models import Usuario

pytestmark = pytest.mark.integration

CONCILIAR = "/api/admin/wompi/conciliar"
INCIDENCIAS = "/api/admin/incidencias-financieras"
PRIVADA = "prv_test_sandbox"
TICKETS = "/api/mis-tiquetes"


@pytest.fixture
def wompi(monkeypatch, db):
    """Activar Sandbox con doble del proveedor y sesiones de la base aislada."""
    for campo, valor in (
        ("wompi_enabled", True),
        ("wompi_public_key", "pub_test_sandbox"),
        ("wompi_private_key", PRIVADA),
        ("wompi_integrity_secret", "test_integrity_sandbox"),
        ("wompi_events_secret", "test_events_sandbox"),
    ):
        monkeypatch.setattr(wompi_api.settings, campo, valor)
    estado = SimpleNamespace(proveedor={}, llamadas=[], abiertas=0, sesiones_en_http=[])
    real = db

    def fabrica():
        estado.abiertas += 1
        gestion = real()

        class Sesion:
            async def __aenter__(self):
                return await gestion.__aenter__()

            async def __aexit__(self, *exc):
                try:
                    return await gestion.__aexit__(*exc)
                finally:
                    estado.abiertas -= 1

        return Sesion()

    monkeypatch.setattr(wompi_api, "SessionFactory", fabrica)

    class Cliente:
        def __init__(self, private_key, timeout=10):
            estado.clave, estado.timeout = private_key, timeout

        async def get_transaction(self, transaction_id):
            estado.llamadas.append(transaction_id)
            estado.sesiones_en_http.append(estado.abiertas)
            valor = estado.proveedor.get(transaction_id)
            if isinstance(valor, BaseException):
                raise valor
            if valor is None:
                raise WompiError("proveedor no disponible")
            return valor

    monkeypatch.setattr(wompi_api, "WompiClient", Cliente)
    return estado


async def iniciar(api, headers, compra):
    respuesta = await api.post("/api/pagos/wompi/iniciar", headers=headers,
                               json={"id_compra": compra})
    return body(respuesta, 201)


async def compra_pendiente(api, fleet, departure=None):
    trip = await fleet.trip(departure)
    compra = body(await buy(api, fleet.buyer, trip, fleet.seats[:1]), 201)["id_compra"]
    return compra, await iniciar(api, fleet.buyer, compra)


def aprobado(wompi, id_externo, referencia, monto, *, status="APPROVED"):
    wompi.proveedor[id_externo] = Transaction(id_externo, referencia, status, monto, "COP")


async def conciliar(api, headers, id_externo, status=200):
    respuesta = await api.post(CONCILIAR, headers=headers, json={"id_externo": id_externo})
    return body(respuesta, status)


async def conteo(session, modelo):
    return await session.scalar(select(func.count()).select_from(modelo))


async def test_conciliar_solo_administracion(api, db, fleet, wompi):
    _, datos = await compra_pendiente(api, fleet)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    respuesta = await api.post(CONCILIAR, headers=fleet.buyer, json={"id_externo": "41000-1"})
    assert body(respuesta, 403)["code"] == "sin_permiso"
    assert wompi.llamadas == []
    async with db() as session:
        assert await conteo(session, WompiConciliacion) == 0
        assert await conteo(session, WompiTransaccion) == 0


async def test_conciliar_rechaza_identificador_malformado(api, db, fleet, wompi):
    _, datos = await compra_pendiente(api, fleet)
    for invalido in ("sin-formato", "41000", "41000-1x", ""):
        respuesta = await api.post(CONCILIAR, headers=fleet.admin,
                                   json={"id_externo": invalido})
        assert respuesta.status_code == 422, (invalido, respuesta.text)
    assert wompi.llamadas == []
    async with db() as session:
        assert await conteo(session, WompiConciliacion) == 0


async def test_conciliar_referencia_desconocida_responde_404(api, db, fleet, wompi):
    _, datos = await compra_pendiente(api, fleet)
    aprobado(wompi, "41000-1", "WOMPI-no-registrada", datos["monto_centavos"])
    assert (await conciliar(api, fleet.admin, "41000-1", 404))["code"] == "no_encontrado"
    async with db() as session:
        assert await conteo(session, WompiConciliacion) == 0
        assert await conteo(session, WompiTransaccion) == 0


async def test_conciliar_identificador_registrado_en_otro_intento_responde_503(
    api, db, fleet, wompi, now
):
    _, primera = await compra_pendiente(api, fleet)
    aprobado(wompi, "41000-1", primera["referencia"], primera["monto_centavos"])
    assert (await conciliar(api, fleet.admin, "41000-1"))["resultado"] == "EMITIDO"
    _, segunda = await compra_pendiente(api, fleet, now + timedelta(days=5))
    # El proveedor informa la referencia de otro intento para un cobro ya registrado.
    aprobado(wompi, "41000-1", segunda["referencia"], segunda["monto_centavos"])
    respuesta = await conciliar(api, fleet.admin, "41000-1", 503)
    assert respuesta["code"] == "proveedor_no_disponible"
    assert len(body(await api.get(TICKETS, headers=fleet.buyer))) == 1
    async with db() as session:
        assert await conteo(session, WompiConciliacion) == 1
        assert await conteo(session, WompiIncidencia) == 0
        assert await session.scalar(select(WompiIntento.estado_financiero).where(
            WompiIntento.referencia == segunda["referencia"])) == "PENDIENTE"


async def test_conciliar_importe_distinto_no_tiene_efecto_financiero(api, db, fleet, wompi):
    compra, datos = await compra_pendiente(api, fleet)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"] + 1)
    respuesta = await conciliar(api, fleet.admin, "41000-1", 503)
    assert respuesta["code"] == "proveedor_no_disponible"
    assert body(await api.get(TICKETS, headers=fleet.buyer)) == []
    async with db() as session:
        assert await conteo(session, WompiConciliacion) == 0
        assert await conteo(session, WompiTransaccion) == 0
        assert await conteo(session, WompiIncidencia) == 0
        intento = await session.scalar(select(WompiIntento).where(
            WompiIntento.id_compra == compra))
        assert (intento.estado_financiero, intento.estado_operativo, intento.abierto) == (
            "PENDIENTE", "PENDIENTE", True,
        )


async def test_conciliar_aprobado_emite_y_audita_al_administrador(api, db, fleet, wompi, now):
    compra, datos = await compra_pendiente(api, fleet)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    assert (await conciliar(api, fleet.admin, "41000-1")) == {
        "resultado": "EMITIDO",
        "id_compra": compra,
        "referencia": datos["referencia"],
    }
    # La consulta externa ocurre fuera de toda sesión de base de datos.
    assert wompi.sesiones_en_http == [0]
    assert len(body(await api.get(TICKETS, headers=fleet.buyer))) == 1
    async with db() as session:
        id_admin = await session.scalar(select(Usuario.id_usuario).where(
            Usuario.rol == "ADMINISTRADOR"))
        auditoria = (await session.scalars(select(WompiConciliacion))).all()
        assert len(auditoria) == 1
        fila = auditoria[0]
        assert (fila.id_externo, fila.id_admin, fila.resultado) == (
            "41000-1", id_admin, "EMITIDO",
        )
        assert fila.id_intento == await session.scalar(select(WompiIntento.id_intento).where(
            WompiIntento.id_compra == compra))
        assert fila.creado_en is not None
        assert await conteo(session, WompiIncidencia) == 0
        assert await conteo(session, WompiObligacionReembolso) == 0
    estado = body(await api.get(f"/api/pagos/wompi/estado/{compra}", headers=fleet.buyer))
    assert (estado["estado_financiero"], estado["estado_operativo"]) == ("APROBADO", "EMITIDO")


async def test_conciliar_repetido_no_duplica_tiquetes_ni_incidencias(api, db, fleet, wompi):
    compra, datos = await compra_pendiente(api, fleet)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    assert (await conciliar(api, fleet.admin, "41000-1"))["resultado"] == "EMITIDO"
    assert (await conciliar(api, fleet.admin, "41000-1"))["resultado"] == "REPETIDA"
    assert len(body(await api.get(TICKETS, headers=fleet.buyer))) == 1
    async with db() as session:
        assert await conteo(session, WompiConciliacion) == 2
        assert await conteo(session, WompiIncidencia) == 0
        assert await conteo(session, WompiObligacionReembolso) == 0
        assert await conteo(session, WompiTransaccion) == 1


async def test_conciliar_timeout_del_proveedor_no_deja_efecto(api, db, fleet, wompi):
    compra, _ = await compra_pendiente(api, fleet)
    wompi.proveedor["41000-1"] = WompiError("tiempo de espera agotado")
    respuesta = await conciliar(api, fleet.admin, "41000-1", 503)
    assert respuesta["code"] == "proveedor_no_disponible"
    assert body(await api.get(TICKETS, headers=fleet.buyer)) == []
    async with db() as session:
        assert await conteo(session, WompiConciliacion) == 0
        assert await conteo(session, WompiTransaccion) == 0
        assert await conteo(session, WompiIncidencia) == 0


async def test_incidencias_muestran_el_cobro_que_las_motivo(api, db, fleet, wompi):
    compra, datos = await compra_pendiente(api, fleet)
    aprobado(wompi, "41000-1", datos["referencia"], datos["monto_centavos"])
    assert (await conciliar(api, fleet.admin, "41000-1"))["resultado"] == "EMITIDO"
    aprobado(wompi, "41000-2", datos["referencia"], datos["monto_centavos"])
    assert (await conciliar(api, fleet.admin, "41000-2"))["resultado"] == "COBRO_ADICIONAL"
    filas = body(await api.get(INCIDENCIAS, headers=fleet.admin))
    assert len(filas) == 1
    assert (filas[0]["id_compra"], filas[0]["referencia"]) == (compra, datos["referencia"])
    # El identificador y el importe son los del cobro adicional, no los del primer cobro.
    assert (filas[0]["id_externo"], filas[0]["monto_centavos"]) == (
        "41000-2", datos["monto_centavos"],
    )
    assert filas[0]["motivo"] == "Cobro aprobado adicional sobre la misma referencia"
    assert filas[0]["estado"] == "PENDIENTE"
    async with db() as session:
        assert await conteo(session, WompiIncidencia) == 1
        assert await conteo(session, WompiObligacionReembolso) == 1
        assert await conteo(session, WompiConciliacion) == 2
    assert len(body(await api.get(TICKETS, headers=fleet.buyer))) == 1
