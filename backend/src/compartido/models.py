"""Punto de registro de todos los modelos para Alembic.

Importar este módulo garantiza que ``Base.metadata`` contenga las 17 tablas
del dominio. La aplicación no crea tablas con ``metadata.create_all``: el
esquema es responsabilidad exclusiva de Alembic.
"""

from compartido.base import Base
from compartido.enums import (
    EstadoBus,
    EstadoCancelacion,
    EstadoCompra,
    EstadoGeneral,
    EstadoPago,
    EstadoReserva,
    EstadoSilla,
    EstadoTiquete,
    EstadoTransaccion,
    EstadoViaje,
    MetodoPago,
    RolUsuario,
    TipoTransaccion,
)
from compartido.models_registry import *  # noqa: F401,F403,E402

__all__ = [
    "Base",
    "EstadoBus",
    "EstadoCancelacion",
    "EstadoCompra",
    "EstadoGeneral",
    "EstadoPago",
    "EstadoReserva",
    "EstadoSilla",
    "EstadoTiquete",
    "EstadoTransaccion",
    "EstadoViaje",
    "MetodoPago",
    "RolUsuario",
    "TipoTransaccion",
]
