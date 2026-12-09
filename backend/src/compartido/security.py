"""Utilidades de bcrypt y JWT firmado (HS256 por defecto)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

from compartido.config import settings
from compartido.exceptions import AuthenticationError

# Se usa bcrypt explícitamente: pwdlib.recommended() intenta Argon2 y este
# proyecto declara únicamente pwdlib[bcrypt].
password_hash = PasswordHash((BcryptHasher(),))


def hash_password(plain_password: str) -> str:
    return password_hash.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hash.verify(plain_password, hashed_password)


def create_access_token(
    subject: str, *, session_id: str, expires_minutes: int | None = None
) -> str:
    """Firma un JWT que identifica al usuario (``sub``) y su sesión persistente (``sid``).

    ``sid`` es obligatorio: la vigencia de la firma ya no basta para autenticar, y un
    token sin sesión asociada se rechaza (ver ``compartido.auth``).
    """
    now = datetime.now(UTC)
    expire = now + timedelta(
        minutes=expires_minutes if expires_minutes is not None else settings.jwt_expiration_minutes
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "sid": session_id,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Token inválido o vencido") from exc
