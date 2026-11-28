"""Pruebas unitarias del cálculo de reembolsos en valores frontera."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from cancelaciones.service import calcular_reembolso

BASE = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
PRECIO = Decimal("100000.00")


def test_mas_de_24_horas_devuelve_90() -> None:
    horas, porcentaje, monto = calcular_reembolso(
        PRECIO, BASE + timedelta(hours=25), BASE
    )
    assert porcentaje == Decimal("90.00")
    assert monto == Decimal("90000.00")
    assert horas == Decimal("25.00")


def test_exactamente_24_horas_devuelve_50() -> None:
    _, porcentaje, monto = calcular_reembolso(
        PRECIO, BASE + timedelta(hours=24), BASE
    )
    assert porcentaje == Decimal("50.00")
    assert monto == Decimal("50000.00")


def test_un_segundo_mas_de_24_horas_devuelve_90() -> None:
    _, porcentaje, _ = calcular_reembolso(
        PRECIO, BASE + timedelta(hours=24, seconds=1), BASE
    )
    assert porcentaje == Decimal("90.00")


def test_un_segundo_menos_de_2_horas_devuelve_0() -> None:
    _, porcentaje, _ = calcular_reembolso(
        PRECIO, BASE + timedelta(hours=2) - timedelta(seconds=1), BASE
    )
    assert porcentaje == Decimal("0.00")


def test_exactamente_2_horas_devuelve_50() -> None:
    _, porcentaje, monto = calcular_reembolso(
        PRECIO, BASE + timedelta(hours=2), BASE
    )
    assert porcentaje == Decimal("50.00")
    assert monto == Decimal("50000.00")


def test_menos_de_2_horas_devuelve_0() -> None:
    _, porcentaje, monto = calcular_reembolso(
        PRECIO, BASE + timedelta(hours=1, minutes=59), BASE
    )
    assert porcentaje == Decimal("0.00")
    assert monto == Decimal("0.00")


def test_viaje_ya_iniciado_devuelve_0_y_anticipacion_cero() -> None:
    horas, porcentaje, monto = calcular_reembolso(
        PRECIO, BASE - timedelta(hours=3), BASE
    )
    assert horas == Decimal("0.00")
    assert porcentaje == Decimal("0.00")
    assert monto == Decimal("0.00")


def test_redondeo_decimal_exacto() -> None:
    _, porcentaje, monto = calcular_reembolso(
        Decimal("45000.00"), BASE + timedelta(hours=36), BASE
    )
    assert porcentaje == Decimal("90.00")
    assert monto == Decimal("40500.00")
