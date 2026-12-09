"""Modelos del subsistema de usuarios y seguridad."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from compartido.base import Base
from compartido.enums import EstadoGeneral, RolUsuario, enum_values


class Usuario(Base):
    __tablename__ = "usuario"
    __table_args__ = (
        UniqueConstraint("google_sub", name="uq_usuario_google_sub"),
        CheckConstraint(
            "(google_sub IS NULL AND password_hash IS NOT NULL) OR "
            "(google_sub IS NOT NULL AND google_sub <> '' AND password_hash IS NULL)",
            name="ck_usuario_metodo_autenticacion",
        ),
    )

    id_usuario: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    correo: Mapped[str] = mapped_column(String(180), nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    google_sub: Mapped[str | None] = mapped_column(String(255))
    rol: Mapped[RolUsuario] = mapped_column(
        Enum(RolUsuario, name="rol_usuario", values_callable=enum_values),
        nullable=False,
        server_default=text("'CLIENTE'"),
    )
    estado: Mapped[EstadoGeneral] = mapped_column(
        Enum(EstadoGeneral, name="estado_general", values_callable=enum_values),
        nullable=False,
        server_default=text("'ACTIVO'"),
    )

    # Bloqueo persistente: sobrevive a reinicios del backend (antes era memoria).
    intentos_fallidos: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    bloqueado_hasta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Contador propio de la verificación de la contraseña actual en el perfil. No se
    # comparte con el del ingreso: un error de tipeo al cambiarla no debe bloquear la
    # entrada, ni un intento fallido de entrada debe consumir intentos del perfil.
    intentos_contrasena_fallidos: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    bloqueado_contrasena_hasta: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    tokens_recuperacion: Mapped[list["TokenRecuperacion"]] = relationship(
        back_populates="usuario", cascade="all, delete-orphan"
    )
    sesiones: Mapped[list["Sesion"]] = relationship(
        back_populates="usuario", cascade="all, delete-orphan"
    )


class TokenRecuperacion(Base):
    __tablename__ = "token_recuperacion"
    __table_args__ = (Index("idx_token_recuperacion_usuario", "id_usuario"),)

    id_token: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    id_usuario: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("usuario.id_usuario", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    fecha_expiracion: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    usado: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("FALSE")
    )
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    usuario: Mapped[Usuario] = relationship(back_populates="tokens_recuperacion")


class Sesion(Base):
    """Sesión emitida al iniciar sesión; su id viaja en el claim ``sid`` del JWT."""

    __tablename__ = "sesion"
    __table_args__ = (
        Index("idx_sesion_usuario", "id_usuario"),
        Index("idx_sesion_expiracion", "fecha_expiracion"),
    )

    id_sesion: Mapped[str] = mapped_column(String(36), primary_key=True)
    id_usuario: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("usuario.id_usuario", ondelete="CASCADE"),
        nullable=False,
    )
    fecha_expiracion: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    activa: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("TRUE")
    )
    creada_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    usuario: Mapped[Usuario] = relationship(back_populates="sesiones")
