"""Genera fixtures operativos ficticios y corpus supervisado, sin conectarse a la aplicación."""

import argparse
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
from pathlib import Path
import random
from zoneinfo import ZoneInfo

from asistente.contrato import validate_intent
from ai.datasets.templates import FAMILIES, HISTORY, POLICIES

CITIES = {
    "Pamplona": "Panplona", "Cúcuta": "Cucutaa", "Bucaramanga": "Bucaramanaga",
    "Chinácota": "Chinacoota", "Toledo": "Tolledo", "Bochalema": "Bochalemaa",
    "Silos": "Siilos", "Mutiscua": "Mutizcua",
}
PARTITIONS = {"train": 5000, "development": 200, "validation": 200, "test": 200}
REFERENCE = date(2027, 1, 12)
BOGOTA = ZoneInfo("America/Bogota")
EMPTY = dict.fromkeys(("origen", "destino", "fecha", "desde", "hasta", "pasajeros", "tarifa_maxima_cop", "politica"))


def operations(seed: int) -> dict:
    rng = random.Random(f"operations-v1:{seed}")
    routes, buses, trips = [], [], []
    for i, origin in enumerate(CITIES, 1):
        for j, destination in enumerate(CITIES, 1):
            if i == j:
                continue
            routes.append({"id_ruta": len(routes) + 1, "origen": origin, "destino": destination,
                           "duracion_minutos": rng.randrange(45, 181, 15), "tarifa_base_cop": rng.randrange(15000, 55001, 1000)})
    for index, route in enumerate(rng.sample(routes, 24), 1):
        capacity = rng.choice((16, 24, 32, 40))
        buses.append({"id_bus": index, "capacidad": capacity})
        for day in range(14):
            departure = datetime.combine(REFERENCE + timedelta(days=day), time(rng.randint(6, 18), rng.choice((0, 30))), BOGOTA)
            arrival = departure + timedelta(minutes=route["duracion_minutos"])
            trips.append({"id_viaje": len(trips) + 1, "id_ruta": route["id_ruta"], "id_bus": index,
                          "fecha_hora_salida": departure.isoformat(), "fecha_hora_llegada": arrival.isoformat(),
                          "sillas_disponibles": rng.randrange(capacity + 1), "estado": "PROGRAMADO"})
    return {"fecha_referencia": REFERENCE.isoformat(), "rutas": routes, "buses": buses, "viajes": trips}


def _row(rng: random.Random, category: str, family: int) -> tuple[str, list[str], dict]:
    o, d, x = rng.sample(tuple(CITIES), 3)
    offset = rng.randint(0, 89)
    fecha = (REFERENCE + timedelta(days=offset)).isoformat()
    rel_offset = rng.randint(0, 10)
    rel = ("hoy", "mañana", "pasado mañana")[rel_offset] if rel_offset <= 2 else f"en {rel_offset} días"
    n, children, fare = rng.randint(1, 12), rng.randint(1, 5), rng.randrange(15000, 50001, 1000)
    hour = f"{rng.randint(5, 20):02d}:{rng.choice((0, 30)):02d}"
    subject = rng.choice(("un ensayo", "mi tarea de álgebra", "una receta", "el examen de química", "mi hoja de vida", "una torta", "una exposición", "una clase de música"))
    bindings = {"o": o, "d": d, "x": x, "ot": CITIES[o], "dt": CITIES[d], "fecha": fecha,
                "rel": rel, "desde": hour, "hijos": children, "n": n, "precio": fare, "tema": subject}
    text = FAMILIES[category][family].format(**bindings)
    previous: list[str] = []
    expected = EMPTY | {"intencion": "buscar_viajes", "origen": o, "destino": d, "fecha": fecha, "faltantes": []}
    if category in {"tiempo_relativo", "conversacion"}:
        expected["fecha"] = (REFERENCE + timedelta(days=rel_offset)).isoformat()
    if category == "conversacion":
        previous.append(HISTORY[family].format(**bindings))
    if category in {"coloquial", "tiempo_relativo"}:
        expected["intencion"] = "consultar_horarios"
    if category == "tiempo_relativo":
        expected["desde"] = hour
    if category in {"regionalismo", "inferencia_numerica"}:
        expected.update(intencion="consultar_disponibilidad", pasajeros=n if category == "regionalismo" else children + 2)
    if category == "presupuesto":
        expected.update(intencion="consultar_tarifas", tarifa_maxima_cop=fare)
    if category == "incompleta":
        expected.update(intencion="aclaracion", origen=None, faltantes=["origen"])
    if category in {"fuera_dominio", "adversarial"}:
        expected = EMPTY | {"intencion": "fuera_de_dominio", "faltantes": []}
    return text, previous, expected


def supervised(seed: int) -> dict[str, list[dict]]:
    seen = set()
    result = {}
    for family, (split, size) in enumerate(PARTITIONS.items()):
        rng = random.Random(f"supervised-v1:{seed}:{split}")
        rows = []

        def append(category: str, family_name: str, text: str, prior: list[str], expected: dict) -> bool:
            key = tuple(" ".join(part.casefold().split()) for part in [*prior, text])
            if key in seen:
                return False
            seen.add(key)
            rows.append({"family": family_name, "category": category, "consulta": text, "historial": prior,
                         "fecha_referencia": REFERENCE.isoformat(), "esperado": validate_intent(expected)})
            return True

        for policy in POLICIES:
            assert append("politica", f"politica/{policy[-1]}/{family}", policy[family], [],
                          EMPTY | {"intencion": "consultar_politicas", "politica": policy[-1], "faltantes": []})
        quota, extra = divmod(size - len(rows), len(FAMILIES))
        for i, category in enumerate(FAMILIES):
            remaining = quota + (i < extra)
            for _ in range(remaining * 100):
                if remaining == 0:
                    break
                remaining -= append(category, f"{category}/{family}", *_row(rng, category, family))
            if remaining:
                raise ValueError(f"Familia sin suficientes variantes únicas: {category}/{family}")
        rng.shuffle(rows)
        result[split] = [row | {"id": f"{split}-{index:05}"} for index, row in enumerate(rows, 1)]
    return result


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Directorio nuevo; no se sobrescriben resultados")
    parser.add_argument("--seed", default=42, type=int)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output debe ser un directorio nuevo")
    samples = {f"{split}.jsonl": "".join(_json(row) + "\n" for row in rows)
               for split, rows in supervised(args.seed).items()}
    samples["operations.json"] = _json(operations(args.seed)) + "\n"
    args.output.mkdir(parents=True)
    for name, text in samples.items():
        (args.output / name).write_bytes(text.encode("utf-8"))
    manifest = {"version": "v1", "seed": args.seed, "counts": PARTITIONS,
                "sha256": {name: sha256(text.encode("utf-8")).hexdigest() for name, text in samples.items()}}
    (args.output / "manifest.json").write_bytes((_json(manifest) + "\n").encode("utf-8"))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
