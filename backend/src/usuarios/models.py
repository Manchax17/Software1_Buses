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
    LargeBinary,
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
        UniqueConstraint("documento_hash", name="uq_usuario_documento_hash"),
        CheckConstraint(
            "(proveedor_auth = 'local' AND google_sub IS NULL AND password_hash IS NOT NULL) OR "
            "(proveedor_auth = 'google' AND google_sub IS NOT NULL AND "
            r"google_sub ~ U&'[^[:space:]\0085\00A0\1680\2000-\200A\2028\2029\202F\205F\3000]')",
            name="proveedor_auth",
        ),
        CheckConstraint(
            "(documento_cifrado IS NULL AND documento_hash IS NULL) OR "
            "(documento_cifrado IS NOT NULL AND octet_length(documento_cifrado) > 0 "
            "AND documento_hash IS NOT NULL AND octet_length(documento_hash) = 32)",
            name="documento_cifrado",
        ),
        CheckConstraint("telefono IS NULL OR telefono_cifrado IS NULL", name="telefono_no_duplicado"),
        CheckConstraint(
            "telefono_cifrado IS NULL OR octet_length(telefono_cifrado) > 0",
            name="telefono_cifrado",
        ),
    )

    id_usuario: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    correo: Mapped[str] = mapped_column(String(180), nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    proveedor_auth: Mapped[str] = mapped_column(String(10), server_default="local")
    google_sub: Mapped[str | None] = mapped_column(String(255))
    telefono: Mapped[str | None] = mapped_column(String(30))
    documento_cifrado: Mapped[bytes | None] = mapped_column(LargeBinary)
    telefono_cifrado: Mapped[bytes | None] = mapped_column(LargeBinary)
    documento_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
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
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    tokens_recuperacion: Mapped[list["TokenRecuperacion"]] = relationship(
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
