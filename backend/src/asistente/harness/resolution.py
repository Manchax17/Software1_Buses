"""Ground explicit values against the current turn, independently of proposal nulls."""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
import re
import unicodedata

from .contracts import Issue, Plan, Proposal, Restriction, State, Transition

MONTHS = dict(zip("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), range(1, 13)))
NUMBERS = dict(zip("un uno una dos tres cuatro cinco seis siete ocho nueve diez".split(), (1, 1, 1, *range(2, 11))))
COUNT = r"(?:\d{1,3}|" + "|".join(NUMBERS) + r")"
CLOCK = r"(?:\d{1,2}:\d{2}(?:\s*(?:am|pm))?|\d{1,2}\s*(?:am|pm))"
MONEY = r"(?:\d{1,3}(?:\.\d{3})+|\d{1,3}\s+mil|\d{1,7})(?![\d.,])"
DATE_WORDS = r"lunes|martes|miercoles|jueves|viernes|sabado|domingo|fin de semana"

FIELDS: dict[Restriction, tuple[str, ...]] = {
    "origen": ("origen",), "destino": ("destino",), "fecha": ("fecha",), "horario": ("desde", "hasta"),
    "grupo": ("grupo",), "cupo": ("cupo",), "presupuesto": ("presupuesto",), "llegada": (), "otra": (),
}
REMOVAL = {
    "fecha": r"(?:quita|elimina|borra) (?:la )?fecha|sin (?:limite de )?fecha|cualquier (?:dia|fecha)",
    "horario": r"(?:quita|elimina|borra) (?:el )?horario|sin (?:limite de )?horario|cualquier hora",
    "presupuesto": r"(?:quita|elimina|borra) (?:el )?(?:precio|presupuesto)|sin (?:limite de )?(?:precio|presupuesto)|cualquier precio",
    "grupo": r"(?:quita|elimina|borra) (?:el )?(?:grupo|numero de pasajeros)",
    "cupo": r"(?:quita|elimina|borra) (?:el )?(?:cupo minimo|minimo de sillas)|sin cupo minimo",
    "llegada": r"(?:quita|elimina|borra) (?:la )?hora de llegada|sin limite de llegada",
}


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold().replace("’", "'"))
                   if unicodedata.category(c) != "Mn")


@dataclass
class Evidence:
    values: dict = field(default_factory=dict)
    issues: dict[Restriction, Issue] = field(default_factory=dict)
    removed: set[Restriction] = field(default_factory=set)
    spans: list[tuple[int, int]] = field(default_factory=list)

    def matched(self, match: re.Match) -> None:
        self.spans.append(match.span())

    def covered(self, start: int, end: int) -> bool:
        return any(start < last and end > first for first, last in self.spans)

    def has(self, restriction: Restriction) -> bool:
        return any(key in self.values for key in FIELDS[restriction])


def _clock(value: str) -> time:
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", value)
    assert match is not None
    hour, minute, suffix = int(match[1]), int(match[2] or 0), match[3]
    if suffix:
        if not 1 <= hour <= 12:
            raise ValueError()
        hour = hour % 12 + (12 if suffix == "pm" else 0)
    return time(hour, minute)


def _number(value: str) -> int:
    if value.isdigit():
        return int(value)
    return NUMBERS[value]


def _put(evidence: Evidence, restriction: Restriction, field_name: str, value) -> None:
    if evidence.values.get(field_name, value) != value:
        evidence.issues[restriction] = "sin_resolver"
    evidence.values[field_name] = value


def collect(query: str, reference: date) -> Evidence:
    text = fold(query)
    evidence = Evidence()
    for name, pattern in REMOVAL.items():
        if match := re.search(r"\b(?:" + pattern + r")\b", text):
            evidence.removed.add(name)
            evidence.matched(match)

    date_pattern = (r"\b(?P<relative>pasado manana|hoy|manana)\b|\b(?P<iso>\d{4}-\d{2}-\d{2})\b|"
                    r"\b(?P<day>\d{1,2})\s+(?:de\s+)?(?P<month>" + "|".join(MONTHS) +
                    r")\b(?:\s+(?:de(?:l)?\s+)?(?P<year>\d{4}))?|\b(?P<slash>\d{1,2}/\d{1,2}(?:/\d{4})?)\b")
    for match in re.finditer(date_pattern, text):
        if match["relative"] == "manana" and re.search(r"\bla\s+$", text[:match.start()]):
            continue
        evidence.matched(match)
        try:
            if match["relative"]:
                value = reference + timedelta(days={"hoy": 0, "manana": 1, "pasado manana": 2}[match["relative"]])
            elif match["iso"]:
                value = date.fromisoformat(match["iso"])
            elif match["slash"]:
                day, month, *year = map(int, match["slash"].split("/"))
                value = date(year[0] if year else reference.year, month, day)
            else:
                value = date(int(match["year"] or reference.year), MONTHS[match["month"]], int(match["day"]))
            _put(evidence, "fecha", "fecha", value)
        except (ValueError, OverflowError):
            evidence.issues["fecha"] = "sin_resolver"
    if re.search(r"\b(?:" + DATE_WORDS + r"|este mes|proxima semana|este puente)\b", text):
        evidence.issues["fecha"] = "sin_resolver"

    time_patterns = (
        (r"\b(?:entre|desde|de)\s+(?:las?\s+)?(" + CLOCK + r")\s*(?:y|a|hasta|-)\s*(?:las?\s+)?(" + CLOCK + r")\b", ("desde", "hasta")),
        (r"\b(?:despues de|desde|a partir de)\s+(?:las?\s+)?(" + CLOCK + r")\b", ("desde",)),
        (r"\b(?:hasta|antes de)\s+(?:las?\s+)?(" + CLOCK + r")\b", ("hasta",)),
        (r"\b(?:a las|sale a las)\s+(" + CLOCK + r")\b", ("desde", "hasta")),
    )
    for pattern, keys in time_patterns:
        for match in re.finditer(pattern, text):
            if evidence.covered(*match.span()):
                continue
            evidence.matched(match)
            try:
                for field_name, value in zip(keys, match.groups() if len(match.groups()) > 1 else match.groups() * len(keys)):
                    clock = _clock(value)
                    if match[0].startswith(("antes de", "despues de")):
                        step = -1 if match[0].startswith("antes de") else 1
                        exclusive = datetime.combine(reference, clock) + timedelta(microseconds=step)
                        if exclusive.date() != reference:
                            raise ValueError()
                        clock = exclusive.time()
                    _put(evidence, "horario", field_name, clock)
            except ValueError:
                evidence.issues["horario"] = "sin_resolver"
    if re.search(r"\b(?:llegada|llegar|llegue|lleguen|llegamos)\b", text):
        evidence.issues["llegada"] = "no_aplicable"
    if re.search(r"\b(?:temprano|tarde|de noche|la manana|mediodia)\b", text):
        evidence.issues["horario"] = "sin_resolver"

    for match in re.finditer(r"\b(?:al menos|minimo(?: de)?|por lo menos)\s+(" + COUNT + r")\s+(?:sillas?|asientos?|cupos?|puestos?)\b", text):
        evidence.matched(match)
        _put(evidence, "cupo", "cupo", _number(match[1]))
    family = re.search(r"\bmi (?:esposa|esposo|pareja),?\s+(?:y\s+)?mis (" + COUNT + r") hijos\s+y\s+yo\b", text)
    if family:
        evidence.matched(family)
        _put(evidence, "grupo", "grupo", 2 + _number(family[1]))
    composition = re.search(r"\b(" + COUNT + r")\s+adultos?\s+y\s+(" + COUNT + r")\s+(?:ninos?|hijos?)\b", text)
    if composition:
        evidence.matched(composition)
        _put(evidence, "grupo", "grupo", _number(composition[1]) + _number(composition[2]))
    for pattern in (r"\b(" + COUNT + r")\s+(?:pasajeros?|personas?|pasajes?|tiquetes?)\b",
                    r"\b(?:somos|viajamos|viajan|para)\s+(" + COUNT + r")(?![\w:./]|\s+(?:mil|sillas?|asientos?|cupos?|puestos?)\b)"):
        for match in re.finditer(pattern, text):
            if not evidence.covered(*match.span()):
                evidence.matched(match)
                _put(evidence, "grupo", "grupo", _number(match[1]))
    if re.search(r"\b(?:al menos|minimo)\b.*\b(?:sillas?|cupos?|asientos?|puestos?)\b", text) and not evidence.has("cupo"):
        evidence.issues["cupo"] = "sin_resolver"
    if re.search(r"\b(?:somos|mis hijos|mis \w+ hijos|adultos y)\b", text) and not evidence.has("grupo"):
        evidence.issues["grupo"] = "sin_resolver"
    if any(not 1 <= evidence.values.get(field_name, 1) <= 100 for field_name in ("grupo", "cupo")):
        for name in ("grupo", "cupo"):
            if not 1 <= evidence.values.get(name, 1) <= 100:
                evidence.issues[name] = "sin_resolver"
                evidence.values.pop(name)

    for match in re.finditer(r"(?:\$\s*|\bmaximo\s+|\bpresupuesto(?: de)?\s+|\bhasta\s+|\btope(?: de)?\s+)(" + MONEY + r")(?:\s*(?:cop|pesos))?(?![\d:.,])", text):
        if evidence.covered(*match.span()):
            continue
        evidence.matched(match)
        amount = int(match[1].replace(".", "").replace(" mil", "000"))
        if not 1 <= amount <= 10000000:
            evidence.issues["presupuesto"] = "sin_resolver"
        else:
            _put(evidence, "presupuesto", "presupuesto", amount)
    if re.search(r"\b(?:en total|entre todos|para todo el grupo)\b", text) and (evidence.has("presupuesto") or "$" in text or "presupuesto" in text):
        evidence.issues["presupuesto"] = "no_aplicable"
    if re.search(r"\b(?:menos de|mas de|exactamente|alrededor de|aproximadamente)\s+\$?\d", text):
        evidence.issues["otra"] = "sin_resolver"
    if re.search(r"\b(?:direct[oa]s?|sin escalas|sin transbordos|con equipaje|mascotas?|aire acondicionado|descuentos?|accesible|silla de ruedas)\b", text):
        evidence.issues["otra"] = "no_aplicable"
    if re.search(r"\b(?:no|excepto|salvo)\s+(?:para\s+)?(?:hoy|manana|pasado manana|antes|despues|a las|el\s+\d)\b", text):
        evidence.issues["otra"] = "sin_resolver"
    for match in re.finditer(r"\d+(?:[:.,/]\d+)*", text):
        if not evidence.covered(*match.span()):
            evidence.issues["otra"] = "sin_resolver"
    return evidence


def _roles(text: str, proposal: Proposal, cities: list[str], state: State | None, evidence: Evidence) -> None:
    known = {fold(city): city for city in cities if city}
    # Match longest names first (e.g. Villa del Rosario before a shorter alias).
    spans: list[tuple[int, int, str]] = []
    for key in sorted(known, key=len, reverse=True):
        for match in re.finditer(r"(?<!\w)" + re.escape(key) + r"(?!\w)", text):
            if not any(match.start() < stop and match.end() > start for start, stop, _ in spans):
                spans.append((*match.span(), key))
    spans.sort()
    for i, (start, end, key) in enumerate(spans):
        evidence.spans.append((start, end))
        prefix = text[:start]
        role: Restriction | None = None
        if re.search(r"\b(?:desde|desde la ciudad de|de)\s+$", prefix):
            role = "origen"
        elif re.search(r"\b(?:a|hacia|para|pa'?|hasta)\s+$", prefix):
            # A bare first city followed by a destination connector is an explicit source.
            role = "destino"
        elif i == 0 and len(spans) == 2 and re.fullmatch(r"\s+(?:a|hacia|para|pa'?)\s+", text[end:spans[1][0]]):
            role = "origen"
        elif state and len(spans) == 1 and text.strip(" ,.!?") == key:
            missing = set(state.pendientes) & {"origen", "destino"}
            if len(missing) == 1:
                role = missing.pop()
        if role:
            _put(evidence, role, role, known[key])
        else:
            evidence.issues["otra"] = "sin_resolver"
    # Detect explicit route updates even when the model omitted an unknown city.
    # A model calling a date or a discourse marker a city cannot erase the prior route.
    for match in re.finditer(r"\b(?:(?P<origin>desde|(?:viajes?|salidas?|salir|mejor)\s+de)|"
                             r"(?P<destination>(?:mejor|ahora|cambia)\s+(?:a|hacia|para)))\s+"
                             r"(?:(?:la|el|las|los)\s+)?(?P<place>[a-z]+)\b", text):
        start, end = match.span("place")
        if not evidence.covered(start, end):
            evidence.issues["origen" if match["origin"] else "destino"] = "sin_resolver"
    for role, value in (("origen", proposal.origen), ("destino", proposal.destino)):
        if value and role in evidence.values and fold(value) in known and fold(value) != fold(evidence.values[role]):
            evidence.issues[role] = "sin_resolver"
    if re.search(r"\b(?:no|excepto|salvo)\s+(?:desde|de|a|para|hacia)\b", text):
        evidence.issues["otra"] = "sin_resolver"


def resolve(query: str, reference: date, proposal: Proposal, cities: list[str], state: State | None):
    text = fold(query)
    evidence = collect(query, reference)
    _roles(text, proposal, cities, state, evidence)
    for quote in proposal.restricciones:
        part = fold(quote).strip()
        matches = list(re.finditer(re.escape(part), text)) if part else []
        # A fabricated quote has no evidentiary value. Only an actual user span can be pending.
        if matches and not any(evidence.covered(*match.span()) for match in matches):
            evidence.issues.setdefault("otra", "sin_resolver")
    text = text.strip("¿?¡! ")
    # A repeated full route starts an independent search unless a correction is explicit.
    transition: Transition = "nueva"
    correction = bool(re.match(r"(?:perdon|corrige|correccion|no,|quise decir|me equivoque)\b|no,", text))
    edit = bool(re.match(r"(?:mejor|cambia|cambialo|ahora)\b", text))
    standalone = any(name in evidence.values for name in ("origen", "destino"))
    continued = bool(re.match(r"(?:y\b|para (?:hoy|manana)\b|(?:el\s+)?\d|hoy\b|manana\b|pasado manana\b|entre\b|a las\b|somos\b)", text))
    missing_route_reply = bool(state and standalone and len(evidence.values.keys() & {"origen", "destino"}) == 1
                               and evidence.values.keys() & state.pendientes.keys() & {"origen", "destino"})
    inherits = bool(state and (evidence.removed or correction or edit or missing_route_reply or (continued and not standalone)))
    intent = proposal.intencion
    values: dict = {}
    issues: dict[Restriction, Issue] = {}
    if inherits and state:
        values = state.plan.model_dump()
        issues = dict(state.pendientes)
        if evidence.removed:
            transition = "eliminacion"
        elif correction:
            transition = "correccion"
        elif edit or any(evidence.has(name) for name in ("fecha", "horario", "grupo", "cupo", "presupuesto")):
            transition = "modificacion"
        elif intent not in {"aclaracion", "buscar_viajes", state.intencion}:
            transition = "cambio_intencion"
        else:
            transition = "continuacion"
        if intent in {"aclaracion", "buscar_viajes"}:
            intent = state.intencion
    if "horario" in evidence.issues or evidence.has("horario") or "horario" in evidence.removed:
        for name in FIELDS["horario"]:
            values.pop(name, None)
    for name, fields in FIELDS.items():
        if name in evidence.removed or evidence.has(name) or name in evidence.issues:
            issues.pop(name, None)
        if name in evidence.removed or name in evidence.issues:
            for field_name in fields:
                values.pop(field_name, None)
    values.update(evidence.values)
    issues.update(evidence.issues)
    for name in ("origen", "destino"):
        if not values.get(name) or values[name] not in cities:
            issues[name] = "sin_resolver"
    if values.get("origen") == values.get("destino"):
        issues["destino"] = "sin_resolver"
    lower, upper = values.get("desde"), values.get("hasta")
    if (lower and lower.tzinfo) or (upper and upper.tzinfo) or (lower and upper and lower > upper):
        issues["horario"] = "sin_resolver"
    return State(intencion=intent, plan=Plan(**(dict.fromkeys(Plan.model_fields) | values)), pendientes=issues), transition
