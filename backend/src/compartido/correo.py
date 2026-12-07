"""Transporte SMTP síncrono, sin reintentos y sin exponer datos del mensaje."""

import smtplib
import ssl
from email.errors import MessageError
from email.message import EmailMessage
from email.policy import SMTP
from typing import Literal
from unicodedata import category as unicode_category

from compartido.config import Settings, _is_envelope_address

_Categoria = Literal["connection", "authentication", "rejected", "timeout", "tls", "invalid_message"]


class EmailDeliveryError(RuntimeError):
    """Fallo de entrega cuyo único detalle público es la categoría."""

    def __init__(self, category: _Categoria) -> None:
        self.category = category
        super().__init__(category)


def _build_message(sender: str, to: str, subject: str, text: str, html: str | None) -> EmailMessage:
    if not (_is_envelope_address(sender) and _is_envelope_address(to)):
        raise ValueError("Se requieren direcciones SMTP sin nombre visible.")
    if not isinstance(subject, str) or any(unicode_category(char) in {"Cc", "Cs"} for char in subject):
        raise ValueError("Asunto inválido.")
    if not isinstance(text, str) or (html is not None and not isinstance(html, str)):
        raise ValueError("Contenido inválido.")

    message = EmailMessage(policy=SMTP)
    message["From"] = sender
    message["To"] = to
    message["Subject"] = subject
    # Mantener el contenido UTF-8 compatible con relays sin la extensión 8BITMIME.
    message.set_content(text, charset="utf-8", cte="quoted-printable")
    if html is not None:
        message.add_alternative(html, subtype="html", charset="utf-8", cte="quoted-printable")
    return message


def _smtp_failure(error: OSError | ValueError, stage: _Categoria) -> _Categoria:
    # smtplib envuelve fallos de lectura/escritura en SMTPServerDisconnected.
    root = error
    if isinstance(error, smtplib.SMTPServerDisconnected):
        root = error.__cause__ or error.__context__ or error
    if isinstance(root, TimeoutError):
        return "timeout"
    if isinstance(root, ssl.SSLError):
        return "tls"
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return "connection"
    if isinstance(error, smtplib.SMTPException):
        return stage
    if isinstance(error, ValueError):
        return "invalid_message" if stage == "rejected" else stage
    return "tls" if stage == "tls" else "connection"


def send_email(config: Settings, *, to: str, subject: str, text: str, html: str | None = None) -> None:
    """Envíe un mensaje una sola vez, o no haga nada si SMTP está apagado."""
    if not config.smtp_enabled:
        return

    try:
        message = _build_message(config.smtp_from, to, subject, text, html)
    except (ValueError, MessageError):
        # Lanzar fuera del except para no adjuntar datos originales como contexto.
        pass
    else:
        failure = _send(config, message, to)
        if failure is None:
            return
        raise EmailDeliveryError(failure) from None
    raise EmailDeliveryError("invalid_message") from None


def _send(config: Settings, message: EmailMessage, recipient: str) -> _Categoria | None:
    client = None
    implicit_tls, starttls = config.smtp_ssl, config.smtp_starttls
    stage: _Categoria = "tls"
    try:
        context = ssl.create_default_context() if implicit_tls or starttls else None
        stage = "connection"
        if implicit_tls:
            client = smtplib.SMTP_SSL(timeout=config.smtp_timeout_seconds, context=context)
        else:
            client = smtplib.SMTP(timeout=config.smtp_timeout_seconds)
        # Conectar aparte permite cerrar incluso tras un fallo del saludo. En
        # versiones donde connect() no actualiza _host, TLS aún necesita el SNI.
        client._host = config.smtp_host
        client.set_debuglevel(0)
        code, _ = client.connect(config.smtp_host, config.smtp_port)
        if code != 220:
            return "connection"
        if starttls:
            stage = "tls"
            if client.ehlo()[0] != 250:
                return "tls"
            client.starttls(context=context)
            if client.ehlo()[0] != 250:
                return "tls"
        if config.smtp_user:
            stage = "authentication"
            client.login(config.smtp_user, config.smtp_password)
        stage = "rejected"
        refused = client.send_message(message, from_addr=config.smtp_from, to_addrs=[recipient])
        return "rejected" if refused else None
    except (OSError, ValueError) as error:
        return _smtp_failure(error, stage)
    except MessageError:
        return "invalid_message"
    finally:
        if client is not None:
            try:
                client.close()
            except OSError:
                # No convertir una entrega ya aceptada en un error reenviable.
                pass
