"""Envío del correo de recuperación por SMTP (configurable con variables de entorno).

Usa smtplib de la librería estándar (en un hilo, para no bloquear el servidor).
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from html import escape

from compartido.config import settings

logger = logging.getLogger(__name__)


def _send_sync(mensaje: EmailMessage) -> None:
    if settings.smtp_ssl:
        server: smtplib.SMTP = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    with server:
        if settings.smtp_starttls and not settings.smtp_ssl:
            server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(mensaje)


async def send_recovery_email(correo: str, token: str) -> None:
    """Envía el enlace de recuperación. Nunca lanza: si el SMTP falla solo se registra,
    para que la respuesta de /recuperar siga siendo indistinguible."""
    enlace = f"{settings.frontend_url.rstrip('/')}/recuperar?token={token}"
    mensaje = EmailMessage()
    mensaje["Subject"] = "Recuperación de contraseña"
    mensaje["From"] = settings.smtp_from
    mensaje["To"] = correo
    mensaje.set_content(
        "Recibimos una solicitud para restablecer tu contraseña.\n\n"
        f"Abre este enlace: {enlace}\n\n"
        "Vence en 30 minutos y solo puede usarse una vez. "
        "Si no fuiste tú, ignora este mensaje."
    )
    mensaje.add_alternative(
        "<p>Recibimos una solicitud para restablecer tu contraseña.</p>"
        f'<p><a href="{escape(enlace)}">Restablecer contraseña</a></p>'
        "<p>El enlace vence en 30 minutos y solo puede usarse una vez. "
        "Si no fuiste tú, ignora este mensaje.</p>",
        subtype="html",
    )
    try:
        await asyncio.to_thread(_send_sync, mensaje)
    except Exception:  # noqa: BLE001 - el fallo de SMTP no debe romper la API
        logger.exception("No se pudo enviar el correo de recuperación")