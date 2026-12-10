"""Contrato experimental v2; las dos ventanas se interpretan en America/Bogota."""

from datetime import date

from asistente.contrato import _check_field, load_schema as load_schema_v1


class RepresentationError(ValueError):
    """La forma o representación de algún campo no coincide con el esquema."""


class SemanticError(ValueError):
    """Los valores están bien representados, pero son incompatibles entre sí."""


def load_schema() -> dict:
    schema = load_schema_v1()
    props = schema["properties"]
    for name, bound in (("llegada_desde", "desde"), ("llegada_hasta", "hasta")):
        props[name] = dict(props[bound], description="Hora local de llegada (Bogotá).")
        schema["required"].append(name)
        props["faltantes"]["items"]["enum"].append(name)
    props["desde"]["description"] = "Hora local mínima de salida (Bogotá)."
    props["hasta"]["description"] = "Hora local máxima de salida (Bogotá)."
    props["fecha"]["description"] = "Fecha local de salida, no de llegada."
    return schema


_SCHEMA = load_schema()


def validate_intent(value) -> dict:
    props = _SCHEMA["properties"]
    if type(value) is not dict or value.keys() != props.keys():
        raise RepresentationError("Campos inválidos en la intención v2")
    for name, rule in props.items():
        try:
            _check_field(value[name], rule, name)
        except ValueError as error:
            raise RepresentationError(str(error)) from error

    if value["fecha"] is not None:
        try:
            date.fromisoformat(value["fecha"])
        except ValueError as error:
            raise SemanticError("Fecha de salida inexistente") from error
    for first, last in (("desde", "hasta"), ("llegada_desde", "llegada_hasta")):
        if value[first] and value[last] and value[first] > value[last]:
            raise SemanticError(f"Ventana invertida: {first}/{last}")
    origin, destination = value["origen"], value["destino"]
    if origin and destination and origin.strip().casefold() == destination.strip().casefold():
        raise SemanticError("Origen y destino deben ser distintos")
    intent, missing = value["intencion"], value["faltantes"]
    present = {name for name in props if name not in {"intencion", "faltantes"} and value[name] is not None}
    if intent == "aclaracion":
        valid = bool(missing) and not present.intersection(missing)
    elif intent == "fuera_de_dominio":
        valid = not present and not missing
    elif intent == "consultar_politicas":
        valid = present == {"politica"} and not missing
    else:
        valid = {"origen", "destino"} <= present and "politica" not in present and not missing
    if not valid:
        raise SemanticError("Campos incompatibles con la intención")
    return value
