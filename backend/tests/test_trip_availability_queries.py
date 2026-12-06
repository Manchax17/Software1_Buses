"""Compila las consultas reales para PostgreSQL sin conectarse a una base de datos."""

import re
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from compartido import utils
from compartido.enums import EstadoSilla
from despacho import repository as despacho
from despacho.models import SillaBus, Viaje
from ventas import repository as ventas, service as ventas_service


@pytest.fixture
def corte(monkeypatch):
    # Un instante a medianoche local; cada consulta debe usar el mismo corte UTC.
    referencia = datetime(2030, 4, 3, tzinfo=ZoneInfo("America/Bogota")).astimezone(UTC)
    monkeypatch.setattr(utils, "utc_now", lambda: referencia)
    return referencia


@pytest.fixture
def session():
    session = MagicMock(spec=AsyncSession)
    result = session.execute.return_value = MagicMock()
    result.all.return_value = []
    result.scalar_one.return_value = 0
    session.scalars.return_value = []
    return session


def sql_ejecutado(session):
    session.execute.assert_awaited_once()
    session.commit.assert_not_awaited()
    stmt = session.execute.await_args.args[0]
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


@pytest.mark.parametrize("solo_programados", [True, False], ids=["publico", "admin"])
async def test_listado_filtra_solo_el_catalogo_publico_y_conserva_los_filtros(
    session, corte, solo_programados
):
    assert await despacho.list_viajes(
        session, origen=" Pamplona ", destino=" Cúcuta ", fecha=corte.date(),
        solo_programados=solo_programados,
    ) == []
    sql = sql_ejecutado(session)
    assert "ciudad_1.nombre ILIKE '%%Pamplona%%'" in sql
    assert "ciudad_2.nombre ILIKE '%%Cúcuta%%'" in sql
    assert f"date(timezone('America/Bogota', viaje.fecha_hora_salida)) = '{corte.date()}'" in sql
    assert sql.endswith("ORDER BY viaje.fecha_hora_salida")
    if solo_programados:
        assert "WHERE viaje.estado = 'PROGRAMADO'" in sql
        assert f"viaje.fecha_hora_salida > '{corte.isoformat(sep=' ')}'" in sql
        assert re.search(r"AND \(SELECT count\(silla_bus\.id_silla\).*?\) > 0", sql, re.S)
    else:
        assert "viaje.estado =" not in sql
        assert "viaje.fecha_hora_salida >" not in sql
        assert ") > 0" not in sql


@pytest.mark.parametrize("lectura", ["listado", "conteo", "detalle", "ventas"])
async def test_ocupacion_esta_correlacionada_por_viaje_y_silla(session, corte, lectura):
    if lectura == "listado":
        assert await despacho.list_viajes(session) == []
    elif lectura == "conteo":
        assert await despacho.count_disponibles(session, 17) == 0
    elif lectura == "detalle":
        assert await despacho.get_sillas_mapa(session, 17, 29) == []
    else:
        assert await ventas.mapa_ocupacion(session, 17, corte) == {}
    sql = sql_ejecutado(session)
    if lectura != "listado":
        assert "viaje.id_viaje = 17" in sql

    for tabla in ("reserva_silla", "tiquete"):
        fuentes = re.findall(rf"FROM ({tabla}[^\n]*)", sql)
        assert fuentes and {fuente.strip() for fuente in fuentes} == {tabla}
        assert f"{tabla}.id_viaje = viaje.id_viaje" in sql
        assert f"{tabla}.id_silla = silla_bus.id_silla" in sql
    assert "viaje.id_bus = silla_bus.id_bus" in sql or "silla_bus.id_bus = viaje.id_bus" in sql
    assert "reserva_silla.estado = 'CONFIRMADA' OR reserva_silla.estado = 'ACTIVA'" in sql
    assert f"reserva_silla.fecha_hora_expiracion > '{corte.isoformat(sep=' ')}'" in sql
    assert "tiquete.estado = 'VENDIDO'" in sql
    assert all(estado not in sql for estado in ("CANCELADO", "LIBERADA", "EXPIRADA"))
    if lectura in ("listado", "conteo"):
        # Filtra cada silla una vez, incluso si tiene reserva y tiquete.
        assert "count(silla_bus.id_silla)" in sql
        assert "silla_bus.estado = 'HABILITADA'" in sql
        exclusiones = re.findall(r"NOT \(EXISTS \(SELECT [^\n]*\nFROM (reserva_silla|tiquete)", sql)
        assert set(exclusiones) == {"reserva_silla", "tiquete"}
    else:
        assert "silla_bus.estado != 'HABILITADA') THEN 'INHABILITADA'" in sql
        assert re.search(r"WHEN \(EXISTS .*?FROM tiquete\b.*?THEN 'OCUPADA'", sql, re.S)
        assert "reserva_silla.estado = 'CONFIRMADA') THEN 'OCUPADA' ELSE 'RESERVADA'" in sql
        assert "'LIBRE'" in sql


async def test_ventas_proyecta_solo_sillas_bloqueadas(session, corte):
    session.execute.return_value.all.return_value = [
        (SillaBus(id_silla=1), "OCUPADA"),
        (SillaBus(id_silla=2), "RESERVADA"),
        (SillaBus(id_silla=3), "LIBRE"),
        (SillaBus(id_silla=4), "INHABILITADA"),
    ]
    assert await ventas.mapa_ocupacion(session, 17, corte) == {1: "OCUPADA", 2: "RESERVADA"}
    assert "ORDER BY silla_bus.id_silla" in sql_ejecutado(session)


async def test_disponibilidad_ventas_conserva_los_estados_y_usa_el_reloj_comun(
    session, corte, monkeypatch
):
    sillas = {
        i: SillaBus(id_silla=i, numero=str(i), estado=estado)
        for i, estado in enumerate(
            [EstadoSilla.HABILITADA] * 3 + [EstadoSilla.INHABILITADA], start=1
        )
    }
    monkeypatch.setattr(ventas, "get_viaje", AsyncMock(return_value=Viaje(id_bus=29)))
    monkeypatch.setattr(ventas, "get_sillas_viaje", AsyncMock(return_value=sillas))
    ocupacion = AsyncMock(return_value={1: "OCUPADA", 2: "RESERVADA"})
    monkeypatch.setattr(ventas, "mapa_ocupacion", ocupacion)

    mapa = await ventas_service.consultar_disponibilidad(session, 17)
    assert [(silla.id_silla, silla.numero, silla.estado) for silla in mapa] == [
        (1, "1", "OCUPADA"),
        (2, "2", "RESERVADA"),
        (3, "3", "LIBRE"),
        (4, "4", "INHABILITADA"),
    ]
    ocupacion.assert_awaited_once_with(session, 17, corte)
    assert session.mock_calls == []
