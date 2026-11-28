"""Utilidades comunes de fechas y zona horaria.

Los instantes se almacenan en UTC (TIMESTAMPTZ) y se presentan al usuario en
``America/Bogota``.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from compartido.config import settings


def utc_now() -> datetime:
    return datetime.now(UTC)


def app_timezone() -> ZoneInfo:
    return ZoneInfo(settings.app_timezone)


def to_app_timezone(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(app_timezone())


def format_app_datetime(value: datetime) -> str:
    return to_app_timezone(value).strftime("%Y-%m-%d %H:%M")
