"""Export model × architecture × category and field tables from retained runs."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path

from ai.benchmark import _distribution
from ai.diagnostics.audit import aggregate, metrics
from ai.diagnostics.hybrid import functional_key


def load(path):
    return json.loads(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, default=Path(".ai-lab"))
    parser.add_argument("--output", type=Path, required=True, help="New directory for two TSV tables")
    args = parser.parse_args()
    lab = args.lab
    reports = load(lab / "benchmark-v2-verification/report.json")["verified"]
    paired = load(lab / "diagnosis-abc/verified.json")
    raw = (lab / "corpus-v2/development.jsonl").read_bytes()
    assert sha256(raw).hexdigest() == paired["manifest"]["dataset_sha256"]
    cases = {row["id"]:row for row in map(json.loads, raw.splitlines())}
    expected = {key: functional_key(case, case["esperado"]) for key, case in cases.items()}
    groups = defaultdict(list)

    def record(stamp, key, text, latency, calls):
        row = cases[key]
        evaluation = metrics(text, row["esperado"], row, oracle=expected[key])
        for category in ("all", row["category"]):
            groups[(*stamp, category)].append((evaluation, latency, calls))

    for device, evidence in reports.items():
        history = (lab / f"benchmark-v2-{device}/samples.jsonl").read_bytes()
        assert sha256(history).hexdigest() == evidence["original_sha256"]["samples.jsonl"]
        for row in map(json.loads, history.splitlines()):
            model, prompt, thought, _, _ = row["cell"].split("|")
            record(("archive", model, "A", device, prompt, thought), row["id"], row.get("response"), row.get("wall_ms"), 1)
    abc = (lab / "diagnosis-abc/samples.jsonl").read_bytes()
    assert sha256(abc).hexdigest() == paired["samples_sha256"]
    for row in map(json.loads, abc.splitlines()):
        text = row["stages"][0].get("response") if row["mode"] == "A" else json.dumps(row["intent"])
        record(("paired", paired["manifest"]["model"], row["mode"], "gpu", {"A": "specialized", "B": "joint", "C": "two_stage"}[row["mode"]], "off"),
               row["dataset_id"], text, row["wall_ms"], row["inferences"])
    d_manifest = load(lab / "diagnosis-d/summary.json")
    d_raw = (lab / "diagnosis-d/samples.jsonl").read_bytes()
    assert sha256(d_raw).hexdigest() == d_manifest["samples_sha256"]
    ids = set()
    for row in map(json.loads, d_raw.splitlines()):
        assert row["id"] not in ids
        ids.add(row["id"])
        record(("control", "none", "D", "cpu", "deterministic", "none"), row["id"], json.dumps(row["intent"]), row["wall_ms"], 0)
    assert ids == cases.keys()
    args.output.mkdir(parents=True)
    with (args.output / "categories.tsv").open("x", encoding="utf-8", newline="") as summary, (args.output / "fields.tsv").open("x", encoding="utf-8", newline="") as fields:
        sw, fw = csv.writer(summary, delimiter="\t"), csv.writer(fields, delimiter="\t")
        dims = ["corpus_run", "model", "architecture", "device", "prompt", "think", "category"]
        outcomes = ["strict", "normalized", "required", "contract_valid", "functional"]
        sw.writerow(dims + ["attempted", *outcomes, "latency_p50_ms", "latency_p95_ms", "counts_by_inferences"])
        fw.writerow(dims + ["field", "attempted", "raw_correct", "normalized_correct", "gold_nonnull", "raw_correct_gold_nonnull", "wrong_states"])
        for dims_value, values in sorted(groups.items()):
            report = aggregate([item[0] for item in values]); latency = _distribution(item[1] for item in values) or {}
            sw.writerow([*dims_value, report["n"], *[report[key] for key in outcomes], latency.get("p50"), latency.get("p95"), json.dumps(Counter(x[2] for x in values))])
            for field, row in report["fields"].items():
                fw.writerow([*dims_value, field, report["n"], row["raw"], row["normalized"], row["nonnull_support"], row["nonnull_raw"], json.dumps(row["wrong_states"])])
    print(f"{len(groups)} slices; counts with denominators, p50/p95 by query group and separate per-field table")


if __name__ == "__main__":
    main()
