"""Guardas compartidas por los comandos de semilla explícitos.

Analice los argumentos antes de llamar a ``run_cli(seed, args)`` y devuelva su
código de salida. ``seed`` debe usar ``seed_context`` para toda consulta o
escritura de fixtures. El contexto es dueño del commit/rollback: no confirme,
revierta ni cambie las opciones de la transacción desde el comando. En dry-run
solo se permiten consultas y no se debe solicitar la contraseña. Verifique la
propiedad de los datos antes de mutarlos y ejecute sin tráfico ni migraciones
concurrentes; los locks no sustituyen esas comprobaciones.

La modalidad ``demo-desplegada`` exige además ``SEED_DB_MODE=demo-desplegada`` y
``SEED_DEPLOYED_DEMO_AUTORIZADA=true``; ninguna autorización de un modo habilita
otro, y con Wompi habilitado solo se admite Sandbox.
"""

from __future__ import annotations

import asyncio
import getpass
import os
import re
import sys
import warnings
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from ipaddress import IPv6Address
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:
    from sqlalchemy.engine import URL
    from sqlalchemy.ext.asyncio import AsyncSession


class SeedError(RuntimeError):
    """Error esperado con un mensaje público; no incluya secretos ni excepciones crudas."""


_Args = TypeVar("_Args")
_ENVIRONMENTS = {"local", "dev", "development", "test", "testing", "prod", "production"}
_DEMO_DATABASE = "transporte_demo"
_DEPLOYED_DEMO_MODE = "demo-desplegada"
_DEPLOYED_DEMO_AUTH = "SEED_DEPLOYED_DEMO_AUTORIZADA"
_TABLES = frozenset({
    "bus", "cancelacion", "ciudad", "compra", "conductor", "datos_pse", "datos_tarjeta",
    "pago", "pasajero", "reserva_silla", "ruta", "silla_bus", "tiquete",
    "transaccion_pago", "usuario", "viaje",
})
# Constante compartida por todos los comandos y procesos, nunca hash() de Python.
_LOCK_KEY = int.from_bytes(b"BUS-SEED", "big")
_BAD_URL = "Se requiere una URL PostgreSQL asyncpg de un solo host sin parámetros."
_DB_UNAVAILABLE = "No se pudo verificar la conexión a PostgreSQL."
_DEMO_ONLY = "transporte_demo es exclusiva y obligatoria para el modo académico."
_DEPLOYED_AUTH_MISSING = (
    "La modalidad desplegada requiere SEED_DEPLOYED_DEMO_AUTORIZADA=true."
)
_DEPLOYED_WOMPI = (
    "La modalidad desplegada exige WOMPI_ENVIRONMENT=sandbox cuando WOMPI_ENABLED=true."
)
_DEPLOYED_MIXED = "El modo académico y el modo desplegado no pueden combinarse."
_PASSWORD_BOUNDS = "La contraseña requiere al menos 16 caracteres y como máximo 72 bytes UTF-8."


def _single_host(host: str | None) -> bool:
    if not host:
        return False
    if ":" in host:
        try:
            IPv6Address(host)
        except ValueError:
            return False
        return "%" not in host
    return len(host) <= 253 and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in host.removesuffix(".").split(".")
    )


def _expected_mode(*, academic: bool, deployed_demo: bool) -> str:
    if deployed_demo:
        return _DEPLOYED_DEMO_MODE
    return "academica" if academic else "operativa"


def _validated_url(confirmar_base: str, *, academic: bool, deployed_demo: bool = False) -> URL:
    from sqlalchemy.engine import make_url

    try:
        from compartido.config import settings
    except Exception:
        raise SeedError("No se pudo cargar la configuración de la aplicación.") from None
    if not {"database_url", "environment"} <= settings.model_fields_set:
        raise SeedError("Defina explícitamente DATABASE_URL y ENVIRONMENT.")
    if settings.environment.strip().lower() not in _ENVIRONMENTS:
        raise SeedError("El entorno no está permitido para semillas.")
    if settings.scheduler_enabled is not False:
        raise SeedError("Se requiere SCHEDULER_ENABLED=false.")

    # Se comprueba antes de leer el destino: una autorización ausente no debe
    # quedar enmascarada por otro rechazo, y ninguna autorización es reutilizable
    # por otro modo.
    if deployed_demo:
        if academic:
            raise SeedError(_DEPLOYED_MIXED)
        if os.environ.get(_DEPLOYED_DEMO_AUTH, "").strip().lower() != "true":
            raise SeedError(_DEPLOYED_AUTH_MISSING)
        if getattr(settings, "wompi_enabled", False) and (
            str(getattr(settings, "wompi_environment", "")).strip().lower() != "sandbox"
        ):
            raise SeedError(_DEPLOYED_WOMPI)

    try:
        raw_url = settings.async_database_url
        url = make_url(raw_url)
    except Exception:
        raise SeedError(_BAD_URL) from None
    if (
        url.drivername != "postgresql+asyncpg"
        or not _single_host(url.host)
        or not url.database
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", url.database)
        or (url.port is not None and not 0 < url.port <= 65535)
        or "?" in raw_url
        or url.query
    ):
        raise SeedError(_BAD_URL)

    if (
        os.environ.get("SEED_DB_MODE") != _expected_mode(academic=academic, deployed_demo=deployed_demo)
        or os.environ.get("SEED_DB_HOST") != url.host
        or os.environ.get("SEED_DB_NAME") != url.database
        or confirmar_base != url.database
    ):
        raise SeedError(
            "El destino no coincide con SEED_DB_MODE, SEED_DB_HOST, SEED_DB_NAME y --confirmar-base."
        )
    if academic and url.database != _DEMO_DATABASE:
        raise SeedError(_DEMO_ONLY)
    if not academic and url.database == _DEMO_DATABASE:
        raise SeedError(_DEMO_ONLY)
    return url


def _migration_heads() -> set[str]:
    try:
        from alembic.script import ScriptDirectory

        path = Path(__file__).resolve().parents[1] / "alembic"
        heads = set(ScriptDirectory(str(path)).get_heads())
    except Exception:
        raise SeedError("No se pudieron leer los heads de los archivos de Alembic.") from None
    if not heads:
        raise SeedError("No se pudieron leer los heads de los archivos de Alembic.")
    return heads


async def _prepare_session(
    session: AsyncSession,
    confirmar_base: str,
    *,
    dry_run: bool,
    tables: tuple[str, ...],
    heads: set[str],
) -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    try:
        if dry_run:
            await session.execute(text("SET TRANSACTION READ ONLY"))
        # ORM, locks y versión deben apuntar al mismo esquema de las migraciones.
        await session.execute(text("SET LOCAL search_path TO public"))
        database = await session.scalar(text("SELECT current_database()"))
    except Exception:
        raise SeedError(_DB_UNAVAILABLE) from None
    if database != confirmar_base:
        raise SeedError("La base PostgreSQL conectada no coincide con --confirmar-base.")

    if not dry_run:
        try:
            locked = await session.scalar(
                text("SELECT pg_catalog.pg_try_advisory_xact_lock(:lock_key)"),
                {"lock_key": _LOCK_KEY},
            )
        except Exception:
            raise SeedError("No se pudo adquirir el lock asesor de semilla.") from None
        if locked is not True:
            raise SeedError("Hay otra semilla en ejecución; no se aplicaron cambios.")

    try:
        result = await session.execute(text("SELECT version_num FROM public.alembic_version"))
        actual_heads = set(result.scalars())
    except Exception:
        raise SeedError("No se pudo verificar alembic_version; compruebe las migraciones.") from None
    if actual_heads != heads:
        raise SeedError("Las migraciones de PostgreSQL no están al día con los heads de Alembic.")

    if not dry_run:
        names = ", ".join(f"public.{name}" for name in tables)
        try:
            await session.execute(text(f"LOCK TABLE {names} IN SHARE ROW EXCLUSIVE MODE NOWAIT"))
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == "55P03":
                raise SeedError("Hay actividad concurrente en las tablas de semilla; no se aplicaron cambios.") from None
            raise SeedError("No se pudieron bloquear las tablas de semilla.") from None


@asynccontextmanager
async def seed_context(
    confirmar_base: str,
    *,
    academic: bool,
    dry_run: bool,
    tables: tuple[str, ...],
    deployed_demo: bool = False,
) -> AsyncIterator[AsyncSession]:
    """Abra una transacción verificada; en escritura indique todas sus tablas de fixtures."""
    url = _validated_url(confirmar_base, academic=academic, deployed_demo=deployed_demo)
    if (not tables and not dry_run) or any(name not in _TABLES for name in tables):
        raise SeedError("La lista de tablas de semilla no es válida.")
    heads = _migration_heads()

    from sqlalchemy.exc import SQLAlchemyError

    try:
        from compartido.database import SessionFactory
    except Exception:
        raise SeedError(_DB_UNAVAILABLE) from None

    restored = None
    try:
        async with SessionFactory.begin() as session:
            engine = session.bind
            if engine is None or engine.url != url:
                raise SeedError("La sesión no está vinculada a la URL PostgreSQL validada.")
            restored = engine, engine.echo, engine.sync_engine.hide_parameters
            engine.echo = False
            engine.sync_engine.hide_parameters = True
            await _prepare_session(
                session, confirmar_base, dry_run=dry_run, tables=tuple(sorted(set(tables))), heads=heads
            )
            yield session
    except (SQLAlchemyError, OSError):
        raise SeedError("Falló la transacción de semilla en PostgreSQL.") from None
    finally:
        if restored is not None:
            engine, echo, hide_parameters = restored
            engine.echo = echo
            engine.sync_engine.hide_parameters = hide_parameters


def read_password(*, from_stdin: bool) -> str:
    """Lea una contraseña sin eco, por getpass confirmado o una línea de stdin no interactivo."""
    try:
        if from_stdin:
            if sys.stdin is None or sys.stdin.isatty():
                raise SeedError("--password-stdin requiere una entrada no interactiva.")
            password = sys.stdin.readline(75)
            if password.endswith("\n"):
                password = password[:-1].removesuffix("\r")
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("Contraseña: ")
                if password != getpass.getpass("Confirme la contraseña: "):
                    raise SeedError("Las contraseñas no coinciden.")
        size = len(password.encode("utf-8"))
    except (getpass.GetPassWarning, EOFError, OSError, UnicodeError):
        raise SeedError("No se pudo leer una contraseña sin eco.") from None
    if len(password) < 16 or size > 72:
        raise SeedError(_PASSWORD_BOUNDS)
    return password


def run_cli(async_callable: Callable[[_Args], Awaitable[int | None]], args: _Args) -> int:
    """Ejecute ``await async_callable(args)`` y cierre el motor usado en el mismo loop."""
    async def run() -> int:
        try:
            return await async_callable(args) or 0
        finally:
            # No inicialice el motor si el comando no llegó a utilizarlo.
            database = sys.modules.get("compartido.database")
            if database is not None:
                try:
                    await database.dispose_engine()
                except Exception:
                    raise SeedError("No se pudo cerrar la conexión a PostgreSQL.") from None

    try:
        return asyncio.run(run())
    except SeedError as exc:
        print(f"Error de semilla: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Error de semilla: Operación interrumpida.", file=sys.stderr)
        return 130
    except Exception:
        print("Error de semilla: La operación no se pudo completar.", file=sys.stderr)
        return 1
