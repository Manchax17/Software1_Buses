"""REC-01–10: API pública, PostgreSQL 18 y transporte SMTP sin red."""

import asyncio
import logging
import smtplib
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from html.parser import HTMLParser
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import psycopg
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from compartido import database, security
from compartido.config import Settings, settings
from helpers import PostgresContainer
from main import app
from usuarios import recovery_limits, service
from usuarios.models import TokenRecuperacion, Usuario

pytestmark = pytest.mark.integration
ISSUE = "/api/usuarios/recuperar"
RESET = "/api/usuarios/restablecer"
LOGIN = "/api/usuarios/ingresar"
ACCEPTED = {"detail": "Si el correo existe, se generó un enlace de recuperación"}
INVALID = {"code": "error_dominio", "detail": "Token inválido o expirado."}
RESET_DONE = {"detail": "Contraseña actualizada"}
BAD_LOGIN = {"code": "no_autenticado", "detail": "Credenciales inválidas."}
ADDRESS = "cuenta-recuperacion@example.com"
OLD_PASSWORD = "clave-de-prueba"
NEW_PASSWORD = "contraseña-nueva"
ORIGIN = "https://recuperacion.example.com:8443"
SUBJECT = "Restablece tu contraseña | TransPamplona"
DIAGNOSTIC = "diagnóstico-smtp-privado-sintético"
TEST_TOKEN = "recuperación sintética /+%&<\"#="


def digest(token):
    return sha256(token.encode()).hexdigest()


def assert_response(response, status, body):
    assert response.status_code == status
    assert response.json() == body


@pytest.fixture(scope="module")
def pg_url():
    with TemporaryDirectory() as docker_config, pytest.MonkeyPatch.context() as env:
        env.setenv("DOCKER_HOST", "unix:///var/run/docker.sock")
        env.setenv("DOCKER_CONFIG", docker_config)
        env.setenv("TESTCONTAINERS_HOST_OVERRIDE", "127.0.0.1")
        env.setenv("TESTCONTAINERS_RYUK_DISABLED", "true")
        container = PostgresContainer(
            "postgres:18-alpine", username="recuperacion", password=uuid4().hex, dbname="recuperacion",
        )
        container.ports["5432"] = ("127.0.0.1", None)
        with container as pg:
            port = int(pg.get_exposed_port(5432))
            wrapped = pg.get_wrapped_container()
            wrapped.reload()
            assert wrapped.attrs["NetworkSettings"]["Ports"]["5432/tcp"] == [
                {"HostIp": "127.0.0.1", "HostPort": str(port)},
            ]
            yield URL.create("postgresql", pg.username, pg.password, "127.0.0.1", port, pg.dbname)


class Store:
    def __init__(self, url):
        self.conninfo = url.render_as_string(hide_password=False)
        self.statements = []

    def connect(self):
        return psycopg.connect(self.conninfo, autocommit=True)

    def query(self, statement, params=()):
        with self.connect() as conn:
            cursor = conn.execute(statement, params)
            return cursor.fetchall() if cursor.description is not None else None

    def user(self, address=ADDRESS, *, active=True, google=False):
        return self.query(
            "INSERT INTO usuario (nombre, correo, estado, password_hash, google_sub) "
            "VALUES ('Cuenta sintética', %s, %s, %s, %s) RETURNING id_usuario",
            (address, "ACTIVO" if active else "INACTIVO", None if google else security.hash_password(OLD_PASSWORD),
             "sub-google-de-prueba" if google else None),
        )[0][0]

    def token(self, user_id, token, expires=None):
        self.query(
            "INSERT INTO token_recuperacion (id_usuario, token_hash, fecha_expiracion) "
            "VALUES (%s, %s, %s) RETURNING id_token",
            (user_id, digest(token), expires or datetime.now(UTC) + timedelta(minutes=10)),
        )

    def tokens(self):
        return self.query("SELECT token_hash, usado FROM token_recuperacion ORDER BY id_token")

    def snapshot(self):
        return (
            self.tokens(), self.query("SELECT estado, password_hash FROM usuario ORDER BY id_usuario"),
            self.query("SELECT last_value, is_called FROM token_recuperacion_id_token_seq"),
        )

    async def wait_for_waiters(self, count):
        async with asyncio.timeout(5):
            while True:
                waiters = await asyncio.to_thread(self.query, """
                    SELECT count(*) FROM pg_stat_activity WHERE application_name = 'api-recuperacion'
                    AND cardinality(pg_blocking_pids(pid)) > 0
                """)
                if waiters == [(count,)]:
                    return
                await asyncio.sleep(0.01)


@pytest.fixture
async def store(pg_url, monkeypatch):
    db = Store(pg_url)
    with db.connect() as conn:
        assert 180000 <= conn.info.server_version < 190000
    engine = create_async_engine(
        pg_url.set(drivername="postgresql+asyncpg"), poolclass=NullPool,
        connect_args={"server_settings": {"application_name": "api-recuperacion"}},
    )

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def record_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        db.statements.append(statement)

    # La dependencia real abre y cierra un AsyncSession por solicitud, sin pool compartido.
    monkeypatch.setattr(database, "SessionFactory", async_sessionmaker(engine, expire_on_commit=False, autoflush=False))
    try:
        tables = [Usuario.__table__, TokenRecuperacion.__table__]
        async with engine.begin() as conn:
            await conn.run_sync(Usuario.metadata.create_all, tables=tables)
        db.statements.clear()
        yield db
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Usuario.metadata.drop_all, tables=[TokenRecuperacion.__table__, Usuario.__table__])
        await engine.dispose()


class Mailbox:
    def __init__(self, store):
        self.store = store
        self.messages = []
        self.started = Event()
        self.unblock = Event()
        self.blocking = 0
        self.fail_first = False
        self.loop_thread = get_ident()

    def transport(self, *, timeout):
        mailbox = self

        class SMTP:
            def set_debuglevel(self, level):
                assert level == 0

            def connect(self, host, port):
                assert (host, port, timeout) == ("smtp.example.com", 2525, 2)
                return 220, b"simulated"

            def send_message(self, message, *, from_addr, to_addrs):
                assert get_ident() != mailbox.loop_thread
                assert from_addr == "emisor@example.com"
                assert to_addrs == [str(message["To"])]
                # Una conexión independiente, abierta en el propio hilo SMTP, debe ver el commit.
                snapshot = mailbox.store.tokens()
                first = not mailbox.messages
                mailbox.messages.append((message, snapshot))
                mailbox.started.set()
                if len(mailbox.messages) <= mailbox.blocking:
                    assert mailbox.unblock.wait(10), "SMTP simulado no se desbloqueó"
                if mailbox.fail_first and first:
                    raise smtplib.SMTPDataError(554, DIAGNOSTIC.encode())
                return {}

            def close(self):
                pass

        return SMTP()


@pytest.fixture
async def mail(store, monkeypatch):
    config = Settings(_env_file=None, environment="local", smtp_enabled=True, smtp_host="smtp.example.com",
                      smtp_port=2525, smtp_from="emisor@example.com", smtp_timeout_seconds=2, frontend_url=ORIGIN)
    for field in ("environment", "frontend_url", "smtp_enabled", "smtp_host", "smtp_port", "smtp_from",
                  "smtp_timeout_seconds", "smtp_user", "smtp_password", "smtp_ssl", "smtp_starttls"):
        monkeypatch.setattr(settings, field, getattr(config, field))
    mailbox = Mailbox(store)
    monkeypatch.setattr(smtplib, "SMTP", mailbox.transport)
    return mailbox


@pytest.fixture(autouse=True)
def isolated_recovery_state(monkeypatch):
    monkeypatch.setattr(service, "_failed_attempts", {})


class API:
    def __init__(self, host, sent=None):
        async def observed(scope, receive, send):
            async def forward(message):
                await send(message)
                if sent is not None:
                    sent(message)

            await app(scope, receive, forward)

        self.client = AsyncClient(transport=ASGITransport(app=observed, client=(host, 35200)),
                                  base_url="https://host-de-la-solicitud.example")

    async def __aenter__(self):
        await self.client.__aenter__()
        return self

    async def __aexit__(self, *args):
        await self.client.__aexit__(*args)

    async def issue(self, address=ADDRESS, **kwargs):
        return await self.client.post(ISSUE, json={"correo": address}, **kwargs)

    async def reset(self, token, password=NEW_PASSWORD):
        return await self.client.post(RESET, json={"token": token, "password": password})

    async def login(self, password, address=ADDRESS):
        return await self.client.post(LOGIN, json={"correo": address, "password": password})


def token_from(message):
    urls = [line for line in message.get_body(preferencelist=("plain",)).get_content().splitlines()
            if line.startswith("https://")]
    assert len(urls) == 1
    return parse_qs(urlsplit(urls[0]).fragment, strict_parsing=True)["token"][0], urls[0]


class Template(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.viewport = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.refs.extend((tag, attrs[key]) for key in ("href", "src", "action") if key in attrs)
        self.viewport |= tag == "meta" and attrs.get("name") == "viewport"


async def test_rec01_issue_persists_before_smtp_after_response_and_renders_template(store, mail, monkeypatch, caplog):
    store.user()
    monkeypatch.setattr(service.secrets, "token_urlsafe", lambda _: TEST_TOKEN)
    mail.blocking = 1
    now = datetime.now(UTC)
    monkeypatch.setattr(service, "_now", lambda: now)
    caplog.set_level(logging.INFO)
    final_sent = asyncio.Event()
    events = []

    def observe(message):
        if message["type"] == "http.response.body" and not message.get("more_body"):
            events.append((message["body"], mail.started.is_set()))
            final_sent.set()

    async with API("198.51.100.1", observe) as api:
        issue = asyncio.create_task(api.issue("  " + ADDRESS.upper() + "  ", headers={
            "Host": "no-confiable.example", "Origin": "https://no-confiable.example",
            "Referer": "https://no-confiable.example/", "X-Forwarded-Host": "no-confiable.example",
        }))
        try:
            await asyncio.wait_for(final_sent.wait(), 5)
            assert await asyncio.to_thread(mail.started.wait, 3), "No hubo entrega SMTP después de 202"
            assert not issue.done()  # ASGITransport espera la tarea; el cuerpo ya salió por ASGI.
            assert events == [(b'{"detail":"Si el correo existe, se gener\xc3\xb3 un enlace de recuperaci\xc3\xb3n"}', False)]
            assert store.tokens() == [(digest(TEST_TOKEN), False)]
        finally:
            mail.unblock.set()
            response = await issue
    assert_response(response, 202, ACCEPTED)
    [(message, snapshot)] = mail.messages
    assert snapshot == [(digest(TEST_TOKEN), False)]
    assert store.query("SELECT creado_en, fecha_expiracion FROM token_recuperacion") == [
        (now, now + timedelta(minutes=30)),
    ]
    assert str(message["Subject"]) == SUBJECT
    assert str(message["To"]) == ADDRESS
    assert message.get_content_type() == "multipart/alternative"
    token, url = token_from(message)
    assert token == TEST_TOKEN
    parsed = urlsplit(url)
    assert (parsed.scheme, parsed.netloc, parsed.path, parsed.query) == ("https", "recuperacion.example.com:8443", "/recuperar", "")
    assert ADDRESS not in url and "%23%3D" in parsed.fragment and "<" not in url
    html = message.get_body(preferencelist=("html",)).get_content()
    template = Template()
    template.feed(html)
    assert template.viewport and template.refs == [("a", url)]
    for part in (message.get_body(preferencelist=("plain",)), message.get_body(preferencelist=("html",))):
        assert part.get_content_charset() == "utf-8"
        assert "Restablecer contraseña" in part.get_content()
        assert "30 minutos" in part.get_content()
        assert "ignora este mensaje" in part.get_content().lower()
    assert not any(value in caplog.text for value in (TEST_TOKEN, ADDRESS, url, OLD_PASSWORD))


@pytest.mark.parametrize("kind", ["nonexistent", "inactive", "google"], ids=["missing", "inactive", "google"])
async def test_rec02_ineligible_issuance_does_not_write_or_send(store, mail, kind):
    address = f"{kind}@example.com"
    if kind != "nonexistent":
        user = store.user(address, active=kind != "inactive", google=kind == "google")
        store.token(user, TEST_TOKEN)
    before = store.snapshot()
    async with API("198.51.100.2") as api:
        assert_response(await api.issue(address), 202, ACCEPTED)
        if kind != "nonexistent":
            assert_response(await api.reset(TEST_TOKEN), 400, INVALID)
    assert store.snapshot() == before
    assert not mail.messages


@pytest.mark.parametrize("action", ["issue", "reset"])
async def test_rec03_real_deferred_commit_failure_rolls_back_and_never_sends(store, mail, caplog, action):
    address = f"commit-{action}@example.com"
    user = store.user(address)
    store.token(user, TEST_TOKEN)
    store.query("""
        CREATE FUNCTION reject_recovery_commit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'diagnóstico-commit-privado-sintético'; END;
        $$
    """)
    operation = "INSERT" if action == "issue" else "UPDATE"
    store.query(f"""
        CREATE CONSTRAINT TRIGGER reject_recovery_commit AFTER {operation} ON token_recuperacion
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION reject_recovery_commit()
    """)
    before = store.snapshot()
    caplog.set_level(logging.INFO)
    try:
        async with API("198.51.100.3") as api:
            if action == "issue":
                assert_response(await api.issue(address), 202, ACCEPTED)
                # PostgreSQL no revierte el avance de una secuencia tras un INSERT fallido al confirmar.
                assert store.snapshot()[:2] == before[:2]
            else:
                assert_response(await api.reset(TEST_TOKEN), 503, {
                    "code": "base_datos_no_disponible", "detail": "No se pudo restablecer la contraseña.",
                })
                assert store.snapshot() == before
        assert not mail.messages
        assert not any(value in caplog.text for value in (
            "diagnóstico-commit-privado-sintético", address, TEST_TOKEN, NEW_PASSWORD,
        ))
    finally:
        store.query("DROP TRIGGER reject_recovery_commit ON token_recuperacion")
        store.query("DROP FUNCTION reject_recovery_commit()")
    async with API("198.51.100.3") as api:
        if action == "issue":
            assert_response(await api.issue(address), 202, ACCEPTED)
            assert len(mail.messages) == 1
        else:
            assert_response(await api.reset(TEST_TOKEN), 200, RESET_DONE)
            assert not mail.messages


async def test_rec04_old_smtp_failure_does_not_retry_or_invalidate_newer_mail(store, mail, caplog):
    address = "delivery@example.com"
    store.user(address)
    mail.blocking = 1
    mail.fail_first = True
    caplog.set_level(logging.INFO)
    async with API("198.51.100.4") as api:
        first = asyncio.create_task(api.issue(address))
        try:
            assert await asyncio.to_thread(mail.started.wait, 3)
            assert_response(await asyncio.wait_for(api.issue(address), 5), 202, ACCEPTED)
            assert len(mail.messages) == 2
        finally:
            mail.unblock.set()
            assert_response(await first, 202, ACCEPTED)
        old, new = [token_from(message)[0] for message, _ in mail.messages]
        assert store.tokens() == [(digest(old), True), (digest(new), False)]
        assert_response(await api.reset(old), 400, INVALID)
        assert_response(await api.reset(new), 200, RESET_DONE)
    assert len(mail.messages) == 2
    assert "rejected" in caplog.text
    assert not any(value in caplog.text for value in (DIAGNOSTIC, address, old, new))


async def test_rec05_rec06_reset_commits_changes_across_requests_and_rejects_reuse(store):
    user = store.user()
    store.token(user, TEST_TOKEN)
    async with API("198.51.100.5") as api:
        login = await api.login(OLD_PASSWORD)
        assert login.status_code == 200
        assert login.json()["usuario"] == {"id_usuario": user, "correo": ADDRESS, "nombre": "Cuenta sintética",
                                          "estado": "ACTIVO", "rol": "CLIENTE"}
        locked = {"code": "cuenta_bloqueada", "detail": "Cuenta bloqueada temporalmente por intentos fallidos."}
        for _ in range(5):
            assert_response(await api.login("contraseña-incorrecta"), 401, BAD_LOGIN)
        assert_response(await api.login(OLD_PASSWORD), 423, locked)
        assert_response(await api.reset(TEST_TOKEN), 200, RESET_DONE)
        assert store.tokens() == [(digest(TEST_TOKEN), True)]
        assert_response(await api.login(OLD_PASSWORD), 401, BAD_LOGIN)
        login = await api.login(NEW_PASSWORD)
        assert login.status_code == 200
        assert security.decode_access_token(login.json()["access_token"])["sub"] == str(user)
        assert login.json()["usuario"]["correo"] == ADDRESS
        before = store.snapshot()
        assert_response(await api.reset(TEST_TOKEN, OLD_PASSWORD), 400, INVALID)
        assert store.snapshot() == before


async def test_rec06_invalid_expired_and_invalid_payload_do_not_leak_or_write(store, caplog):
    user = store.user()
    fixed = datetime.now(UTC)
    store.token(user, TEST_TOKEN, expires=fixed)
    before = store.snapshot()
    caplog.set_level(logging.INFO)
    async with API("198.51.100.6") as api:
        for token in (TEST_TOKEN, "token-inexistente-sintético"):
            assert_response(await api.reset(token), 400, INVALID)
        response = await api.reset(TEST_TOKEN, "secreto")
        assert_response(response, 422, {"detail": [{"type": "string_too_short", "loc": ["body", "password"],
                                                   "msg": "String should have at least 8 characters"}]})
        response = await api.client.post(RESET, content='{"token":"secreto-sintético',
                                         headers={"Content-Type": "application/json"})
        assert_response(response, 422, {"detail": [{"type": "json_invalid", "loc": ["body", 9],
                                                   "msg": "JSON decode error"}]})
    assert store.snapshot() == before
    assert not any(value in caplog.text for value in (TEST_TOKEN, "secreto", "secreto-sintético"))


async def test_rec07_rec08_simultaneous_issuers_replace_prior_tokens(store, mail):
    address = "concurrent-issue@example.com"
    user = store.user(address)
    store.token(user, TEST_TOKEN)
    async with API("198.51.100.7") as api:
        with store.connect() as blocker, blocker.transaction():
            blocker.execute("SELECT id_usuario FROM usuario WHERE id_usuario = %s FOR UPDATE", (user,))
            first = asyncio.create_task(api.issue(address))
            second = asyncio.create_task(api.issue(address))
            await store.wait_for_waiters(2)
            assert not mail.messages
            assert store.tokens() == [(digest(TEST_TOKEN), False)]
        for response in await asyncio.gather(first, second):
            assert_response(response, 202, ACCEPTED)
        assert len(mail.messages) == 2
        [(old, old_used), (previous, previous_used), (newest, newest_used)] = store.tokens()
        assert old == digest(TEST_TOKEN) and old_used and previous_used and not newest_used
        issued = {digest(token_from(message)[0]): token_from(message)[0] for message, _ in mail.messages}
        assert set(issued) == {previous, newest}
        assert_response(await api.reset(TEST_TOKEN), 400, INVALID)
        assert_response(await api.reset(issued[previous]), 400, INVALID)
        assert_response(await api.reset(issued[newest]), 200, RESET_DONE)


async def test_rec08_simultaneous_consumers_only_one_persists(store):
    user = store.user()
    store.token(user, TEST_TOKEN)
    async with API("198.51.100.8") as api:
        with store.connect() as blocker, blocker.transaction():
            blocker.execute("SELECT id_usuario FROM usuario WHERE id_usuario = %s FOR UPDATE", (user,))
            first = asyncio.create_task(api.reset(TEST_TOKEN, NEW_PASSWORD))
            second = asyncio.create_task(api.reset(TEST_TOKEN, "otra-contraseña"))
            await store.wait_for_waiters(2)
        responses = await asyncio.gather(first, second)
        assert sorted(response.status_code for response in responses) == [200, 400]
        winner = responses[0].status_code == 200
        assert_response(responses[0], 200 if winner else 400, RESET_DONE if winner else INVALID)
        assert_response(responses[1], 400 if winner else 200, INVALID if winner else RESET_DONE)
        assert store.tokens() == [(digest(TEST_TOKEN), True)]
        assert_response(await api.login(OLD_PASSWORD), 401, BAD_LOGIN)
        assert (await api.login(NEW_PASSWORD if winner else "otra-contraseña")).status_code == 200
        assert_response(await api.login("otra-contraseña" if winner else NEW_PASSWORD), 401, BAD_LOGIN)


async def test_rec08_consumer_rechecks_token_after_waiting_for_issuer(store, mail):
    address = "issue-versus-reset@example.com"
    user = store.user(address)
    store.token(user, TEST_TOKEN)
    async with API("198.51.100.18") as api:
        with store.connect() as blocker, blocker.transaction():
            blocker.execute("SELECT id_usuario FROM usuario WHERE id_usuario = %s FOR UPDATE", (user,))
            issue = asyncio.create_task(api.issue(address))
            await store.wait_for_waiters(1)
            reset = asyncio.create_task(api.reset(TEST_TOKEN))
            await store.wait_for_waiters(2)
        assert_response(await issue, 202, ACCEPTED)
        assert_response(await reset, 400, INVALID)
        [(message, _)] = mail.messages
        assert store.tokens() == [(digest(TEST_TOKEN), True), (digest(token_from(message)[0]), False)]
        assert (await api.login(OLD_PASSWORD, address)).status_code == 200


async def test_rec09_disabled_does_not_open_database_invalidate_or_send(store, mail, monkeypatch):
    address = "disabled@example.com"
    user = store.user(address)
    store.token(user, TEST_TOKEN)
    before = store.snapshot()
    monkeypatch.setattr(settings, "smtp_enabled", False)
    async with API("198.51.100.9") as api:
        assert_response(await api.issue(address), 202, ACCEPTED)
        assert store.snapshot() == before
        assert not store.statements and not mail.messages
        # SMTP apagado no bloquea el consumo de un token ya entregado.
        assert_response(await api.reset(TEST_TOKEN), 200, RESET_DONE)
    assert store.tokens() == [(digest(TEST_TOKEN), True)]


async def test_rec10_account_limit_normalizes_and_spans_ips(store, mail):
    address = "rate-account@example.com"
    store.user(address)
    async with API("198.51.100.10") as api:
        for _ in range(3):
            assert_response(await api.issue(address), 202, ACCEPTED)
    before = store.snapshot()
    store.statements.clear()
    async with API("198.51.100.11") as api:
        assert_response(await api.issue(f"  {address.upper()}  "), 202, ACCEPTED)
    assert len(mail.messages) == 3
    assert store.snapshot() == before and not store.statements


async def test_rec10_ip_limit_covers_missing_addresses_and_ignores_forwarding_headers(store, mail):
    address = "rate-ip@example.com"
    store.user(address)
    before = store.snapshot()
    async with API("198.51.100.12") as api:
        for i in range(20):
            assert_response(await api.issue(f"missing-{i}@example.com"), 202, ACCEPTED)
        store.statements.clear()
        assert_response(await api.issue(address, headers={"X-Forwarded-For": "203.0.113.20",
                                                           "Forwarded": "for=203.0.113.21",
                                                           "X-Real-IP": "203.0.113.22"}), 202, ACCEPTED)
    assert store.snapshot() == before and not store.statements and not mail.messages
    async with API("203.0.113.20") as api:
        assert_response(await api.issue(address), 202, ACCEPTED)
    assert len(mail.messages) == 1


async def test_rec01_rec10_queue_is_bounded_and_reuses_completed_slots(store, mail):
    addresses = [f"inflight-{i}@example.com" for i in range(5)]
    for address in [*addresses, "response-aborted@example.com"]:
        store.user(address)

    def disconnected(message):
        if message["type"] == "http.response.body":
            raise OSError("Conexión ASGI interrumpida")

    async with API("198.51.100.19", disconnected) as api:
        with pytest.raises(OSError, match="Conexión ASGI interrumpida"):
            await api.issue("response-aborted@example.com")
    assert len(store.tokens()) == 1 and not mail.messages

    mail.blocking = 4
    async with API("198.51.100.20") as api:
        pending = [asyncio.create_task(api.issue(address)) for address in addresses[:4]]
        try:
            async with asyncio.timeout(5):
                while len(mail.messages) < 4:
                    await asyncio.sleep(0.01)
            before = store.snapshot()
            store.statements.clear()
            assert_response(await asyncio.wait_for(api.issue(addresses[4]), 1), 202, ACCEPTED)
            assert store.snapshot() == before and not store.statements
        finally:
            mail.unblock.set()
            for response in await asyncio.gather(*pending):
                assert_response(response, 202, ACCEPTED)
        assert_response(await api.issue(addresses[4]), 202, ACCEPTED)
    assert len(mail.messages) == 5


async def test_rec06_token_can_expire_while_consumer_waits_for_user_lock(store, monkeypatch):
    user = store.user()
    expires = datetime.now(UTC) + timedelta(minutes=10)
    current = expires - timedelta(seconds=1)
    monkeypatch.setattr(service, "_now", lambda: current)
    store.token(user, TEST_TOKEN, expires)
    before = store.snapshot()
    async with API("198.51.100.21") as api:
        with store.connect() as blocker, blocker.transaction():
            blocker.execute("SELECT id_usuario FROM usuario WHERE id_usuario = %s FOR UPDATE", (user,))
            reset = asyncio.create_task(api.reset(TEST_TOKEN))
            await store.wait_for_waiters(1)
            current = expires
        assert_response(await reset, 400, INVALID)
    assert store.snapshot() == before


@pytest.mark.parametrize("dimension", ["addresses", "ips"])
async def test_rec10_full_keyspace_fails_closed_and_expires_at_15_minutes(store, mail, monkeypatch, dimension):
    address = f"rate-capacity-{dimension}@example.com"
    store.user(address)
    elapsed = 0
    limits = recovery_limits.RecoveryLimits(clock=lambda: elapsed, **{f"max_{dimension}": 1})
    monkeypatch.setattr(recovery_limits, "limits", limits)
    async with API("198.51.100.22") as known, API("198.51.100.23") as unknown:
        first = "missing-capacity@example.com" if dimension == "addresses" else address
        target = known if dimension == "addresses" else unknown
        assert_response(await known.issue(first), 202, ACCEPTED)
        count = len(mail.messages)
        before = store.snapshot()
        store.statements.clear()
        elapsed = 899
        assert_response(await target.issue(address), 202, ACCEPTED)
        assert store.snapshot() == before and not store.statements and len(mail.messages) == count
        elapsed = 900
        assert_response(await target.issue(address), 202, ACCEPTED)
        assert len(mail.messages) == count + 1
