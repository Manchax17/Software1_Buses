"""Emisión y entrega posrespuesta, acotadas por proceso y sin cola durable."""

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from html import escape
from threading import BoundedSemaphore, Lock
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from compartido.config import settings
from compartido.correo import EmailDeliveryError, send_email
from usuarios import service

RecoverySessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

logger = logging.getLogger(__name__)
SUBJECT = "Restablece tu contraseña | TransPamplona"
MAX_IN_FLIGHT = 4
_capacity = BoundedSemaphore(MAX_IN_FLIGHT)


@dataclass(frozen=True, repr=False)
class RecoveryMail:
    to: str
    text: str
    html: str


def render_recovery_mail(origin: str, address: str, token: str, minutes: int) -> RecoveryMail:
    scheme, authority, _, _, _ = urlsplit(origin)
    fragment = urlencode({"token": token}, quote_via=quote)
    url = urlunsplit((scheme, authority, "/recuperar", "", fragment))
    title = "Restablecer contraseña"
    instruction = f"El enlace vence en {minutes} minutos. Si no lo solicitaste, ignora este mensaje."
    return RecoveryMail(
        to=address,
        text=f"{title}\n\n{url}\n\n{instruction}\n",
        html=f"""<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;padding:16px;background:#f2f4f7;color:#162034;font-family:sans-serif">
  <main style="max-width:520px;margin:0 auto;padding:24px;background:#fff;border-radius:8px">
    <h1 style="font-size:22px">{title}</h1>
    <p>{instruction}</p>
    <a href="{escape(url, quote=True)}" style="display:inline-block;max-width:100%;padding:12px;
         background:#15448a;color:#fff;border-radius:6px;text-decoration:none">{title}</a>
  </main>
</body>
</html>""",
    )


class DeliverySlot:
    def __init__(self) -> None:
        self._lock = Lock()
        self._claimed = False

    def _claim(self) -> bool:
        with self._lock:
            if self._claimed:
                return False
            self._claimed = True
            return True

    def abandon(self) -> None:
        if self._claim():
            _capacity.release()

    def send(self, message: RecoveryMail) -> None:
        if not self._claim():
            return
        try:
            send_email(settings, to=message.to, subject=SUBJECT, text=message.text, html=message.html)
        except EmailDeliveryError as error:
            logger.warning("Fallo de entrega de recuperación (%s).", error.category)
        except Exception:
            logger.warning("Fallo inesperado de entrega de recuperación.")
        finally:
            _capacity.release()


def reserve_delivery() -> DeliverySlot | None:
    return DeliverySlot() if _capacity.acquire(blocking=False) else None


async def _issue_and_deliver(
    slot: DeliverySlot, address: str, origin: str, session_factory: RecoverySessionFactory,
) -> None:
    try:
        # Cerrar la sesión revierte transacciones pendientes, también si se cancela el trabajo.
        async with session_factory() as session:
            token = await service.request_password_recovery(session, address)
            if token is None:
                return
            message = render_recovery_mail(origin, address, token, service.RECOVERY_TOKEN_MINUTES)
            await session.commit()
    except Exception:
        logger.warning("No se pudo confirmar la emisión de recuperación.")
        return

    await run_in_threadpool(slot.send, message)


class RecoveryResponse(JSONResponse):
    def __init__(
        self, content: dict[str, str], slot: DeliverySlot, address: str, origin: str,
        session_factory: RecoverySessionFactory,
    ) -> None:
        job = BackgroundTask(_issue_and_deliver, slot, address, origin, session_factory)
        super().__init__(content, status_code=202, background=job)
        self._slot = slot

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            # Starlette espera el último envío ASGI antes de iniciar el trabajo, incluida la sesión.
            await super().__call__(scope, receive, send)
        finally:
            # Si el hilo SMTP ya tomó el cupo, solo él puede liberarlo al terminar.
            self._slot.abandon()
