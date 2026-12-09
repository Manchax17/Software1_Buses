"""Pruebas de importación y registro de metadata."""

import importlib

from compartido.models import Base

TABLAS_ESPERADAS = {
    "usuario",
    "token_recuperacion",
    "sesion",
    "ciudad",
    "ruta",
    "bus",
    "silla_bus",
    "conductor",
    "viaje",
    "compra",
    "pasajero",
    "reserva_silla",
    "tiquete",
    "pago",
    "datos_tarjeta",
    "datos_pse",
    "transaccion_pago",
    "cancelacion",
    "wompi_intento",
    "wompi_transaccion",
    "wompi_incidencia",
    "wompi_conciliacion",
    "wompi_obligacion_reembolso",
}


def test_se_registran_las_23_tablas() -> None:
    assert set(Base.metadata.tables) == TABLAS_ESPERADAS
    assert len(TABLAS_ESPERADAS) == 23


def test_todos_los_modulos_importan() -> None:
    for modulo in [
        "main",
        "compartido.auth",
        "compartido.config",
        "compartido.database",
        "compartido.scheduler",
        "usuarios.router",
        "usuarios.service",
        "despacho.router",
        "despacho.service",
        "ventas.router",
        "ventas.service",
        "pagos.router",
        "pagos.service",
        "cancelaciones.router",
        "cancelaciones.service",
    ]:
        assert importlib.import_module(modulo) is not None


def test_modelos_declaran_las_relaciones_criticas() -> None:
    from despacho.models import Viaje
    from ventas.models import ReservaSilla, Tiquete

    viaje_fks = {fk.parent.name for fk in Viaje.__table__.foreign_keys}
    assert {"id_ruta", "id_bus", "id_conductor"} <= viaje_fks

    reserva_fks = {fk.parent.name for fk in ReservaSilla.__table__.foreign_keys}
    assert {"id_compra", "id_viaje", "id_silla"} <= reserva_fks

    tiquete_fks = {fk.parent.name for fk in Tiquete.__table__.foreign_keys}
    assert {"id_compra", "id_viaje", "id_pasajero", "id_silla"} <= tiquete_fks
