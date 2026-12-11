"""Experimental resolver and a deterministic, non-production search fixture."""

from datetime import date, timedelta
import re
import unicodedata

from asistente.contrato_v2 import load_schema, validate_intent
from ai.datasets.generate import CITIES

INTENTS = tuple(load_schema()["properties"]["intencion"]["enum"])
FIELDS = tuple(load_schema()["required"])
TOPICS = ("reserva", "cancelacion", "disponibilidad")
WEEKDAYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
CLOCK = re.compile(r"\b(?:[01]\d|2[0-3]):[0-5]\d\b")
NUMBERS = dict(zip("un uno una dos tres cuatro cinco seis siete ocho nueve diez".split(), (1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)))
NUMBER = r"(?:\d+|" + "|".join(NUMBERS) + ")"


def folded(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


CITY_PATTERN = re.compile(r"\b(?:" + "|".join(re.escape(folded(c)) for c in CITIES) + r")\b")
CANONICAL = {folded(city): city for city in CITIES}


def city_mentions(text):
    return [CANONICAL[m.group()] for m in CITY_PATTERN.finditer(text)]


def _date(text, history, reference):
    for pattern, offset in ((r"\bpasado manana\b", 2), (r"\bmanana\b", 1), (r"\b(?:para )?hoy\b", 0)):
        if re.search(pattern, text) and (offset or not DATE.search(text)):
            return (reference + timedelta(days=offset)).isoformat()
    for index, weekday in enumerate(WEEKDAYS):
        if re.search(rf"\b{weekday}\b", text):
            return (reference + timedelta(days=(index - reference.weekday()) % 7 or 7)).isoformat()
    if dates := DATE.findall(text):
        return date.fromisoformat(dates[-1]).isoformat()
    if re.search(r"\b(misma|mismo|confirm[eoa]|mant[eé]n|ese|esa|trayecto)\b", text):
        for turn in reversed(history):
            if dates := [day for day in DATE.findall(turn) if day != reference.isoformat()]:
                return date.fromisoformat(dates[-1]).isoformat()
    return None


def _windows(text):
    result = {}
    for clause in re.split(r"[;.!?]", text):
        times = list(CLOCK.finditer(clause))
        if not times:
            continue
        prefix = clause[:times[0].start()]
        indicators = list(re.finditer(r"\b(lleg\w*|recib\w*|destino|sal\w*|part\w*|abord\w*)\b", prefix))
        arrival = bool(indicators and indicators[-1][0].startswith(("lleg", "recib", "destino")))
        lower, upper = ("llegada_desde", "llegada_hasta") if arrival else ("desde", "hasta")
        if len(times) == 2:
            result.update({lower: times[0][0], upper: times[1][0]})
        elif len(times) == 1:
            if re.search(r"\b(hasta|antes|maximo|mas tarde)\b", prefix):
                result[upper] = times[0][0]
            elif re.search(r"\b(desde|despues|minimo|a partir)\b", prefix):
                result[lower] = times[0][0]
    return result


def _number(value):
    return int(value) if value.isdecimal() else NUMBERS[value]


def _capacity(text):
    threshold = re.search(rf"\b(?:quedan|hay|tienen)\s+({NUMBER})\s+(?:cupos?|puestos?|puesticos?|sillas?)\b", text)
    group = re.search(rf"\b({NUMBER})\s+(?:pasajer\w*|personas?|menores?|estudiantes?|companeros?|sillas?|acompanantes?)\b", text)
    if threshold and group and threshold.span(1) == group.span(1):
        group = None
    size = _number(group[1]) if group else None
    if size is not None:
        if re.search(r"\b(?:mi \w+ y yo|mas otros dos)\b", text):
            size += 2
        elif second := re.search(rf"\b{NUMBER}\s+acompanantes\s+y\s+({NUMBER})\s+(?:estudiantes|pasajeros|personas)\b", text):
            size += _number(second[1])
    return {"group_size": size, "minimum_free_seats": _number(threshold[1]) if threshold else None}


def resolve(query, candidate):
    """The only inputs are user text, date reference and schema-checked proposals."""
    text = folded(query["consulta"])
    history = list(map(folded, query["historial"]))
    reference = date.fromisoformat(query["fecha_referencia"])
    intent = dict.fromkeys(FIELDS) | {"intencion": candidate["intencion"], "faltantes": []}
    proof = {}
    if intent["intencion"] == "fuera_de_dominio":
        return validate_intent(intent), proof
    if intent["intencion"] == "consultar_politicas":
        if candidate["politica"] not in TOPICS:
            intent.update(intencion="aclaracion", faltantes=["politica"])
        else:
            intent["politica"] = candidate["politica"]
        return validate_intent(intent), proof
    current = city_mentions(text)
    heard = set(current) | {city for turn in history for city in city_mentions(turn)}
    origin = candidate["origen"] if candidate["origen"] in heard else None
    destination = candidate["destino"] if candidate["destino"] in heard else None
    if not current and re.search(r"\b(ruta|trayecto|mismo|misma)\b", text):
        for turn in history:
            cities = city_mentions(turn)
            if len(cities) == 2 and origin is None:
                origin = cities[0]
            if cities and re.search(r"\b(corrij\w*|cambia\w*|reemplaz\w*|sustitu\w*)\b", turn):
                destination = cities[-1]
                proof["route_update"] = "last_explicit_history_correction"
    if origin and origin == destination:
        destination = None
    intent.update(origen=origin, destino=destination, fecha=_date(text, history, reference))
    intent.update(_windows(text))
    capacity = _capacity(text)
    proof["capacity"] = capacity
    criteria = list(filter(None, capacity.values()))
    intent["pasajeros"] = max(criteria) if criteria else None  # projection onto the unchanged v2 execution field
    if fare := re.search(r"\b(\d+)\s*(?:cop|pesos)\b", text):
        intent["tarifa_maxima_cop"] = int(fare[1])
    if not origin or not destination or intent["intencion"] == "aclaracion":
        missing = [field for field in ("origen", "destino") if intent[field] is None]
        if not missing:
            requested = (("fecha", r"\bno (?:tengo|se).{0,22}dia\b"), ("pasajeros", r"\bno se cuantos\b"),
                         ("tarifa_maxima_cop", r"\bno tengo (?:el )?tope\b"), ("llegada_hasta", r"\b(?:llegar antes|hora no me han confirmado)\b"),
                         ("desde", r"\bno se a que hora acaba\b"), ("politica", r"\bpolitica pero no se cual\b"))
            missing = [field for field, cue in requested if intent[field] is None and re.search(cue, text)]
        if missing:
            intent.update(intencion="aclaracion", faltantes=missing)
        else:
            intent["intencion"] = "buscar_viajes"
    return validate_intent(intent), proof


def functional_key(query, value):
    """Observable action and capped ordered IDs on one deterministic fixture rule."""
    try:
        obj = validate_intent(value)
    except ValueError:
        return None
    action = obj["intencion"]
    if action == "aclaracion":
        return action, tuple(sorted(obj["faltantes"]))
    if action == "fuera_de_dominio":
        return action,
    if action == "consultar_politicas":
        return action, obj["politica"]
    origin, destination = (CANONICAL.get(folded(obj[key])) for key in ("origen", "destino"))
    if not origin or not destination:
        return None
    route = tuple(CITIES).index(origin) * len(CITIES) + tuple(CITIES).index(destination)
    ref = date.fromisoformat(query["fecha_referencia"])
    days = [date.fromisoformat(obj["fecha"])] if obj["fecha"] else [ref + timedelta(days=i) for i in range(36)]
    selected = []
    for day in days:
        if not 0 <= (day - ref).days <= 35:
            continue
        for minute in range(5 * 60, 22 * 60, 15):
            depart = f"{minute // 60:02d}:{minute % 60:02d}"
            arrival_minute = (minute + 45 + 15 * (route % 9)) % 1440
            arrival = f"{arrival_minute // 60:02d}:{arrival_minute % 60:02d}"
            fare = 15000 + 1000 * ((route + minute // 15 + day.toordinal()) % 37)
            seats = (route + minute // 15 + day.toordinal()) % 41
            if (obj["desde"] and depart < obj["desde"] or obj["hasta"] and depart > obj["hasta"]
                or obj["llegada_desde"] and arrival < obj["llegada_desde"] or obj["llegada_hasta"] and arrival > obj["llegada_hasta"]
                or obj["tarifa_maxima_cop"] is not None and fare > obj["tarifa_maxima_cop"] or seats < (obj["pasajeros"] or 1)):
                continue
            selected.append((day.isoformat(), minute, route))
            if len(selected) == 8:
                break
        if len(selected) == 8:
            break
    return "buscar", origin, destination, obj["fecha"], tuple(selected)
