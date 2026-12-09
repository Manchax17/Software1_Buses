"""Esquemas Pydantic del subsistema de usuarios."""

from datetime import datetime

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


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_usuario: int
    nombre: str
    correo: str
    rol: RolUsuario
    estado: EstadoGeneral


class UsuarioUpdate(BaseModel):
    """Campos editables del perfil (PATCH: todos opcionales)."""

    nombre: str | None = Field(default=None, min_length=2, max_length=120)


class CambiarPasswordRequest(BaseModel):
    password_actual: str = Field(min_length=1, max_length=72)
    password_nueva: str = Field(min_length=8, max_length=72)


class SesionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_sesion: str
    creada_en: datetime
    fecha_expiracion: datetime
    actual: bool = False


class GoogleLoginRequest(BaseModel):
    id_token: str = Field(min_length=20, max_length=4096)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


class RecuperarRequest(BaseModel):
    correo: str = Field(min_length=3, max_length=180)


class RestablecerRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=72)