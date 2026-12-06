"""Verificación de identidad y desafío de navegador para Google Sign-In."""

import hmac
import secrets
import time
from http.client import HTTPException
from typing import Any

import jwt
from email_validator import EmailNotValidError, validate_email
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError

from compartido.config import settings
from compartido.exceptions import AuthenticationError, DomainError

CHALLENGE_TTL = 300
_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
_jwks = jwt.PyJWKClient(
    "https://www.googleapis.com/oauth2/v3/certs",
    cache_jwk_set=True,
    lifespan=300,
    timeout=3,
)


class GoogleNotConfiguredError(DomainError):
    status_code = 503
    code = "google_no_configurado"


class GoogleUnavailableError(DomainError):
    status_code = 502
    code = "google_no_disponible"


def client_id() -> str:
    value = settings.google_client_id.strip()
    if not value:
        raise GoogleNotConfiguredError("Google no está configurado.")
    return value


def _sign_challenge(payload: str, audience: str) -> str:
    message = f"google-desafio-v1\0{audience}\0{payload}".encode()
    return hmac.digest(settings.jwt_secret.encode(), message, "sha256").hex()


def issue_challenge(audience: str) -> tuple[str, str]:
    nonce = secrets.token_urlsafe(32)
    payload = f"{nonce}.{int(time.time()) + CHALLENGE_TTL}"
    return nonce, f"{payload}.{_sign_challenge(payload, audience)}"


def verify_challenge(cookie: str | None, audience: str) -> str:
    if cookie and len(cookie) <= 128 and cookie.isascii():
        nonce, _, remainder = cookie.partition(".")
        expiry, _, signature = remainder.partition(".")
        if (
            len(nonce) == 43 and expiry.isdecimal()
            and hmac.compare_digest(signature, _sign_challenge(f"{nonce}.{expiry}", audience))
            and int(expiry) > time.time()
        ):
            return nonce
    raise AuthenticationError("Desafío de Google inválido o vencido.")


def verify_credential(credential: str, audience: str, nonce: str) -> dict[str, Any]:
    # Se permite RS256 explícitamente. El JWT solo aporta el ID de clave, no su origen.
    invalid = "Credencial de Google inválida."
    try:
        header = jwt.get_unverified_header(credential)
    except (jwt.InvalidTokenError, UnicodeError, RecursionError):
        raise AuthenticationError(invalid) from None
    kid = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
        raise AuthenticationError(invalid)

    try:
        key = _jwks.get_signing_key(kid)
    except PyJWKClientConnectionError:
        raise GoogleUnavailableError("No se pudieron verificar las claves de Google.") from None
    except PyJWKClientError:  # Incluye un kid desconocido, incluso después de refrescar.
        raise AuthenticationError(invalid) from None
    except (jwt.PyJWTError, HTTPException, OSError, ValueError, TypeError, KeyError, RecursionError):
        raise GoogleUnavailableError("No se pudieron verificar las claves de Google.") from None

    try:
        claims = jwt.decode(
            credential, key, algorithms=["RS256"], audience=audience, issuer=_ISSUERS,
            options={"require": ["iss", "aud", "sub", "exp", "nonce"], "strict_aud": True},
        )
    except (jwt.PyJWTError, ValueError, TypeError, OverflowError, RecursionError):
        raise AuthenticationError(invalid) from None

    sub = claims["sub"]
    token_nonce = claims["nonce"]
    if (
        not isinstance(sub, str) or not 0 < len(sub) <= 255
        or not sub.isascii() or not sub.isprintable() or sub.isspace()
        or not isinstance(token_nonce, str) or not token_nonce.isascii()
        or not hmac.compare_digest(token_nonce, nonce)
    ):
        raise AuthenticationError(invalid)
    return claims


def authoritative_email(claims: dict[str, Any]) -> str:
    error = "Google no verifica la autoridad del correo."
    raw_email = claims.get("email")
    if claims.get("email_verified") is not True or not isinstance(raw_email, str):
        raise AuthenticationError(error)
    try:
        address = validate_email(raw_email, check_deliverability=False)
    except EmailNotValidError:
        raise AuthenticationError(error) from None
    hosted_domain = claims.get("hd")
    # email_verified solo no basta para correos de terceros en una cuenta de Google.
    if address.ascii_domain != "gmail.com" and not (
        isinstance(hosted_domain, str) and hosted_domain.strip()
    ):
        raise AuthenticationError(error)
    email = address.normalized.lower()
    if len(email) > 180:
        raise AuthenticationError(error)
    return address.normalized
