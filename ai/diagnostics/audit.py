"""Re-score frozen evidence without rewriting it or treating invalid outputs as valid."""

import argparse
from collections import Counter, defaultdict
from datetime import date, time
from hashlib import sha256
import json
from pathlib import Path
import random
import re

from ai.benchmark_v2 import FIELDS, REFERENCE, score_v2
from ai.diagnostics.hybrid import CANONICAL, folded, functional_key
from asistente.contrato_v2 import RepresentationError, SemanticError, validate_intent


class DuplicateKey(ValueError):
    pass


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKey(key)
        result[key] = value
    return result


def same(left, right):
    return type(left) is type(right) and left == right


def normalized(value):
    result = dict(value)
    for name, item in value.items():
        if name in {"origen", "destino"} and isinstance(item, str):
            result[name] = CANONICAL.get(folded(" ".join(item.split())), item)
        elif name == "fecha" and isinstance(item, str) and re.fullmatch(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}", item):
            try:
                result[name] = date(*map(int, item.split("-"))).isoformat()
            except ValueError:
                pass
        elif name in {"desde", "hasta", "llegada_desde", "llegada_hasta"} and isinstance(item, str) and re.fullmatch(r"[0-9]{1,2}:[0-9]{2}", item):
            try:
                result[name] = time(*map(int, item.split(":"))).isoformat(timespec="minutes")
            except ValueError:
                pass
        elif name in {"pasajeros", "tarifa_maxima_cop"} and isinstance(item, str) and re.fullmatch(r"[0-9]{1,9}", item):
            result[name] = int(item)
        elif name == "faltantes" and isinstance(item, list) and all(isinstance(field, str) for field in item):
            result[name] = sorted(item)  # no deduplication
    return result


def mandatory(gold):
    intent = gold["intencion"]
    if intent == "aclaracion":
        return ("intencion", "faltantes")
    if intent == "consultar_politicas":
        return ("intencion", "politica")
    if intent == "fuera_de_dominio":
        return ("intencion",)
    return ("intencion", "origen", "destino")


def metrics(text, gold, query, oracle=None):
    legacy = score_v2(text, gold)
    value, issue = {}, None
    try:
        value = json.loads(text, object_pairs_hook=object_pairs)
        if type(value) is not dict:
            value = {}
            issue = {"layer": "representation_schema", "evidence": "top-level JSON is not an object"}
    except DuplicateKey as issue_key:
        issue = {"layer": "duplicate_key", "evidence": str(issue_key)}
    except (TypeError, json.JSONDecodeError) as exc:
        issue = {"layer": "representation_json", "evidence": "empty response" if text == "" else str(exc)}
    raw_valid = False
    if issue is None:
        try:
            validate_intent(value)
            raw_valid = True
        except RepresentationError as exc:
            issue = {"layer": "representation_schema", "evidence": str(exc)}
        except SemanticError as exc:
            issue = {"layer": "semantic_contract", "evidence": str(exc)}
    clean = normalized(value)
    target = normalized(gold)
    fields = {key: {"raw_correct": key in value and same(value[key], gold[key]),
                    "normalized_correct": key in clean and same(clean[key], target[key]),
                    "gold_nonnull": gold[key] is not None,
                    "state": ("omitted" if key not in value else "null" if value[key] is None else "empty" if value[key] == "" else "present")}
              for key in FIELDS}
    normal_exact = False
    try:
        normal_exact = validate_intent(clean) == target
    except ValueError:
        pass
    if issue is None and not legacy["exact"]:
        issue = {"layer": "semantic_extraction", "evidence": [key for key, item in fields.items() if not item["raw_correct"]]}
    actual = functional_key(query, value) if raw_valid else None
    if oracle is None:
        oracle = functional_key(query, gold)
    return {"legacy_strict": legacy["exact"], "strict": raw_valid and legacy["exact"], "normalized": normal_exact,
            "contract_valid": raw_valid, "required": all(fields[key]["normalized_correct"] for key in mandatory(gold)),
            "functional": actual is not None and actual == oracle, "fields": fields, "diagnostic": issue}


def aggregate(rows):
    return {"n": len(rows), **{key: sum(row[key] for row in rows) for key in
            ("legacy_strict", "strict", "normalized", "contract_valid", "required", "functional")},
            "errors": dict(Counter(row["diagnostic"]["layer"] for row in rows if row["diagnostic"])),
            "evidence": dict(Counter(str(row["diagnostic"]["evidence"]) for row in rows
                                     if row["diagnostic"] and row["diagnostic"]["layer"] != "semantic_extraction")),
            "fields": {key: {"raw": sum(row["fields"][key]["raw_correct"] for row in rows),
                             "normalized": sum(row["fields"][key]["normalized_correct"] for row in rows),
                             "nonnull_support": sum(row["fields"][key]["gold_nonnull"] for row in rows),
                             "nonnull_raw": sum(row["fields"][key]["gold_nonnull"] and row["fields"][key]["raw_correct"] for row in rows),
                             "wrong_states": dict(Counter(row["fields"][key]["state"] for row in rows if not row["fields"][key]["raw_correct"]))}
                       for key in FIELDS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, default=Path(".ai-lab"))
    parser.add_argument("--output", type=Path, required=True, help="New evidence directory; originals stay unchanged")
    opt = parser.parse_args()
    raw = (opt.lab / "corpus-v2/development.jsonl").read_bytes()
    assert sha256(raw).hexdigest() == json.loads(REFERENCE.read_bytes())["sha256"]["development.jsonl"]
    cases = {row["id"]:row for row in map(json.loads, raw.splitlines())}
    oracle = {key: functional_key(row, row["esperado"]) for key, row in cases.items()}
    original = json.loads((opt.lab / "benchmark-v2-verification/report.json").read_bytes())["verified"]
    reports = {}
    failures = defaultdict(list)
    for device, n in (("gpu", 2400), ("cpu", 192)):
        samples = (opt.lab / f"benchmark-v2-{device}/samples.jsonl").read_bytes()
        assert sha256(samples).hexdigest() == original[device]["original_sha256"]["samples.jsonl"]
        cells, cats, measurements, seen = defaultdict(list), defaultdict(list), [], set()
        for sample in map(json.loads, samples.splitlines()):
            key, cell = sample["id"], sample["cell"]
            assert (key, cell) not in seen
            seen.add((key, cell))
            case = cases[key]
            assert case["category"] == sample["category"]
            result = metrics(sample.get("response"), case["esperado"], case, oracle[key])
            assert result["legacy_strict"] == sample["exact"]
            measurements.append(result)
            cells[cell].append(result)
            cats[case["category"]].append(result)
            if device == "gpu" and not result["strict"]:
                failures[case["category"]].append({"case": case, "cell": cell, "raw": sample.get("response"),
                    "incorrect_fields": [name for name, field in result["fields"].items() if not field["raw_correct"]],
                    "diagnosis": result["diagnostic"], "normalized_exact": result["normalized"], "functional": result["functional"],
                    "done_reason": sample.get("done_reason"), "eval_count": sample.get("eval_count")})
        assert len(seen) == n
        reports[device] = aggregate(measurements) | {"by_cell": {key: aggregate(value) for key, value in cells.items()},
                                                     "by_category": {key: aggregate(value) for key, value in cats.items()}}
    chosen = []
    rng = random.Random(20261210)
    for category, examples in sorted(failures.items()):
        layers = defaultdict(list)
        rng.shuffle(examples)
        for row in examples:
            layers[row["diagnosis"]["layer"]].append(row)
        pending = [rows.pop() for rows in layers.values()][:4]
        while len(pending) < 4:
            pending.append(next(rows.pop() for rows in layers.values() if rows))
        chosen.extend(pending)
    assert len(chosen) == 64
    opt.output.mkdir(parents=True)
    (opt.output / "aggregate.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2) + "\n")
    (opt.output / "failures-64.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in chosen))
    for device, report in reports.items():
        print(device, {key: report[key] for key in ("n", "strict", "normalized", "required", "functional", "errors")})


if __name__ == "__main__":
    main()
