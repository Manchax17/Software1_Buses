"""TransPamplona: contrato del asistente de transporte."""

import os


def local_enabled(environment: str) -> bool:
    return os.getenv("ASISTENTE_IA_LOCAL") == "1" and environment.strip().lower() in {"local", "test"}
