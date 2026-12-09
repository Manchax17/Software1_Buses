"""Esquemas Pydantic del subsistema de usuarios."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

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


class UsuarioUpdate(BaseModel):
    """Campos editables del propio perfil.

    ``extra="forbid"`` impide la asignación masiva: enviar ``correo``, ``rol`` o
    ``estado`` se rechaza con 422 en lugar de ignorarse en silencio.
    """

    model_config = ConfigDict(extra="forbid")

    nombre: str = Field(min_length=2, max_length=120)

    @field_validator("nombre")
    @classmethod
    def _sin_espacios_sobrantes(cls, value: str) -> str:
        limpio = value.strip()
        if len(limpio) < 2:
            raise ValueError("El nombre debe tener entre 2 y 120 caracteres.")
        return limpio


class CambiarContrasenaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password_actual: str = Field(min_length=1, max_length=72)
    password_nueva: str = Field(min_length=8, max_length=72)


class SesionOut(BaseModel):
    """Sesión activa del propio usuario, sin exponer el identificador que viaja en el JWT."""

    creada_en: datetime
    fecha_expiracion: datetime
    actual: bool


class SesionesCerradasOut(BaseModel):
    cerradas: int


class RestablecerRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=72)
