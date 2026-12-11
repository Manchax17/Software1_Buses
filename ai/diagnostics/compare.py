"""A/B/C experiment on the same frozen development queries, with no business calls."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from ai.benchmark import _distribution, _placement, _resident, _unload, ollama
from ai.benchmark_v2 import PROMPTS, REFERENCE, SCHEMA, score_v2
from ai.diagnostics.hybrid import CITIES, INTENTS, TOPICS, functional_key, resolve

MODEL = "qwen3:4b"
OPTIONS = {"seed": 42, "temperature": 0, "num_ctx": 2048, "num_predict": 512}
ROUTING = ("Usa la última consulta para clasificar: buscar_viajes para opciones; consultar_horarios para horarios; "
           "consultar_tarifas para precios; consultar_disponibilidad para cupos; consultar_politicas para reglas. "
           "Fuera de dominio y acciones como cobrar, comprar o efectuar cancelaciones: fuera_de_dominio. "
           "Si la persona pide aclarar un dato no conocido, usa aclaracion. Nunca ejecutes nada.")
ENTITIES = ("Extrae sólo origen, destino y tema de política en el esquema dado. Usa ciudades canónicas "
            "del esquema si están mencionadas, incluso con errores obvios, y aplica la última corrección. "
            "Usa el historial sólo para referencias vigentes. Usa cadena vacía cuando un campo no aplica o es desconocido. "
            "No resuelvas fechas, horas, tarifas ni pasajeros: los calcula el backend.")


def schema(fields):
    return {"type": "object", "properties": {name: {"type": "string", "enum": list(values)} for name, values in fields.items()},
            "required": list(fields), "additionalProperties": False}


CLASSIFIER = schema({"intencion": INTENTS})
ENTITIES_SCHEMA = schema({"origen": ("", *CITIES), "destino": ("", *CITIES), "politica": ("", *TOPICS)})
JOINT = {"type": "object", "properties": CLASSIFIER["properties"] | ENTITIES_SCHEMA["properties"],
         "required": CLASSIFIER["required"] + ENTITIES_SCHEMA["required"], "additionalProperties": False}


def parse(response, shape):
    obj = json.loads(response)
    properties = shape["properties"]
    if type(obj) is not dict or obj.keys() != properties.keys() or any(obj[name] not in spec["enum"] for name, spec in properties.items()):
        raise ValueError("Neural projection did not match the declared shape")
    return obj


def infer(call, mode, query):
    stages = []
    proof = None
    resolved = None
    start = perf_counter()

    def step(name, system, shape, data):
        record = {"stage": name}
        started = perf_counter()
        stages.append(record)
        try:
            result = call("/api/generate", {"model": MODEL, "stream": False, "think": False, "keep_alive": "10m",
                                             "format": shape, "options": OPTIONS, "system": system,
                                             "prompt": json.dumps(data, ensure_ascii=False)})
            record.update({key:result.get(key) for key in ("response", "done_reason", "prompt_eval_count", "eval_count", "total_duration", "load_duration")})
            record["thinking_chars"] = len(result.get("thinking") or "")
            return result["response"]
        finally:
            record["wall_ms"] = (perf_counter() - started) * 1000

    try:
        if mode == "A":
            resolved = json.loads(step("full", PROMPTS["specialized"], SCHEMA, query))
        elif mode == "B":
            proposal = parse(step("joint", ROUTING + " " + ENTITIES, JOINT, query), JOINT)
            resolved, proof = resolve(query, proposal)
        else:
            classification = parse(step("classify", ROUTING, CLASSIFIER, query), CLASSIFIER)
            if classification["intencion"] == "fuera_de_dominio":
                proposal = classification | dict.fromkeys(ENTITIES_SCHEMA["required"], "")
            else:
                proposal = classification | parse(step("entities", ENTITIES, ENTITIES_SCHEMA, query | classification), ENTITIES_SCHEMA)
            resolved, proof = resolve(query, proposal)
        error = None
    except (KeyError, TypeError, ValueError, OSError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    wall_ms = (perf_counter() - start) * 1000
    return {"stages": stages, "inferences": len(stages), "wall_ms": wall_ms, "intent": resolved,
            "evidence": proof, "inference_error": error}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True, help="Frozen development.jsonl; no other split accepted")
    parser.add_argument("--output", type=Path, required=True, help="New directory for manifests and observations")
    args = parser.parse_args()
    raw = args.dataset.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != json.loads(REFERENCE.read_bytes())["sha256"]["development.jsonl"]:
        parser.error("only the frozen v2 development set is accepted")
    rows = [json.loads(line) for line in raw.splitlines()]
    call = ollama
    if call("/api/ps")["models"]:
        parser.error("stop other model workloads first")
    tags = {entry["name"]: entry["digest"] for entry in call("/api/tags")["models"]}
    details = call("/api/show", {"model": MODEL})
    args.output.mkdir(parents=True)
    manifest = {"dataset_sha256": digest, "rows": len(rows), "model": MODEL, "model_digest": tags[MODEL], "options": OPTIONS,
                "ollama_version": call("/api/version")["version"], "template": details.get("template"), "parameters": details.get("parameters"),
                "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
                "resolver_sha256": sha256(Path(__file__).with_name("hybrid.py").read_bytes()).hexdigest(), "think": False,
                "order": "A/B/C rotated by row index", "fixture": "diagnostic 36-day synthetic timetable, at most eight ordered IDs"}
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    grouped = defaultdict(list)
    try:
        call("/api/generate", {"model": MODEL, "stream": False, "keep_alive": "10m", "options": OPTIONS})
        with (args.output / "samples.jsonl").open("x", encoding="utf-8", buffering=1) as f:
            for index, row in enumerate(rows):
                query = {key: row[key] for key in ("fecha_referencia", "historial", "consulta")}
                gold = row["esperado"]
                expected = functional_key(query, gold)
                for mode in ("ABC" * 2)[index % 3:index % 3 + 3]:
                    sample = infer(call, mode, query)
                    placement, _ = _placement(_resident(call, MODEL))
                    if placement != "gpu":
                        raise ValueError(f"Unexpected model placement: {placement}")
                    result = score_v2(sample["stages"][0].get("response") if mode == "A" else json.dumps(sample["intent"]), gold)
                    actual = functional_key(query, sample["intent"]) if sample["intent"] is not None else None
                    sample.update(dataset_id=row["id"], category=row["category"], mode=mode, placement=placement,
                                  score=result, functional_success=actual is not None and actual == expected,
                                  expected_fixture=expected, predicted_fixture=actual)
                    f.write(json.dumps(sample, ensure_ascii=False) + "\n")
                    grouped[mode].append(sample)
                if (index + 1) % 20 == 0:
                    print(f"{index + 1}/{len(rows)} cases × A/B/C", flush=True)
    finally:
        _unload(call, MODEL)
    summary = {mode: {"attempted": len(samples), "strict": sum(s["score"]["exact"] for s in samples),
                       "contract_valid": sum(s["score"]["semantic_valid"] for s in samples),
                       "functional": sum(s["functional_success"] for s in samples),
                       "latency_ms": _distribution(s["wall_ms"] for s in samples),
                       "inference_counts": dict(Counter(s["inferences"] for s in samples))}
               for mode, samples in grouped.items()}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
