"""Esquemas Pydantic del subsistema de usuarios."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator

from compartido.enums import EstadoGeneral, RolUsuario


class UsuarioCreate(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    correo: EmailStr
    password: str = Field(min_length=8, max_length=72)
    telefono: str | None = Field(default=None, max_length=30)


class UsuarioLogin(BaseModel):
    # Se usa str para no romper cuentas de desarrollo antiguas con dominios
    # reservados (por ejemplo, .local); el registro nuevo sí exige EmailStr.
    correo: str = Field(min_length=3, max_length=180)
    password: str = Field(min_length=1, max_length=72)


class GoogleAuthRequest(BaseModel):
    id_token: SecretStr = Field(min_length=1, max_length=8192)

    @field_validator("id_token")
    @classmethod
    def validar_token(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("id_token inválido")
        return value


class SeguridadOut(BaseModel):
    algoritmo_cifrado: Literal["AES-256-GCM"] | None = Field(
        description="Cifrado en reposo realmente aplicado a la cuenta; nulo si no se ha aplicado.",
    )
    algoritmo_hash: Literal["argon2id", "bcrypt"] | None = Field(
        description="Esquema de la contraseña de la cuenta, o nulo si no tiene contraseña.",
    )
    algoritmo_firma_jwt: Literal[
        "HS256", "HS384", "HS512", "RS256", "RS384", "RS512",
        "PS256", "PS384", "PS512", "ES256", "ES256K", "ES384", "ES512", "EdDSA",
    ] = Field(description="Algoritmo de firma del JWT, no la firma.")
    huella_parcial: str | None = Field(
        pattern=r"^[0-9a-f]{12}$",
        description="Huella parcial de un identificador público de clave; nunca derivada de llaves secretas o tokens.",
    )


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_usuario: int
    nombre: str
    correo: str
    telefono: str | None
    rol: RolUsuario
    estado: EstadoGeneral
    creado_en: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


class RecuperarRequest(BaseModel):
    correo: str = Field(min_length=3, max_length=180)


class RestablecerRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=72)
