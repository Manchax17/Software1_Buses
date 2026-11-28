"""Utilidades vigentes de bcrypt y JWT firmado (HS256 por defecto).

Contrato pendiente: google-auth valida el id_token para la audiencia esperada
antes de crear o vincular una cuenta. Usar Argon2id para contraseñas nuevas y
mantener verificación bcrypt hasta rehashear con la contraseña en un login válido;
0002 no puede convertir hashes ni cifra teléfonos legados.

Usar AES-256-GCM (cryptography) con nonce único por clave, y HMAC-SHA256 para
el índice ciego del documento normalizado. Las claves de cifrado, del índice
y del JWT deben ser independientes; nunca publicar huellas de claves secretas.
Al cifrar el teléfono, escribir el cifrado y borrar el valor legado en la
misma transacción. Estos flujos no están implementados por 0002.
"""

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


def create_access_token(subject: str, expires_minutes: int | None = None) -> str:
    now = datetime.now(UTC)
    expire = now + timedelta(
        minutes=expires_minutes if expires_minutes is not None else settings.jwt_expiration_minutes
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Token inválido o vencido") from exc
