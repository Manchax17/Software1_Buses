"""Contrato de transporte sin conexiones ni credenciales reales."""

import smtplib
import ssl

import pytest

from compartido.config import Settings


@pytest.fixture
def mailer():
    from compartido import correo

    return correo


@pytest.fixture
def smtp_double(monkeypatch):
    class SMTPDouble:
        def __init__(self):
            self.events = []
            self.faults = {}
            self.message = None
            self.envelope = None

        def _event(self, name, *args):
            self.events.append((name, *args))
            fault = self.faults.get(name)
            if isinstance(fault, Exception):
                raise fault
            return fault

        def connection(self, *, timeout):
            self._event("SMTP", timeout)
            return self

        def ssl_connection(self, *, timeout, context):
            self._event("SMTP_SSL", timeout, context)
            return self

        def set_debuglevel(self, level):
            self._event("debug", level)

        def connect(self, host, port):
            return self._event("connect", host, port) or (220, b"fixture")

        def ehlo(self):
            return self._event("ehlo") or (250, b"fixture")

        def starttls(self, *, context):
            return self._event("starttls", context) or (220, b"fixture")

        def login(self, user, password):
            return self._event("login", user, password) or (235, b"fixture")

        def send_message(self, message, *, from_addr, to_addrs):
            self.message = message
            self.envelope = (from_addr, to_addrs)
            return self._event("send") or {}

        def close(self):
            self._event("close")

    client = SMTPDouble()
    monkeypatch.setattr(smtplib, "SMTP", client.connection)
    monkeypatch.setattr(smtplib, "SMTP_SSL", client.ssl_connection)
    return client


@pytest.fixture
def smtp_config():
    def build(**overrides):
        values = dict(smtp_enabled=True, smtp_host="relay.example.test", smtp_port=2525,
                      smtp_timeout_seconds=6, smtp_from="reset@example.test",
                      frontend_url="https://app.example.test")
        return Settings(_env_file=None, **(values | overrides))

    return build


def _send(mailer, config, **overrides):
    args = dict(to="person@example.test", subject="Restablecé tu contraseña", text="Hola, José.")
    return mailer.send_email(config, **(args | overrides))


def _assert_verified(context):
    assert isinstance(context, ssl.SSLContext)
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED


def _assert_private(raised, category, capsys, caplog):
    error = raised.value
    assert error.category == category
    assert str(error) == category
    assert error.__cause__ is None and error.__context__ is None
    assert capsys.readouterr() == ("", "")
    assert not caplog.records


def test_smtp01_starttls_orders_handshake_auth_and_delivery(mailer, smtp_double, smtp_config, capsys):
    config = smtp_config(smtp_starttls=True, smtp_user="fixture-user", smtp_password="fixture-secret")

    assert _send(mailer, config) is None

    context = smtp_double.events[4][1]
    _assert_verified(context)
    assert smtp_double.events == [
        ("SMTP", 6), ("debug", 0), ("connect", "relay.example.test", 2525), ("ehlo",),
        ("starttls", context), ("ehlo",), ("login", "fixture-user", "fixture-secret"),
        ("send",), ("close",),
    ]
    assert capsys.readouterr() == ("", "")


def test_smtp02_implicit_tls_never_uses_starttls(mailer, smtp_double, smtp_config):
    config = smtp_config(smtp_port=465, smtp_ssl=True, smtp_user="fixture", smtp_password="fixture")

    assert _send(mailer, config) is None

    context = smtp_double.events[0][2]
    _assert_verified(context)
    assert smtp_double.events == [
        ("SMTP_SSL", 6, context), ("debug", 0), ("connect", "relay.example.test", 465),
        ("login", "fixture", "fixture"), ("send",), ("close",),
    ]


def test_smtp02_disabled_never_creates_a_client_or_tls_context(mailer, smtp_double, monkeypatch):
    def forbidden():
        pytest.fail("SMTP apagado no debe preparar TLS")

    monkeypatch.setattr(ssl, "create_default_context", forbidden)
    config = Settings(_env_file=None, smtp_starttls=True)

    assert _send(mailer, config, to="not an address", subject="bad\r\nsubject") is None
    assert smtp_double.events == []


@pytest.mark.parametrize("stage,fault,category", [
    ("connect", TimeoutError("synthetic raw timeout"), "timeout"),
    ("connect", OSError("synthetic raw network error"), "connection"),
    ("connect", (421, b"synthetic raw greeting rejection"), "connection"),
    ("ehlo", (500, b"synthetic raw EHLO rejection"), "tls"),
    ("starttls", ssl.SSLCertVerificationError("synthetic raw certificate error"), "tls"),
    ("starttls", smtplib.SMTPNotSupportedError("synthetic raw missing extension"), "tls"),
    ("starttls", smtplib.SMTPResponseException(454, b"synthetic raw STARTTLS error"), "tls"),
    ("login", smtplib.SMTPAuthenticationError(535, b"synthetic raw password echo"), "authentication"),
    ("login", smtplib.SMTPNotSupportedError("synthetic raw auth unsupported"), "authentication"),
    ("send", smtplib.SMTPSenderRefused(550, b"synthetic raw rejection", "person@example.test"), "rejected"),
    ("send", smtplib.SMTPRecipientsRefused({"person@example.test": (550, b"synthetic raw")}), "rejected"),
    ("send", smtplib.SMTPDataError(554, b"synthetic raw body echo"), "rejected"),
    ("send", {"person@example.test": (550, b"synthetic raw partial failure")}, "rejected"),
    ("send", smtplib.SMTPServerDisconnected("synthetic raw disconnect"), "connection"),
    ("send", TimeoutError("synthetic raw post-DATA timeout"), "timeout"),
])
def test_smtp03_failures_close_and_do_not_retry(mailer, smtp_double, smtp_config, capsys, caplog,
                                               stage, fault, category):
    config = smtp_config(smtp_starttls=True, smtp_user="fixture", smtp_password="fixture")
    smtp_double.faults[stage] = fault

    with pytest.raises(mailer.EmailDeliveryError) as raised:
        _send(mailer, config)

    _assert_private(raised, category, capsys, caplog)
    events = [event[0] for event in smtp_double.events]
    full = ["SMTP", "debug", "connect", "ehlo", "starttls", "ehlo", "login", "send"]
    assert events == full[:full.index(stage) + 1] + ["close"]


def test_smtp03_implicit_tls_failure_never_falls_back(mailer, smtp_double, smtp_config, capsys, caplog):
    config = smtp_config(smtp_ssl=True)
    smtp_double.faults["connect"] = ssl.SSLCertVerificationError("synthetic raw certificate")

    with pytest.raises(mailer.EmailDeliveryError) as raised:
        _send(mailer, config)

    _assert_private(raised, "tls", capsys, caplog)
    assert [event[0] for event in smtp_double.events] == ["SMTP_SSL", "debug", "connect", "close"]


def test_smtp03_recognizes_stdlib_wrapped_read_timeout(mailer, smtp_config, monkeypatch, capsys, caplog):
    class SocketDouble:
        def __init__(self):
            self.closed = False

        def makefile(self, mode):
            assert mode == "rb"
            return self

        def readline(self, limit):
            raise TimeoutError("synthetic raw greeting timeout")

        def close(self):
            self.closed = True

    sock = SocketDouble()
    monkeypatch.setattr(smtplib.socket, "getfqdn", lambda: "client.example.test")
    monkeypatch.setattr(smtplib.SMTP, "_get_socket", lambda *_: sock)

    with pytest.raises(mailer.EmailDeliveryError) as raised:
        _send(mailer, smtp_config())

    _assert_private(raised, "timeout", capsys, caplog)
    assert sock.closed


@pytest.mark.parametrize("html", [None, '<p>Hola, José. <a href="https://app.example.test/fixture">Enlace</a></p>'])
def test_smtp04_mime_preserves_utf8_and_optional_html(mailer, smtp_double, smtp_config, html):
    from email import policy
    from email.parser import BytesParser

    assert _send(mailer, smtp_config(), html=html) is None

    message = BytesParser(policy=policy.default).parsebytes(smtp_double.message.as_bytes())
    assert str(message["Subject"]) == "Restablecé tu contraseña"
    assert str(message["From"]) == "reset@example.test"
    assert str(message["To"]) == "person@example.test"
    assert smtp_double.envelope == ("reset@example.test", ["person@example.test"])
    if html is None:
        assert message.get_content_type() == "text/plain"
        parts = [message]
    else:
        assert message.get_content_type() == "multipart/alternative"
        parts = list(message.iter_parts())
        assert [part.get_content_type() for part in parts] == ["text/plain", "text/html"]
        assert parts[1].get_content().rstrip("\r\n") == html
    assert all(part.get_content_charset() == "utf-8" for part in parts)
    assert parts[0].get_content().rstrip("\r\n") == "Hola, José."
    assert not any(event[0] == "login" for event in smtp_double.events)
    assert smtp_double.events[-1] == ("close",)


@pytest.mark.parametrize("invalid", [
    {"to": "person@example.test\r\nBcc: other@example.test"},
    {"to": "Name <person@example.test>"},
    {"to": "person@example.test,other@example.test"},
    {"to": "person@example..test"},
    {"to": " person@example.test"},
    {"to": "person@examplé.test"},
    {"to": "person"},
    {"subject": "synthetic secret\nBcc: other@example.test"},
    {"subject": "synthetic secret\r"},
    {"subject": "synthetic secret\x00"},
    {"subject": "\ud800"},
    {"text": "\ud800"},
    {"html": b"synthetic invalid html"},
])
def test_smtp04_invalid_message_never_connects(mailer, smtp_double, smtp_config, capsys, caplog, invalid):
    with pytest.raises(mailer.EmailDeliveryError) as raised:
        _send(mailer, smtp_config(), **invalid)

    _assert_private(raised, "invalid_message", capsys, caplog)
    assert smtp_double.events == []
