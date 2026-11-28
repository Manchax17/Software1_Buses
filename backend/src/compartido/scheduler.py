"""Tareas programadas de la aplicación (APScheduler)."""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from compartido.config import settings
from ventas.service import expire_reservations

logger = logging.getLogger(__name__)

# TODO (Raúl Duván): habilitar el job cuando expire_reservations esté implementada.
_EXPIRATION_READY = False

scheduler: AsyncIOScheduler | None = None


async def _expire_job() -> None:
    try:
        total = await expire_reservations()
        if total:
            logger.info("Reservas vencidas liberadas: %s", total)
    except Exception:  # noqa: BLE001 - el planificador no debe morir por un error
        logger.exception("Error al liberar reservas vencidas")


def start_scheduler() -> AsyncIOScheduler | None:
    """Inicia el job de liberación si está disponible y habilitado."""

    global scheduler
    if not settings.scheduler_enabled or not _EXPIRATION_READY:
        return None
    if scheduler is not None and scheduler.running:
        return scheduler
    scheduler = AsyncIOScheduler(timezone=settings.app_timezone)
    scheduler.add_job(
        _expire_job,
        trigger="interval",
        seconds=60,
        id="expirar_reservas",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info("Planificador iniciado: liberación de reservas cada 60 s")
    return scheduler


def stop_scheduler() -> None:
    global scheduler
    if scheduler is not None and scheduler.running:
        scheduler.shutdown(wait=False)
    scheduler = None
