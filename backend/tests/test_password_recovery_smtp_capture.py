"""SMTP-04, REC-01 y REC-05: MIME real por TCP local, no TLS ni SES."""

import asyncio
import smtplib
from contextlib import contextmanager
from email import policy
from email.errors import MessageError
from email.parser import BytesParser
from json import JSONDecodeError
from socketserver import BaseRequestHandler, TCPServer
from threading import Event, Thread
from time import monotonic
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from compartido.config import Settings, settings
from test_password_recovery import (
    ACCEPTED,
    ADDRESS,
    API,
    NEW_PASSWORD,
    OLD_PASSWORD,
    RESET_DONE,
    SUBJECT,
    Template,
    digest,
    isolated_recovery_state,
    pg_url,
    store,
)
from usuarios import recovery_limits

pytestmark = pytest.mark.integration
LOOPBACK = "127.0.0.1"
ORIGIN = f"http://{LOOPBACK}:5173"
SENDER = "emisor@example.com"
PEER_DEADLINE = 6
MAX_LINE = 1000
MAX_MIME = 64 * 1024


class WireError(Exception):
    """Only fixed protocol-stage messages, never received data."""


class CaptureHandler(BaseRequestHandler):
    def handle(self):
        self.deadline = monotonic() + PEER_DEADLINE
        self.buffer = b""
        self.server.connections += 1
        try:
            self.capture()
        except WireError as exc:
            self.server.errors.append(str(exc))
        except OSError:
            self.server.errors.append("SMTP socket failed or timed out")
        except psycopg.Error:
            self.server.errors.append("Independent PostgreSQL read failed before SMTP greeting")

    def remaining(self):
        seconds = self.deadline - monotonic()
        if seconds <= 0:
            raise WireError("SMTP transaction timed out")
        return seconds

    def line(self):
        while b"\r\n" not in self.buffer:
            if len(self.buffer) >= MAX_LINE:
                raise WireError("SMTP line limit exceeded")
            self.request.settimeout(self.remaining())
            chunk = self.request.recv(4096)
            if not chunk:
                if self.buffer:
                    raise WireError("SMTP connection closed mid-line")
                return b""
            self.buffer += chunk
        line, _, self.buffer = self.buffer.partition(b"\r\n")
        if len(line) + 2 > MAX_LINE:
            raise WireError("SMTP line limit exceeded")
        return line + b"\r\n"

    def reply(self, line):
        self.request.settimeout(self.remaining())
        self.request.sendall(line + b"\r\n")

    def expect(self, command, argument=None):
        verb, _, actual = self.line().removesuffix(b"\r\n").partition(b" ")
        if verb.upper() != command:
            raise WireError(f"Unexpected SMTP verb while awaiting {command.decode('ascii')}")
        if command in {b"MAIL", b"RCPT"} and argument is not None:
            label, separator, mailbox = actual.partition(b":")
            expected_label, _, expected_mailbox = argument.partition(b":")
            if not separator or label.upper() != expected_label or mailbox != expected_mailbox:
                raise WireError(f"Unexpected envelope during {command.decode('ascii')}")
        elif argument is not None and actual != argument:
            raise WireError(f"Unexpected argument during {command.decode('ascii')}")

    def capture(self):
        # Observe the durable state from another connection before accepting any SMTP data.
        snapshot = self.server.read_tokens()
        self.reply(b"220 localhost capture fixture")
        self.expect(b"EHLO", b"smtp-client.localhost")
        self.reply(b"250 localhost")  # No TLS, AUTH, or relay capabilities.
        self.expect(b"MAIL", f"FROM:<{SENDER}>".encode("ascii"))
        self.reply(b"250 sender accepted")
        self.expect(b"RCPT", f"TO:<{ADDRESS}>".encode("ascii"))
        self.reply(b"250 recipient accepted")
        self.expect(b"DATA", b"")
        self.reply(b"354 end with a dot")
        mime = bytearray()
        while (line := self.line()) != b".\r\n":
            if not line or len(mime) + len(line) > MAX_MIME:
                raise WireError("SMTP DATA ended early or exceeded its size limit")
            mime.extend(line[1:] if line.startswith(b"..") else line)
        self.server.messages.append((bytes(mime), snapshot))
        self.reply(b"250 captured")
        trailing = self.line().upper()
        if trailing == b"QUIT\r\n":
            self.reply(b"221 closing")
            trailing = self.line()
        if trailing:
            raise WireError("Expected the SMTP client to close after one message")


class CaptureServer(TCPServer):
    timeout = 0.1  # Bound each accept so the worker can observe the stop event.

    def __init__(self, read_tokens):
        self.read_tokens = read_tokens
        self.connections = 0
        self.messages = []
        self.errors = []
        super().__init__((LOOPBACK, 0), CaptureHandler)

    def handle_error(self, request, client_address):
        self.errors.append("Unexpected capture peer error")  # No raw worker trace.


@contextmanager
def capture_peer(read_tokens):
    with CaptureServer(read_tokens) as server:
        stop = Event()

        def serve():
            while not stop.is_set():
                server.handle_request()

        worker = Thread(target=serve, name="smtp-loopback-capture", daemon=True)
        worker.start()
        try:
            yield server
        finally:
            stop.set()
            worker.join(PEER_DEADLINE + 1)
            require(not worker.is_alive(), "SMTP capture worker failed to stop")


def require(condition, message):
    # Avoid pytest assertion introspection of MIME, response bodies, URLs, and tokens.
    if not condition:
        pytest.fail(message, pytrace=False)


def check_response(response, status, body, message):
    try:
        require(response.status_code == status and response.json() == body, message)
    except (JSONDecodeError, UnicodeError):
        pytest.fail(message, pytrace=False)


def recovery_token(raw):
    try:
        message = BytesParser(policy=policy.default).parsebytes(raw)
        require(not message.defects, "Malformed captured MIME")
        require(message.get_content_type() == "multipart/alternative", "Expected multipart/alternative")
        require(message.get_all("Subject") == [SUBJECT], "Unexpected recovery subject")
        require(message.get_all("From") == [SENDER], "Unexpected MIME sender")
        require(message.get_all("To") == [ADDRESS], "Unexpected MIME recipient")
        parts = list(message.iter_parts())
        require([part.get_content_type() for part in parts] == ["text/plain", "text/html"],
                "Expected plain text and HTML alternatives")
        require(all(part.get_content_charset() == "utf-8" for part in parts), "Expected UTF-8 parts")
        plain, html = (part.get_content() for part in parts)
        urls = [line for line in plain.splitlines() if line.startswith(("http://", "https://"))]
        require(len(urls) == 1, "Expected one recovery URL in plain text")
        url = urls[0]
        parsed = urlsplit(url)
        expected = urlsplit(ORIGIN)
        require((parsed.scheme, parsed.netloc, parsed.path, parsed.query) ==
                (expected.scheme, expected.netloc, "/recuperar", ""), "Unexpected recovery URL origin or path")
        fields = parse_qs(parsed.fragment, strict_parsing=True)
        require(fields.keys() == {"token"} and len(fields["token"]) == 1, "Expected one token in the fragment only")
        token = fields["token"][0]
        require(parsed.fragment == urlencode({"token": token}, quote_via=quote), "Wrong recovery fragment encoding")
        require(not any(value in unquote(url) for value in (ADDRESS, OLD_PASSWORD, NEW_PASSWORD)),
                "Recovery URL included an email or password")
        template = Template()
        template.feed(html)
        require(template.viewport and template.refs == [("a", url)], "HTML must link only to the same recovery URL")
        for content in (plain, html):
            require(all(text in content for text in (
                "Restablecer contraseña", "30 minutos", "ignora este mensaje",
            )), "Missing recovery action, expiry, or ignore instruction")
        return token
    except (LookupError, MessageError, ValueError):
        pytest.fail("Could not decode captured recovery MIME or link", pytrace=False)


async def test_real_smtp_capture_and_reset(store, monkeypatch, caplog, capsys):
    monkeypatch.setattr(store, "conninfo", make_conninfo(
        store.conninfo, connect_timeout=2, options="-c statement_timeout=2000",
    ))
    store.user()
    monkeypatch.setattr(recovery_limits, "limits", recovery_limits.RecoveryLimits())
    with capture_peer(store.tokens) as peer, monkeypatch.context() as local:
        config = Settings(_env_file=None, environment="test", frontend_url=ORIGIN, smtp_enabled=True,
                          smtp_host=LOOPBACK, smtp_port=peer.server_address[1], smtp_from=SENDER,
                          smtp_user="", smtp_password="", smtp_ssl=False, smtp_starttls=False,
                          smtp_timeout_seconds=2)
        for field in ("environment", "frontend_url", "smtp_enabled", "smtp_host", "smtp_port", "smtp_from",
                      "smtp_timeout_seconds", "smtp_user", "smtp_password", "smtp_ssl", "smtp_starttls"):
            local.setattr(settings, field, getattr(config, field))
        # A dotted FQDN also prevents smtplib's fallback hostname resolution.
        local.setattr(smtplib.socket, "getfqdn", lambda: "smtp-client.localhost")
        async with asyncio.timeout(10), API("198.51.100.24") as api:
            # ASGITransport waits for the response background task (the production sender).
            response = await api.issue(headers={"Host": "untrusted.example", "Origin": "https://untrusted.example"})
        check_response(response, 202, ACCEPTED, "Expected the generic issue response")

    require(not peer.errors, "; ".join(peer.errors))
    require(peer.connections == len(peer.messages) == 1, "Expected exactly one loopback SMTP delivery")
    raw, snapshot = peer.messages[0]
    token = recovery_token(raw)
    require(snapshot == [(digest(token), False)], "Token hash was not committed before the SMTP greeting")

    async with asyncio.timeout(10), API("198.51.100.25") as api:
        response = await api.reset(token)
    check_response(response, 200, RESET_DONE, "Captured token did not reset the password")
    require(store.tokens() == [(digest(token), True)], "Reset did not durably consume the captured token")
    out, err = capsys.readouterr()
    require(all(token not in text for text in (caplog.text, out, err)), "Recovery token leaked into diagnostics")
