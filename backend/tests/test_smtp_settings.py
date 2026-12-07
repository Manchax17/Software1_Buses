"""Configuración SMTP con entradas sintéticas, sin archivos de entorno."""

import pytest
from pydantic import ValidationError

from compartido.config import Settings


@pytest.fixture
def smtp_settings():
    def build(**values):
        return Settings(_env_file=None, **values)

    return build


def test_smtp02_disabled_defaults_preserve_existing_settings(smtp_settings):
    settings = smtp_settings(environment="production")

    assert settings.smtp_enabled is False
    assert settings.smtp_timeout_seconds == 15
    assert settings.frontend_url is None
    assert (settings.smtp_host, settings.smtp_port) == ("localhost", 1025)
    assert (settings.smtp_user, settings.smtp_password) == ("", "")
    assert settings.smtp_from == "no-reply@transporte.local"
    assert not settings.smtp_starttls and not settings.smtp_ssl


@pytest.mark.parametrize("timeout,port", [(1, 1), (30, 65535)])
def test_smtp02_production_loads_existing_env_names(monkeypatch, smtp_settings, timeout, port):
    values = {
        "ENVIRONMENT": " Production ",
        "SMTP_ENABLED": "true",
        "SMTP_HOST": "relay.example.test",
        "SMTP_PORT": str(port),
        "SMTP_USER": "synthetic-user",
        "SMTP_PASSWORD": "synthetic-password",
        "SMTP_FROM": "reset+app@example.test",
        "SMTP_SSL": "true",
        "SMTP_TIMEOUT_SECONDS": str(timeout),
        "FRONTEND_URL": "https://app.example.test:8443/",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)

    settings = smtp_settings()

    assert settings.smtp_enabled and settings.smtp_ssl and not settings.smtp_starttls
    assert settings.smtp_host == "relay.example.test" and settings.smtp_port == port
    assert settings.smtp_user == "synthetic-user" and settings.smtp_password == "synthetic-password"
    assert settings.smtp_from == "reset+app@example.test"
    assert settings.smtp_timeout_seconds == timeout
    assert settings.frontend_url == "https://app.example.test:8443"


@pytest.mark.parametrize(
    "environment,origin",
    [
        ("local", "http://localhost:5173"),
        ("development", "http://127.9.0.2:5173"),
        ("testing", "http://[::1]:5173"),
        ("production", "https://app.example.test"),
        ("production", "https://[2001:db8::1]:8443"),
    ],
)
def test_smtp02_accepts_only_trusted_origin_forms(smtp_settings, environment, origin):
    settings = smtp_settings(environment=environment, smtp_enabled=True, frontend_url=origin,
                             smtp_starttls=True, smtp_user="fixture", smtp_password="fixture")

    assert settings.frontend_url == origin


@pytest.mark.parametrize(
    "environment,origin",
    [
        ("local", None),
        ("local", ""),
        ("local", "ftp://localhost"),
        ("local", "http://app.example.test"),
        ("local", "http://localhost.attacker.test"),
        ("local", "http://127.001"),
        ("local", "http://[::2]"),
        ("staging", "http://localhost"),
        ("prod", "http://127.0.0.1"),
        ("local", "https:///"),
        ("local", "https://synthetic-user:synthetic-password@example.test"),
        ("local", "https://example.test@"),
        ("local", "https://example.test/path"),
        ("local", "https://example.test//"),
        ("local", "https://example.test/encoded%2fpath"),
        ("local", "https://example.test?"),
        ("local", "https://example.test#"),
        ("local", "https://example.test?query=value"),
        ("local", "https://example.test#fragment"),
        ("local", " https://example.test"),
        ("local", "https://example.test/\n"),
        ("local", "https://exam\tple.test"),
        ("local", "https://example.test/\x00"),
        ("local", "https://example.test\\name"),
        ("local", "https://example.test:"),
        ("local", "https://example.test:0"),
        ("local", "https://example.test:65536"),
        ("local", "https://example.test:no"),
        ("local", "https://example..test"),
        ("local", "https://-example.test"),
        ("local", "https://example.test.0x1"),
        ("local", "https://256.0.0.1"),
        ("local", "https://[::1]other"),
        ("local", "https://[127.0.0.1]"),
        ("local", "https://[fe80::1%25eth0]"),
    ],
)
def test_smtp02_rejects_invalid_origins(smtp_settings, environment, origin):
    with pytest.raises(ValidationError, match="frontend_url"):
        smtp_settings(environment=environment, smtp_enabled=True, frontend_url=origin,
                      smtp_starttls=True, smtp_user="fixture", smtp_password="fixture")


@pytest.mark.parametrize(
    "invalid,field",
    [
        ({"smtp_port": 0}, "smtp_port"),
        ({"smtp_port": 65536}, "smtp_port"),
        ({"smtp_timeout_seconds": 0}, "smtp_timeout_seconds"),
        ({"smtp_timeout_seconds": 31}, "smtp_timeout_seconds"),
        ({"smtp_host": ""}, "smtp_host"),
        ({"smtp_host": "smtp://relay.example.test"}, "smtp_host"),
        ({"smtp_host": "relay.example.test:465"}, "smtp_host"),
        ({"smtp_host": "relay.example.test\r\n"}, "smtp_host"),
        ({"smtp_host": "-relay.example.test"}, "smtp_host"),
        ({"smtp_from": "Name <sender@example.test>"}, "smtp_from"),
        ({"smtp_from": "sender@example.test, another@example.test"}, "smtp_from"),
        ({"smtp_from": "sender@example.test\r\nBcc: other@example.test"}, "smtp_from"),
        ({"smtp_from": "sender..dot@example.test"}, "smtp_from"),
        ({"smtp_from": "sender@example..test"}, "smtp_from"),
        ({"smtp_user": "fixture"}, "smtp_password"),
        ({"smtp_password": "fixture"}, "smtp_user"),
        ({"smtp_user": "fixture\n", "smtp_password": "fixture"}, "smtp_user"),
        ({"smtp_user": "fixture", "smtp_password": "fixture\r"}, "smtp_password"),
        ({"smtp_user": "fixture", "smtp_password": " "}, "smtp_password"),
        ({"smtp_ssl": True, "smtp_starttls": True}, "smtp_starttls"),
        ({"environment": "prod", "smtp_user": "fixture", "smtp_password": "fixture"}, "smtp_starttls"),
        ({"environment": "production", "smtp_ssl": True}, "smtp_user"),
    ],
)
def test_smtp02_rejects_invalid_transport_config(smtp_settings, invalid, field):
    with pytest.raises(ValidationError, match=field):
        smtp_settings(smtp_enabled=True, frontend_url="https://example.test", **invalid)


@pytest.mark.parametrize("field", ["smtp_timeout_seconds", "smtp_host", "frontend_url", "reservation_minutes"])
def test_smtp02_errors_omit_inputs_and_unrelated_secrets(smtp_settings, field, capsys):
    marker = "synthetic-invalid-input"
    secret = "synthetic-unrelated-secret"
    with pytest.raises(ValidationError) as raised:
        smtp_settings(smtp_user="fixture", smtp_password=secret, **{field: f"{marker}\r\n"})

    error = raised.value
    for rendered in (str(error), repr(error), error.json(), repr(error.errors())):
        assert field in rendered
        assert marker not in rendered
        assert secret not in rendered
    assert capsys.readouterr() == ("", "")
