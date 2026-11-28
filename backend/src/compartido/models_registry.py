"""Importa explícitamente cada módulo de modelos para registrar su metadata."""

from cancelaciones import models as cancelaciones_models  # noqa: F401
from despacho import models as despacho_models  # noqa: F401
from pagos import models as pagos_models  # noqa: F401
from usuarios import models as usuarios_models  # noqa: F401
from ventas import models as ventas_models  # noqa: F401

__all__ = [
    "cancelaciones_models",
    "despacho_models",
    "pagos_models",
    "usuarios_models",
    "ventas_models",
]
