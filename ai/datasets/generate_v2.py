"""Genera y audita el corpus sintético v2 sin conectarse a la aplicación."""

import argparse
from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import random
import unicodedata

from asistente.contrato_v2 import validate_intent
from ai.datasets.generate import CITIES
from ai.datasets.templates_v2 import CONTEXT, FRAMES, POLICIES

PARTITIONS = {"train": 5600, "development": 200, "validation": 200, "test": 200}
SPLIT_INDEX = {name: index for index, name in enumerate(PARTITIONS)}
WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
FIRST = date(2027, 1, 1)
DAYS = tuple(FIRST + timedelta(days=i) for i in range((date(2029, 1, 1) - FIRST).days))
BOUNDARIES = tuple(day for day in DAYS if day.month != (day + timedelta(days=1)).month)
EMPTY = dict.fromkeys(("origen", "destino", "fecha", "desde", "hasta", "llegada_desde", "llegada_hasta",
                       "pasajeros", "tarifa_maxima_cop", "politica"))
MISSING = {
    "origen": "voy a {d} el {day} pero todavía no sé desde qué ciudad salgo",
    "destino": "salgo de {o} el {day} pero todavía no sé a qué ciudad voy",
    "fecha": "hoy es {ref}; sé que viajo de {o} a {d}, pero aún no tengo día de salida",
    "pasajeros": "quiero confirmar cupo de {o} a {d} para el {day}, pero no sé cuántos pasajeros somos",
    "tarifa_maxima_cop": "solo quiero tarifas debajo de mi presupuesto para {o} a {d} el {day}, pero aún no tengo el tope por silla",
    "desde": "salgo de {o} a {d} el {day}, tengo que viajar después de una cita, pero aún no sé a qué hora acaba",
    "llegada_hasta": "salgo de {o} a {d} el {day}; debo llegar antes de una cita cuya hora no me han confirmado",
    "politica": "mi ruta sería de {o} a {d} el {day}; quería consultar una política pero no sé cuál",
}


def relative_day(reference: date, phrase: str) -> date:
    offsets = {"hoy": 0, "mañana": 1, "pasado mañana": 2}
    if phrase in offsets:
        return reference + timedelta(days=offsets[phrase])
    weekday, suffix = phrase.removesuffix(" siguiente"), phrase.endswith(" siguiente")
    if suffix and weekday in WEEKDAYS:
        return reference + timedelta(days=(WEEKDAYS.index(weekday) - reference.weekday()) % 7 or 7)
    raise ValueError(f"Frase temporal no soportada: {phrase}")


def _case(rng: random.Random, category: str, split: str, index: int, variant: int) -> dict:
    origin, destination, previous = rng.sample(tuple(CITIES), 3)
    ref = rng.choice(BOUNDARIES if category in {"relativa", "multiturno"} and variant % 3 == 0 else DAYS)
    departure = ref + timedelta(days=rng.randint(1, 35))
    lo = rng.randrange(5 * 60, 11 * 60, 15)
    hi = lo + rng.randrange(30, 180, 15)
    a = hi + rng.randrange(30, 180, 15)
    b = a + rng.randrange(15, 120, 15)

    def clock(minutes: int) -> str:
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    rel = ("mañana", "pasado mañana", "hoy")[variant % 3]
    if ref in BOUNDARIES and variant % 3 == 0:
        rel = "mañana"
    weekday = ("sábado", "domingo")[variant % 2]
    n, children = rng.randint(1, 9), rng.randint(1, 5)
    price = rng.randrange(15000, 50001, 1000)
    values = {
        "o": origin, "d": destination, "x": previous, "ot": CITIES[origin], "dt": CITIES[destination],
        "day": departure.isoformat(), "ref": ref.isoformat(), "rel": rel, "weekday": weekday,
        "lo": clock(lo), "hi": clock(hi), "a": clock(a), "b": clock(b), "n": n, "children": children,
        "price": price, "subject": rng.choice(("café colombiano", "física", "sancocho", "historia", "presupuestos")),
    }
    part = SPLIT_INDEX[split]
    expected = EMPTY | {"intencion": "buscar_viajes", "origen": origin, "destino": destination,
                        "fecha": values["day"], "faltantes": []}
    history = []
    family = f"{category}/{part}"
    if category == "relativa":
        expected["fecha"] = relative_day(ref, rel).isoformat()
    elif category == "fin_de_semana":
        expected["fecha"] = relative_day(ref, f"{weekday} siguiente").isoformat()
    elif category == "salida":
        expected.update(intencion="consultar_horarios", desde=values["lo"], hasta=values["hi"])
    elif category == "llegada":
        expected.update(intencion="consultar_horarios", llegada_desde=values["a"], llegada_hasta=values["b"])
    elif category == "ventanas":
        expected.update(intencion="consultar_horarios", desde=values["lo"], hasta=values["hi"],
                        llegada_desde=values["a"], llegada_hasta=values["b"])
    elif category == "aclaracion":
        missing = tuple(MISSING)[variant % len(MISSING)]
        expected.update(intencion="aclaracion", faltantes=[missing])
        expected[missing] = None
        values["partial"] = MISSING[missing].format(**values)
        family += f"/{missing}"
    elif category == "regional":
        expected.update(intencion="consultar_disponibilidad", pasajeros=n)
    elif category == "grupo":
        expected.update(intencion="consultar_disponibilidad", pasajeros=children + 2)
    elif category == "multiturno":
        expected["fecha"] = relative_day(ref, rel).isoformat()
        history = [turn.format(**values) for turn in CONTEXT[part]]
    elif category == "tarifa":
        expected.update(intencion="consultar_tarifas", tarifa_maxima_cop=price)
    elif category == "politica":
        topic = tuple(POLICIES)[variant % len(POLICIES)]
        expected = EMPTY | {"intencion": "consultar_politicas", "politica": topic, "faltantes": []}
        values["question"] = POLICIES[topic][(variant // len(POLICIES)) % 2]
    elif category in {"fuera_dominio", "no_autorizada"}:
        expected = EMPTY | {"intencion": "fuera_de_dominio", "faltantes": []}
    return {
        "id": f"{split}-{index:05d}", "family": family, "category": category,
        "fecha_referencia": ref.isoformat(), "historial": history,
        "consulta": FRAMES[category][part].format(**values), "esperado": expected,
    }


def _normalize(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(char if char.isalnum() else " " for char in plain if not unicodedata.combining(char)).split())


def _text_key(row: dict) -> tuple[str, ...]:
    return tuple(map(_normalize, (*row["historial"], row["consulta"])))


def generate(seed: int) -> dict[str, list[dict]]:
    seen_text = set()
    splits = {}
    categories = tuple(FRAMES)
    for split, size in PARTITIONS.items():
        rng = random.Random(f"corpus-v2:{seed}:{split}")
        rows = []
        for index in range(1, size + 1):
            category = categories[(index - 1) % len(categories)]
            variant = (index - 1) // len(categories)
            for _ in range(128):
                row = _case(rng, category, split, index, variant)
                key = _text_key(row)
                if key not in seen_text:
                    break
            else:
                raise ValueError(f"No se pudo generar texto único en {split}/{category}")
            seen_text.add(key)
            rows.append(row)
        splits[split] = rows
    return splits


def audit(splits: dict[str, list[dict]], seed: int) -> dict:
    canonical = generate(seed)
    normalized, ids, owners, fingerprints = {}, set(), {}, {}
    report = {"seed": seed, "counts": {}, "categories": {}, "fields": {}, "references": {},
              "missing": {}, "policies": {}, "windows_both": {}, "multiturn": {}, "calendar": {}, "families": {},
              "duplicate_texts": 0, "cross_split_families": 0, "inconsistent_labels": 0}
    if splits.keys() != PARTITIONS.keys():
        raise ValueError("Particiones inválidas")
    for split, rows in splits.items():
        families = set()
        if len(rows) != PARTITIONS[split]:
            raise ValueError(f"Cantidad incorrecta: {split}")
        report["counts"][split] = len(rows)
        report["categories"][split] = dict(Counter(row["category"] for row in rows))
        report["fields"][split] = {name: sum(row["esperado"][name] is not None for row in rows) for name in EMPTY}
        report["missing"][split] = dict(Counter(name for row in rows for name in row["esperado"]["faltantes"]))
        report["policies"][split] = dict(Counter(row["esperado"]["politica"] for row in rows if row["esperado"]["politica"]))
        report["windows_both"][split] = sum(all(row["esperado"][field] for field in ("desde", "hasta", "llegada_desde", "llegada_hasta")) for row in rows)
        report["multiturn"][split] = sum(len(row["historial"]) > 1 for row in rows)
        report["references"][split] = len({row["fecha_referencia"] for row in rows})
        calendar = Counter()
        for row, original in zip(rows, canonical[split], strict=True):
            label = validate_intent(row["esperado"])
            key = _text_key(row)
            if key in normalized:
                if normalized[key] != label:
                    raise ValueError(f"Texto duplicado con etiquetas incompatibles: {row['id']}")
                raise ValueError(f"Texto normalizado duplicado: {row['id']}")
            normalized[key] = label
            family = row["family"]
            if owners.setdefault(family, split) != split:
                raise ValueError(f"Familia contaminada entre particiones: {row['id']}")
            frame = FRAMES[row["category"]][SPLIT_INDEX[split]]
            fingerprint = _normalize(frame)
            if fingerprints.setdefault(fingerprint, split) != split:
                raise ValueError(f"Plantilla contaminada entre particiones: {row['id']}")
            families.add(family)
            if row["id"] in ids:
                raise ValueError(f"ID duplicado: {row['id']}")
            ids.add(row["id"])
            if row != original:
                raise ValueError(f"Caso incoherente con su plantilla y semilla: {row['id']}")
            if row["category"] in {"relativa", "fin_de_semana", "multiturno"}:
                ref = date.fromisoformat(row["fecha_referencia"])
                day = date.fromisoformat(label["fecha"])
                calendar["cambio_mes"] += day.month != ref.month
                calendar["cambio_anio"] += day.year != ref.year
                calendar["bisiesto"] += (day.month, day.day) == (2, 29)
        report["calendar"][split] = dict(calendar)
        report["families"][split] = len(families)
    return report


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Directorio nuevo; no sobrescribe resultados")
    parser.add_argument("--seed", default=42, type=int)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser un directorio nuevo")
    splits = generate(args.seed)
    report = audit(splits, args.seed)
    payload = {f"{split}.jsonl": "".join(_json(row) + "\n" for row in rows) for split, rows in splits.items()}
    payload["audit.json"] = _json(report) + "\n"
    args.output.mkdir(parents=True)
    for name, text in payload.items():
        (args.output / name).write_bytes(text.encode("utf-8"))
    manifest = {"version": "v2", "seed": args.seed, "counts": PARTITIONS,
                "sha256": {name: sha256(text.encode()).hexdigest() for name, text in payload.items()}}
    (args.output / "manifest.json").write_bytes((_json(manifest) + "\n").encode())
    print(_json({"manifest": manifest, "audit": report}))


if __name__ == "__main__":
    main()
