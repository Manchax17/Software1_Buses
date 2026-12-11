"""Locate recurring malformed windows and empty outputs in the original GPU archive."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from asistente.contrato_v2 import SemanticError, validate_intent


HOUR = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d\Z")
PAIRS = (("desde", "hasta"), ("llegada_desde", "llegada_hasta"))
REASON = "Ventana invertida: desde/hasta"


def inverted(obj, pair):
    lo, hi = (obj.get(key) for key in pair)
    return isinstance(lo, str) and isinstance(hi, str) and HOUR.fullmatch(lo) and HOUR.fullmatch(hi) and lo > hi


def summarize(cases, samples):
    flags = Counter()
    cases_inverted, empty = [], []
    for sample in samples:
        text = sample.get("response")
        if text == "":
            empty.append({key: sample.get(key) for key in ("id", "category", "cell", "response", "done_reason", "eval_count", "thinking")})
        try:
            obj = json.loads(text)
        except (ValueError, TypeError):
            continue
        if type(obj) is not dict:
            continue
        for pair in PAIRS:
            if inverted(obj, pair):
                flags["/".join(pair)] += 1
        try:
            validate_intent(obj)
        except SemanticError as error:
            if str(error) != REASON:
                continue
        except ValueError:
            continue
        else:
            continue
        case = cases[sample["id"]]
        gold = case["esperado"]
        expected = [gold[key] for key in PAIRS[0]]
        observed = [obj[key] for key in PAIRS[0]]
        cases_inverted.append({"id": sample["id"], "cell": sample["cell"], "category": case["category"],
                               "consulta": case["consulta"], "historial": case["historial"], "expected": expected,
                               "observed": observed, "expected_arity": sum(x is not None for x in expected),
                               "is_exact_reverse_of_gold": None not in expected and observed == list(reversed(expected)),
                               "done_reason": sample.get("done_reason"), "eval_count": sample.get("eval_count")})
    return {
        "all_parseable_inversions": dict(flags), "validator_first_departure_error": len(cases_inverted),
        "by_cell": dict(Counter(record["cell"] for record in cases_inverted)),
        "by_category": dict(Counter(record["category"] for record in cases_inverted)),
        "by_observed_pair": dict(Counter("–".join(record["observed"]) for record in cases_inverted)),
        "expected_bound_count": dict(Counter(record["expected_arity"] for record in cases_inverted)),
        "reversed_gold_pair": sum(record["is_exact_reverse_of_gold"] for record in cases_inverted),
        "departure_cases": cases_inverted,
        "empty": {"count": len(empty), "by_cell": dict(Counter(row["cell"] for row in empty)),
                  "done_reasons": dict(Counter(row["done_reason"] for row in empty)),
                  "eval_count_min": min((row["eval_count"] for row in empty), default=None),
                  "eval_count_max": max((row["eval_count"] for row in empty), default=None),
                  "archive_thinking_available": any("thinking" in row and row["thinking"] is not None for row in empty),
                  "cases": empty},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, default=Path(".ai-lab"))
    parser.add_argument("--output", type=Path, required=True, help="New JSON evidence file")
    args = parser.parse_args()
    verified = json.loads((args.lab / "benchmark-v2-verification/report.json").read_bytes())["verified"]["gpu"]
    case_bytes = (args.lab / "corpus-v2/development.jsonl").read_bytes()
    sample_bytes = (args.lab / "benchmark-v2-gpu/samples.jsonl").read_bytes()
    assert sha256(case_bytes).hexdigest() == verified["manifest"]["dataset_sha256"]
    assert sha256(sample_bytes).hexdigest() == verified["original_sha256"]["samples.jsonl"]
    cases = {row["id"]: row for row in map(json.loads, case_bytes.splitlines())}
    report = summarize(cases, list(map(json.loads, sample_bytes.splitlines())))
    assert report["validator_first_departure_error"] == 398 and report["empty"]["count"] == 400
    report["max_tokens"] = verified["manifest"]["options"]["num_predict"]
    report["num_ctx"] = verified["manifest"]["options"]["num_ctx"]
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    short = {key: value for key, value in report.items() if key not in ("departure_cases", "empty", "by_observed_pair")}
    print(json.dumps(short, ensure_ascii=False, indent=2))
    print("Top pairs:", Counter(report["by_observed_pair"]).most_common(10))
    print("Empty outputs:", {key: value for key, value in report["empty"].items() if key != "cases"})


if __name__ == "__main__":
    main()
