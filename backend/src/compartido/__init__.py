"""Componentes transversales: configuración, base de datos y utilidades."""

from compartido.base import Base
from compartido.config import settings

__all__ = ["Base", "settings"]
