"""Contrato HTTP de Google con firma real local y persistencia simulada."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http.cookies import SimpleCookie
from time import time
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Integer, MetaData, create_engine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from compartido import security
from compartido.config import Settings, settings
from compartido.database import get_session
from main import app
from usuarios import recovery_mail
from usuarios.models import Sesion, TokenRecuperacion, Usuario
from usuarios.router import get_recovery_session_factory

GOOGLE = "/api/usuarios/google"
LOGIN = f"{GOOGLE}/ingresar"
CHALLENGE = f"{GOOGLE}/desafio"
CLIENT_ID = "simulado.apps.googleusercontent.com"
GMAIL = "cliente@gmail.com"
SUBJECT = "usuario-google-simulado"
BAD_CHALLENGE = {"code": "no_autenticado", "detail": "Desafío de Google inválido o vencido."}
BAD_CREDENTIAL = {"code": "no_autenticado", "detail": "Credencial de Google inválida."}
BAD_EMAIL = {"code": "no_autenticado", "detail": "Google no verifica la autoridad del correo."}
COLLISION = {"code": "conflicto", "detail": "El correo ya está registrado."}
ACCEPTED_RECOVERY = {"detail": "Si el correo existe, se generó un enlace de recuperación"}


@pytest.fixture
def engine():
    # Conserva las consultas ORM y las transacciones; no requiere drivers ni servicios externos.
    engine = create_engine("sqlite://")
    metadata = MetaData()
    for cls in (Usuario, TokenRecuperacion):
        table = cls.__table__.to_metadata(metadata)
        next(iter(table.primary_key.columns)).type = Integer()
    # ``sesion`` usa un id en texto (el ``sid`` del JWT): se copia tal cual.
    Sesion.__table__.to_metadata(metadata)
    metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def _bind_session_mock(session, db):
    for method in ("get", "execute", "add", "flush", "refresh", "commit", "rollback"):
        getattr(session, method).side_effect = getattr(db, method)


def usuarios_agregados(session) -> list[Usuario]:
    """Altas de cuenta pedidas a la sesión (las filas de ``Sesion`` no cuentan)."""
    return [call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], Usuario)]


@pytest.fixture
async def http(engine, monkeypatch):
    with Session(engine, expire_on_commit=False) as db:
        session = Mock(spec=AsyncSession)
        _bind_session_mock(session, db)
        monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as client:
            yield client, session


@pytest.fixture(scope="module")
def keys():
    return tuple(rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


@pytest.fixture
def provider(monkeypatch, keys):
    monkeypatch.setitem(settings.__dict__, "google_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "environment", "test")
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(keys[0].public_key(), as_dict=True)
    jwk.update(kid="test-key", alg="RS256", use="sig")

    def jwks(client):
        assert client.uri == "https://www.googleapis.com/oauth2/v3/certs"
        assert 0 < client.timeout <= 5
        return {"keys": [jwk]}

    fetch = Mock(side_effect=jwks)
    # Intercepta el transporte; la selección de clave y la firma se comprueban con PyJWT.
    def fetch_data(client):
        result = fetch(client)
        if client.jwk_set_cache is not None:
            client.jwk_set_cache.put(result)
        return result

    get_jwk_set = jwt.PyJWKClient.get_jwk_set
    seen = set()

    def isolated_cache(client, refresh=False):
        if client not in seen:
            seen.add(client)
            if client.jwk_set_cache is not None:
                client.jwk_set_cache.put(None)
        return get_jwk_set(client, refresh=refresh)

    monkeypatch.setattr(jwt.PyJWKClient, "get_jwk_set", isolated_cache)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", fetch_data)

    def sign(nonce, *, key=0, alg="RS256", kid="test-key", omit=None, **changes):
        claims = {
            "iss": "https://accounts.google.com", "aud": CLIENT_ID,
            "sub": SUBJECT, "exp": int(time()) + 300, "nonce": nonce,
            "email": GMAIL, "email_verified": True, "name": "Cliente Simulado",
            "rol": "ADMINISTRADOR",
        }
        claims.update(changes)
        if omit is not None:
            claims.pop(omit)
        signing_key = keys[key] if alg == "RS256" else "una-clave-exclusivamente-simulada-para-el-test"
        return jwt.encode(claims, signing_key, algorithm=alg, headers={"kid": kid})

    return sign, fetch


async def challenge(client):
    response = await client.get(CHALLENGE)
    assert response.status_code == 200
    assert set(response.json()) == {"client_id", "nonce"}
    assert response.json()["client_id"] == CLIENT_ID
    assert response.headers["cache-control"] == "no-store"
    return response.json()["nonce"], next(iter(SimpleCookie(response.headers["set-cookie"]).values()))


async def google_login(client, sign, **claims):
    nonce, _ = await challenge(client)
    return await client.post(LOGIN, json={"credential": sign(nonce, **claims)})


def assert_response(response, status, body):
    assert response.status_code == status
    assert response.json() == body


def assert_token(response, *, name, email):
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "usuario"}
    assert body["token_type"] == "bearer"
    user = body["usuario"]
    assert user == {
        "id_usuario": user["id_usuario"], "nombre": name, "correo": email,
        "estado": "ACTIVO", "rol": "CLIENTE",
    }
    assert security.decode_access_token(body["access_token"])["sub"] == str(user["id_usuario"])
    return body


async def test_google_disabled_by_default_and_retired_route_stays_unavailable(http, monkeypatch):
    client, session = http
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    configured = Settings(_env_file=None)
    monkeypatch.setitem(settings.__dict__, "google_client_id", getattr(configured, "google_client_id", None))
    for response in (await client.get(CHALLENGE), await client.post(LOGIN, json={"credential": "simulado"})):
        assert_response(response, 503, {"code": "google_no_configurado", "detail": "Google no está configurado."})
        assert "set-cookie" not in response.headers
    assert_response(await client.post("/api/v1/usuarios/auth/google"), 404, {"detail": "Not Found"})
    assert not session.mock_calls


@pytest.mark.parametrize(("environment", "secure"), [("test", False), ("local", False), ("production", True)])
async def test_challenge_cookie_is_short_lived_http_only_and_strict(http, provider, monkeypatch, environment, secure):
    client, session = http
    monkeypatch.setattr(settings, "environment", environment)
    nonce, cookie = await challenge(client)
    next_nonce, _ = await challenge(client)
    assert nonce and next_nonce != nonce
    assert cookie.value != nonce
    assert cookie["httponly"]
    assert cookie["samesite"].lower() == "strict"
    assert bool(cookie["secure"]) is secure
    assert 0 < int(cookie["max-age"]) <= 300
    if secure:
        assert cookie.key.startswith("__Host-") and not cookie["domain"] and cookie["path"] == "/"
    assert not session.mock_calls


@pytest.mark.parametrize("cookie_case", ["missing", "tampered", "expired", "app-session"])
async def test_cookie_is_required_and_verified_before_contacting_google(http, provider, cookie_case):
    client, session = http
    sign, fetch = provider
    nonce, cookie = await challenge(client)
    credential = sign(nonce)
    client.cookies.clear()
    if cookie_case == "tampered":
        client.cookies.set(cookie.key, "x" + cookie.value)
    elif cookie_case == "expired":
        client.cookies.set(cookie.key, cookie.value)
    elif cookie_case == "app-session":
        client.cookies.set(cookie.key, security.create_access_token("1", session_id="sesion-de-prueba"))
    future = time() + 301 if cookie_case == "expired" else time()
    with patch("time.time", return_value=future):
        response = await client.post(LOGIN, json={"credential": credential})
    assert_response(response, 401, BAD_CHALLENGE)
    fetch.assert_not_called()
    assert not session.mock_calls


@pytest.mark.parametrize("changes", [
    {"iss": "https://invalid.example"}, {"aud": "otro-cliente"}, {"sub": ""},
    {"sub": 101}, {"sub": "x" * 256}, {"exp": 1}, {"exp": []}, {"omit": "exp"},
    {"omit": "sub"}, {"omit": "nonce"}, {"key": 1}, {"alg": "HS256"}, {"kid": "unknown"},
], ids=["issuer", "audience", "empty-sub", "numeric-sub", "long-sub", "expired", "bad-exp", "missing-exp",
        "missing-sub", "missing-nonce", "signature", "algorithm", "unknown-key"])
async def test_invalid_google_claims_or_signature_do_not_reach_db(http, provider, changes):
    client, session = http
    sign, _ = provider
    assert_response(await google_login(client, sign, **changes), 401, BAD_CREDENTIAL)
    assert not session.mock_calls


async def test_token_for_another_challenge_does_not_reach_db(http, provider):
    client, session = http
    sign, _ = provider
    first, _ = await challenge(client)
    await challenge(client)
    assert_response(await client.post(LOGIN, json={"credential": sign(first)}), 401, BAD_CREDENTIAL)
    assert not session.mock_calls


async def test_google_key_failure_is_sanitized(http, provider):
    client, session = http
    sign, fetch = provider
    fetch.side_effect = jwt.exceptions.PyJWKClientConnectionError("upstream diagnostic")
    response = await google_login(client, sign)
    assert_response(response, 502, {"code": "google_no_disponible", "detail": "No se pudieron verificar las claves de Google."})
    assert not session.mock_calls


async def test_invalid_payload_does_not_echo_input(http, provider):
    client, session = http
    assert_response(await client.post(LOGIN, json={"credential": "x" * 9000}), 422,
                    {"detail": "Solicitud de Google inválida."})
    assert not session.mock_calls


@pytest.mark.parametrize("changes", [
    {"email": "tercero@example.com"}, {"email": "tercero@example.com", "hd": ""},
    {"email_verified": False}, {"email_verified": "true"}, {"omit": "email"},
], ids=["third-party", "empty-hosted-domain", "unverified", "non-boolean-verification", "missing-email"])
async def test_provisioning_requires_google_to_be_authoritative(http, provider, changes):
    client, session = http
    sign, _ = provider
    assert_response(await google_login(client, sign, **changes), 401, BAD_EMAIL)
    session.add.assert_not_called()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize(("email", "extra"), [(GMAIL, {}), ("workspace@example.com", {"hd": "example.com"})])
async def test_creates_customer_and_returns_same_account_by_sub_not_email(http, provider, email, extra):
    client, session = http
    sign, fetch = provider
    nonce, cookie = await challenge(client)
    credential = sign(nonce, email=email.upper(), **extra)
    created = await client.post(LOGIN, json={"credential": credential})
    body = assert_token(created, name="Cliente Simulado", email=email)
    assert created.headers["cache-control"] == "no-store"
    assert SimpleCookie(created.headers["set-cookie"])[cookie.key]["max-age"] == "0"
    assert_response(await client.post(LOGIN, json={"credential": credential}), 401, BAD_CHALLENGE)
    assert len(usuarios_agregados(session)) == 1
    # Alta de la cuenta y apertura de su sesión persistente son dos confirmaciones.
    assert session.commit.await_count == 2
    response = await client.get("/api/usuarios/yo", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert_response(response, 200, body["usuario"])

    returning = await google_login(client, sign, iss="accounts.google.com", email="otro@example.com", email_verified=False)
    assert assert_token(returning, name="Cliente Simulado", email=email)["usuario"] == body["usuario"]
    # Volver a entrar no crea otra cuenta, pero sí abre una sesión nueva (claim ``sid``).
    assert len(usuarios_agregados(session)) == 1
    session.commit.assert_awaited()
    fetch.assert_called_once()


@pytest.mark.parametrize("role", ["CLIENTE", "ADMINISTRADOR"])
async def test_matching_email_does_not_link_or_alter_existing_account(http, provider, role):
    client, session = http
    sign, _ = provider
    account = Usuario(nombre="Local", correo=GMAIL.upper(), password_hash=security.hash_password("clave-simulada"), rol=role)
    session.add(account)
    await session.commit()
    session.reset_mock()
    assert_response(await google_login(client, sign), 409, COLLISION)
    session.add.assert_not_called()
    session.commit.assert_not_awaited()
    local = await client.post("/api/usuarios/ingresar", json={"correo": GMAIL, "password": "clave-simulada"})
    assert local.status_code == 200
    assert local.json()["usuario"] == {
        "id_usuario": account.id_usuario, "nombre": "Local", "correo": GMAIL.upper(), "estado": "ACTIVO", "rol": role,
    }


async def test_returning_inactive_account_has_no_session(http, provider):
    client, session = http
    sign, _ = provider
    body = assert_token(await google_login(client, sign), name="Cliente Simulado", email=GMAIL)
    account = await session.get(Usuario, body["usuario"]["id_usuario"])
    account.estado = "INACTIVO"
    await session.commit()
    session.reset_mock()
    assert_response(await google_login(client, sign), 403, {"code": "sin_permiso", "detail": "La cuenta está inactiva."})
    session.add.assert_not_called()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("same_identity", [True, False], ids=["sub-and-email", "email-only"])
@pytest.mark.parametrize("winner_visible", [True, False], ids=["before-email-lookup", "after-email-lookup"])
async def test_concurrent_provision_does_not_duplicate_or_link(http, provider, same_identity, winner_visible):
    client, session = http
    sign, _ = provider
    first = await google_login(client, sign, sub=SUBJECT if same_identity else "otro-sub")
    winner = assert_token(first, name="Cliente Simulado", email=GMAIL)
    # Oculta la fila ganadora en las lecturas anteriores a su commit.
    execute = session.execute.side_effect
    no_row = Mock()
    no_row.scalar_one_or_none.return_value = None
    session.reset_mock()
    hidden_reads = 1 if winner_visible else 2

    def lookup(statement):
        if session.execute.await_count <= hidden_reads:
            return no_row
        return execute(statement)

    session.execute.side_effect = lookup
    response = await google_login(client, sign)
    if same_identity:
        assert assert_token(response, name="Cliente Simulado", email=GMAIL)["usuario"] == winner["usuario"]
    else:
        assert_response(response, 409, COLLISION)
    if winner_visible:
        assert usuarios_agregados(session) == []
        session.rollback.assert_not_awaited()
    else:
        assert len(usuarios_agregados(session)) == 1
        session.rollback.assert_awaited_once()
    if same_identity:
        # La sesión ganadora termina autenticada: se abre su sesión persistente.
        session.commit.assert_awaited_once()
    else:
        session.commit.assert_not_awaited()


@pytest.fixture
def recovery_job(engine, monkeypatch):
    monkeypatch.setattr(settings, "smtp_enabled", True)
    monkeypatch.setattr(settings, "frontend_url", "https://recuperacion.example.com")
    sender = Mock(spec=recovery_mail.send_email)
    monkeypatch.setattr(recovery_mail, "send_email", sender)
    issuance = Mock(spec=AsyncSession)

    @asynccontextmanager
    async def open_issuance_session():
        with Session(engine, expire_on_commit=False) as db:
            _bind_session_mock(issuance, db)
            yield issuance

    monkeypatch.setitem(app.dependency_overrides, get_recovery_session_factory, lambda: open_issuance_session)
    return sender, issuance


async def test_google_only_cannot_sign_in_or_gain_a_password_via_recovery(http, provider, recovery_job):
    client, session = http
    sender, issuance = recovery_job
    sign, _ = provider
    body = assert_token(await google_login(client, sign), name="Cliente Simulado", email=GMAIL)
    user_id = body["usuario"]["id_usuario"]
    # Un token de recuperación preexistente no debe convertir la cuenta a contraseña local.
    recovery_value = "token-simulado-de-recuperacion"
    previous = TokenRecuperacion(
        id_usuario=user_id, token_hash=sha256(recovery_value.encode()).hexdigest(),
        fecha_expiracion=datetime.now(UTC) + timedelta(minutes=10),
    )
    session.add(previous)
    await session.commit()
    session.reset_mock()
    assert_response(await client.post("/api/usuarios/recuperar", json={"correo": GMAIL}), 202, ACCEPTED_RECOVERY)
    sender.assert_not_called()
    issuance.execute.assert_awaited_once()
    issuance.add.assert_not_called()
    issuance.flush.assert_not_awaited()
    issuance.commit.assert_not_awaited()
    session.execute.assert_not_awaited()
    session.add.assert_not_called()
    session.flush.assert_not_awaited()
    assert_response(await client.post("/api/usuarios/restablecer", json={"token": recovery_value, "password": "clave-simulada"}),
                    400, {"code": "error_dominio", "detail": "Token inválido o expirado."})
    assert not previous.usado
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()
    assert_response(await client.post("/api/usuarios/ingresar", json={"correo": GMAIL, "password": "clave-simulada"}),
                    401, {"code": "no_autenticado", "detail": "Credenciales inválidas."})


async def test_local_registration_password_and_recovery_still_work_without_email_verification(
    http, monkeypatch, recovery_job,
):
    client, session = http
    sender, issuance = recovery_job
    monkeypatch.setattr(settings, "environment", "test")
    email = "cliente-local@example.com"
    registered = await client.post("/api/usuarios/registro", json={"nombre": "Cuenta local", "correo": email, "password": "clave-simulada"})
    assert registered.status_code == 201
    user = registered.json()
    assert user == {"id_usuario": user["id_usuario"], "nombre": "Cuenta local", "correo": email,
                    "estado": "ACTIVO", "rol": "CLIENTE"}
    login = await client.post("/api/usuarios/ingresar", json={"correo": email, "password": "clave-simulada"})
    assert assert_token(login, name="Cuenta local", email=email)["usuario"] == user
    session.reset_mock()
    assert_response(await client.post("/api/usuarios/recuperar", json={"correo": email}), 202, ACCEPTED_RECOVERY)
    issuance.add.assert_called_once()
    issuance.commit.assert_awaited_once()
    session.execute.assert_not_awaited()
    session.add.assert_not_called()
    session.commit.assert_not_awaited()
    sender.assert_called_once()
    delivery = sender.call_args.kwargs
    assert delivery["to"] == email
    [url] = [line for line in delivery["text"].splitlines() if line.startswith("https://")]
    recovery_value = parse_qs(urlsplit(url).fragment)["token"][0]
    session.reset_mock()
    reset = await client.post("/api/usuarios/restablecer", json={"token": recovery_value, "password": "nueva-clave-simulada"})
    assert_response(reset, 200, {"detail": "Contraseña actualizada"})
    session.commit.assert_awaited_once()
    login = await client.post("/api/usuarios/ingresar", json={"correo": email, "password": "nueva-clave-simulada"})
    assert assert_token(login, name="Cuenta local", email=email)["usuario"] == user
