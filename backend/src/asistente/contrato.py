"""Contrato de intentos de sólo lectura; no despacha ninguna operación."""

import json
import re
from datetime import date
from pathlib import Path


def load_schema() -> dict:
    return json.loads(Path(__file__).with_name("intent.schema.json").read_text(encoding="utf-8"))


_SCHEMA = load_schema()
_TYPES = {"string": str, "integer": int, "null": type(None), "array": list}


def _check_field(value, rule: dict, name: str) -> None:
    kinds = rule["type"]
    if isinstance(kinds, str):
        kinds = [kinds]
    if type(value) not in tuple(_TYPES[kind] for kind in kinds):
        raise ValueError(f"Tipo inválido: {name}")
    if "enum" in rule and value not in rule["enum"]:
        raise ValueError(f"Valor inválido: {name}")
    if isinstance(value, str) and (
        not value.strip()
        or not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", len(value))
        or ("pattern" in rule and not re.fullmatch(rule["pattern"], value))
    ):
        raise ValueError(f"Texto inválido: {name}")
    if type(value) is int and value < rule["minimum"]:
        raise ValueError(f"Valor fuera de rango: {name}")
    if isinstance(value, list):
        for item in value:
            _check_field(item, rule["items"], name)
        if rule["uniqueItems"] and len(set(value)) != len(value):
            raise ValueError(f"Elemento repetido: {name}")


def validate_intent(value) -> dict:
    """Valida el esquema y las invariantes cruzadas, sin inferir valores ausentes."""
    if type(value) is not dict or value.keys() != _SCHEMA["properties"].keys():
        raise ValueError("Campos inválidos en la intención")
    for name, rule in _SCHEMA["properties"].items():
        _check_field(value[name], rule, name)

    if value["fecha"] is not None:
        date.fromisoformat(value["fecha"])
    if value["desde"] and value["hasta"] and value["desde"] > value["hasta"]:
        raise ValueError("Intervalo horario inválido")
    if value["origen"] and value["destino"] and (
        value["origen"].strip().casefold() == value["destino"].strip().casefold()
    ):
        raise ValueError("Origen y destino deben ser distintos")

    intent, missing = value["intencion"], value["faltantes"]
    populated = {name for name in _SCHEMA["properties"] if name not in {"intencion", "faltantes"} and value[name] is not None}
    if intent == "aclaracion":
        valid = bool(missing) and not populated.intersection(missing)
    elif intent == "fuera_de_dominio":
        valid = not populated and not missing
    elif intent == "consultar_politicas":
        valid = populated == {"politica"} and not missing
    else:
        valid = {"origen", "destino"} <= populated and "politica" not in populated and not missing
    if not valid:
        raise ValueError("Campos incompatibles con la intención")
    return value
