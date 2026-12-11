"""Verify all three paired runs and apply the same audited metrics to them."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from ai.benchmark import _distribution
from ai.diagnostics.audit import aggregate, metrics
from ai.diagnostics.hybrid import functional_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, default=Path(".ai-lab"))
    parser.add_argument("--output", type=Path, required=True, help="New JSON evidence file")
    args = parser.parse_args()
    root = args.lab / "diagnosis-abc"
    manifest = json.loads((root / "manifest.json").read_bytes())
    raw = (args.lab / "corpus-v2/development.jsonl").read_bytes()
    assert sha256(raw).hexdigest() == manifest["dataset_sha256"]
    cases = {row["id"]:row for row in map(json.loads, raw.splitlines())}
    assert len(cases) == manifest["rows"] == 200
    expected = {key: functional_key(row, row["esperado"]) for key,row in cases.items()}
    assert all(value is not None for value in expected.values())
    samples = (root / "samples.jsonl").read_bytes()
    grouped, measured = defaultdict(dict), defaultdict(dict)
    for sample in map(json.loads, samples.splitlines()):
        key, mode = sample["dataset_id"], sample["mode"]
        assert key not in grouped[mode] and mode in "ABC" and sample["placement"] == "gpu"
        row = cases[key]
        assert row["category"] == sample["category"] and sample["inferences"] == len(sample["stages"])
        assert sample["inferences"] in ({1, 2} if mode == "C" else {1})
        text = sample["stages"][0].get("response") if mode == "A" else json.dumps(sample["intent"])
        result = metrics(text, row["esperado"], row, expected[key])
        assert result["legacy_strict"] == sample["score"]["exact"] and result["functional"] == sample["functional_success"]
        grouped[mode][key] = sample
        measured[mode][key] = result
    recorded = json.loads((root / "summary.json").read_bytes())
    report = {}
    for mode, rows in grouped.items():
        assert rows.keys() == cases.keys()
        result = aggregate(list(measured[mode].values()))
        assert result["legacy_strict"] == recorded[mode]["strict"] and result["functional"] == recorded[mode]["functional"]
        by_category = defaultdict(list)
        for key, value in measured[mode].items():
            by_category[cases[key]["category"]].append(value)
        stages = [stage for sample in rows.values() for stage in sample["stages"]]
        report[mode] = result | {"latency_ms": _distribution(sample["wall_ms"] for sample in rows.values()),
                                  "calls": dict(Counter(sample["inferences"] for sample in rows.values())),
                                  "model_errors": dict(Counter(s["inference_error"] for s in rows.values() if s["inference_error"])),
                                  "input_token_max": max((s.get("prompt_eval_count") or 0 for s in stages), default=0),
                                  "output_token_max": max((s.get("eval_count") or 0 for s in stages), default=0),
                                  "stop_reasons": dict(Counter(s.get("done_reason") for s in stages)),
                                  "by_category": {key: aggregate(values) for key,values in by_category.items()}}
    assert report.keys() == recorded.keys() == {"A","B","C"}
    adjacent = {}
    for old, new in (("A","B"),("A","C"),("B","C")):
        adjacent[f"{old}-{new}"] = dict(Counter(f"{int(measured[old][key]['functional'])}->{int(measured[new][key]['functional'])}" for key in cases))
    with args.output.open("x", encoding="utf-8") as f:
        json.dump({"manifest": manifest, "samples_sha256": sha256(samples).hexdigest(),
                   "metrics": report, "paired_functional_transitions": adjacent}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    for mode, stats in report.items():
        print(mode, {key: stats[key] for key in ("n", "strict", "normalized", "required", "functional", "latency_ms", "calls",
                                                 "input_token_max", "output_token_max", "stop_reasons")})


if __name__ == "__main__":
    main()
