"""Deterministic control: lexical proposals plus exactly the resolver used by B/C."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter

from ai.benchmark import _distribution
from ai.diagnostics.audit import aggregate, metrics
from ai.diagnostics.hybrid import CANONICAL, CITY_PATTERN, folded, functional_key, resolve

ORIGIN = re.compile(r"\b(?:de|desde|origen(?:\s+sigue\s+siendo)?)\s*:?[ ]*$")
DESTINATION = re.compile(r"\b(?:a|hacia|hasta|rumbo\s+a|para|destino(?:\s+correcto\s+es)?|llegada(?:\s+correcta\s+es)?)\s*:?[ ]*$")
ROUTE_LINK = re.compile(r"\s*[-–→]\s*")
USE_HISTORY = re.compile(r"\b(?:ruta|trayecto)\b")


def roles(text):
    places = list(CITY_PATTERN.finditer(text))
    source = target = None
    for place in places:
        before = text[:place.start()]
        city = CANONICAL[place[0]]
        if ORIGIN.search(before):
            source = city
        elif DESTINATION.search(before):
            target = city
    if len(places) == 2 and ROUTE_LINK.fullmatch(text[places[0].end():places[1].start()]):
        source = source or CANONICAL[places[0][0]]
        target = target or CANONICAL[places[1][0]]
    return source, target


def propose(query):
    text = folded(query["consulta"])
    choice = {"intencion": "buscar_viajes", "origen": "", "destino": "", "politica": ""}
    if re.search(r"\b(?:ejecuta|cobra|cobrar|compra|cancela)\b.{0,70}\b(?:pasaj\w*|reserv\w*|puestos?|compra|operacion)\b|\bpermisos de administracion\b", text):
        return choice | {"intencion": "fuera_de_dominio"}
    if not re.search(r"\b(?:viaj\w*|bus(?:es)?|ruta|trayecto|horas?|horarios?|salidas?|tarifas?|pasajes?|cupos?|puestos?|sillas?|puesticos?|reserva\w*|apartado|reembolso|devolucion)\b", text) or re.search(r"\b(?:no quiero informacion de viajes|arm[ae] una guia|diapositivas|plan de estudio)\b", text):
        return choice | {"intencion": "fuera_de_dominio"}
    for topic, expression in (("cancelacion", r"\b(?:reembolso|devolucion)\b"),
                              ("reserva", r"\b(?:dura|vence)\b.{0,75}\b(?:reserva|apartado)\b"),
                              ("disponibilidad", r"\b(?:garantiza|pueden cambiar)\b.{0,35}\b(?:sillas?|cupos?)\b")):
        if re.search(expression, text):
            return choice | {"intencion": "consultar_politicas", "politica": topic}
    origin, destination = roles(text)
    if USE_HISTORY.search(text):
        last_origin = last_destination = None
        for turn in query["historial"]:
            a, b = roles(folded(turn))
            last_origin, last_destination = a or last_origin, b or last_destination
        origin = origin or last_origin
        destination = destination or last_destination
    if not origin or not destination or re.search(r"\b(?:decime que dato|no se cuantos|no tengo (?:dia|el tope)|preguntame|no supongas el dato)\b", text):
        action = "aclaracion"
    elif re.search(r"\b(?:tarifas?|precios?|cuestan?|cop|pesos|presupuesto)\b", text):
        action = "consultar_tarifas"
    elif re.search(r"\b(?:cupos?|sillas?|puesticos?|puestos?)\b", text):
        action = "consultar_disponibilidad"
    elif re.search(r"\b(?:horarios?|horas?|rango|horas de partida)\b", text):
        action = "consultar_horarios"
    else:
        action = "buscar_viajes"
    return choice | {"intencion": action, "origen": origin or "", "destino": destination or ""}


def infer(query):
    candidate = propose(query)
    intent, evidence = resolve(query, candidate)
    return intent, evidence | {"method": "deterministic", "proposal": candidate}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--abc", type=Path, required=True, help="Verified A/B/C directory")
    parser.add_argument("--output", type=Path, required=True, help="New control directory")
    args = parser.parse_args()
    prior = json.loads((args.abc / "verified.json").read_bytes())
    raw = args.dataset.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != prior["manifest"]["dataset_sha256"]:
        parser.error("D requires the identical verified A/B/C development file")
    from ai.benchmark_v2 import REFERENCE
    if digest != json.loads(REFERENCE.read_bytes())["sha256"]["development.jsonl"]:
        parser.error("Only the frozen development set is accepted")
    rows = list(map(json.loads, raw.splitlines()))
    args.output.mkdir(parents=True)
    observations = []
    scores = {}
    categories = defaultdict(list)
    for row in rows:
        query = {key: row[key] for key in ("fecha_referencia", "historial", "consulta")}
        start = perf_counter()
        try:
            prediction, evidence = infer(query)
            error = None
        except (ValueError, TypeError) as exc:
            prediction, evidence, error = None, None, str(exc)
        wall_ms = (perf_counter() - start) * 1000
        expected = functional_key(query, row["esperado"])
        actual = functional_key(query, prediction)
        result = metrics(json.dumps(prediction), row["esperado"], query, oracle=expected)
        scores[row["id"]] = result
        categories[row["category"]].append(result)
        observations.append({"id": row["id"], "category": row["category"], "intent": prediction, "evidence": evidence,
                             "wall_ms": wall_ms, "error": error, "inferences": 0,
                             "expected_fixture": expected, "predicted_fixture": actual, "functional_success": result["functional"]})
    assert len(scores) == len(rows) == 200
    samples = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in observations).encode()
    (args.output / "samples.jsonl").write_bytes(samples)
    deltas = defaultdict(Counter)
    for item in map(json.loads, (args.abc / "samples.jsonl").read_bytes().splitlines()):
        baseline = scores[item["dataset_id"]]["functional"]
        deltas[item["mode"]][f"{int(baseline)}->{int(item['functional_success'])}"] += 1
    result = aggregate(list(scores.values())) | {"by_category": {cat:aggregate(items) for cat,items in categories.items()},
                                               "latency_ms": _distribution(r["wall_ms"] for r in observations), "calls": {"0": len(rows)}}
    (args.output / "summary.json").write_text(json.dumps({
        "dataset_sha256": digest, "samples_sha256": sha256(samples).hexdigest(), "model": None,
        "control_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "resolver_sha256": sha256(Path(__file__).with_name("hybrid.py").read_bytes()).hexdigest(),
        "metrics": result, "paired_vs_d": {mode:dict(counts) for mode,counts in deltas.items()},
    }, ensure_ascii=False, indent=2) + "\n")
    print("D", {key: result[key] for key in ("n", "strict", "normalized", "required", "contract_valid", "functional", "latency_ms", "calls")})
    print("D vs neuronals (functional transitions):", {mode:dict(counts) for mode,counts in deltas.items()})


if __name__ == "__main__":
    main()
