"""Enumeraciones del dominio, alineadas con los tipos ENUM de PostgreSQL.

Los nombres de los tipos y sus valores coinciden exactamente con la migración
``0001_esquema_inicial`` para que SQLAlchemy y la base de datos hablen el mismo
lenguaje.
"""

from enum import Enum


class RolUsuario(str, Enum):
    CLIENTE = "CLIENTE"
    ADMINISTRADOR = "ADMINISTRADOR"


class EstadoGeneral(str, Enum):
    ACTIVO = "ACTIVO"
    INACTIVO = "INACTIVO"


class EstadoBus(str, Enum):
    ACTIVO = "ACTIVO"
    EN_MANTENIMIENTO = "EN_MANTENIMIENTO"
    INACTIVO = "INACTIVO"


class EstadoSilla(str, Enum):
    HABILITADA = "HABILITADA"
    INHABILITADA = "INHABILITADA"


class EstadoViaje(str, Enum):
    PROGRAMADO = "PROGRAMADO"
    EN_CURSO = "EN_CURSO"
    FINALIZADO = "FINALIZADO"
    CANCELADO = "CANCELADO"


class EstadoCompra(str, Enum):
    PENDIENTE_PAGO = "PENDIENTE_PAGO"
    PAGADA = "PAGADA"
    RECHAZADA = "RECHAZADA"
    EXPIRADA = "EXPIRADA"
    # Abandono del comprador sin pago: distinto de la cancelación de un tiquete.
    ABANDONADA = "ABANDONADA"


class EstadoReserva(str, Enum):
    ACTIVA = "ACTIVA"
    CONFIRMADA = "CONFIRMADA"
    LIBERADA = "LIBERADA"
    EXPIRADA = "EXPIRADA"


class EstadoTiquete(str, Enum):
    VENDIDO = "VENDIDO"
    CANCELADO = "CANCELADO"


class MetodoPago(str, Enum):
    TARJETA = "TARJETA"
    PSE = "PSE"


class EstadoPago(str, Enum):
    PENDIENTE = "PENDIENTE"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"


class TipoTransaccion(str, Enum):
    PAGO = "PAGO"
    REEMBOLSO = "REEMBOLSO"


class EstadoTransaccion(str, Enum):
    APROBADA = "APROBADA"
    RECHAZADA = "RECHAZADA"
    ERROR = "ERROR"


class EstadoCancelacion(str, Enum):
    PROCESADA = "PROCESADA"
    RECHAZADA = "RECHAZADA"


def enum_values(enum_class: type[Enum]) -> list[str]:
    """Devuelve los valores (no los nombres) de una enumeración."""

    return [str(member.value) for member in enum_class]
