"""Esquemas Pydantic del subsistema de usuarios."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from compartido.enums import EstadoGeneral, RolUsuario


class UsuarioCreate(BaseModel):
    nombre: str = Field(min_length=2, max_length=120)
    correo: EmailStr
    password: str = Field(min_length=8, max_length=72)


class UsuarioLogin(BaseModel):
    # Se usa str para no romper cuentas de desarrollo antiguas con dominios
    # reservados (por ejemplo, .local); el registro nuevo sí exige EmailStr.
    correo: str = Field(min_length=3, max_length=180)
    password: str = Field(min_length=1, max_length=72)


class GoogleChallengeResponse(BaseModel):
    client_id: str
    nonce: str


class GoogleLoginRequest(BaseModel):
    credential: str = Field(min_length=1, max_length=8192)


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_usuario: int
    nombre: str
    correo: str
    rol: RolUsuario
    estado: EstadoGeneral


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


class RecuperarRequest(BaseModel):
    correo: str = Field(min_length=3, max_length=180)


class RestablecerRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=72)
