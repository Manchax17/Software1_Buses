"""Small, non-tuning runtime probes of the reasoning channel and JSON grammar."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from ai.benchmark import _placement, _resident, _unload, ollama
from ai.benchmark_v2 import REFERENCE, SCHEMA, PROMPTS, score_v2
from ai.diagnostics.compare import MODEL, OPTIONS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New JSON evidence file")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("new output path required")
    raw = args.dataset.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != json.loads(REFERENCE.read_bytes())["sha256"]["development.jsonl"]:
        parser.error("only the frozen development file is accepted")
    if ollama("/api/ps")["models"]:
        parser.error("stop other model workloads first")
    rows = [json.loads(line) for line in raw.splitlines()[:6]]
    observations = []
    try:
        for row in rows:
            query = {key: row[key] for key in ("fecha_referencia", "historial", "consulta")}
            for name, think, fmt in (("control", False, SCHEMA), ("think_only", True, SCHEMA), ("grammar_only", False, "json")):
                result = ollama("/api/generate", {"model": MODEL, "think": think, "stream": False, "keep_alive": "3m",
                                                 "options": OPTIONS, "format": fmt, "system": PROMPTS["specialized"],
                                                 "prompt": json.dumps(query, ensure_ascii=False)})
                if _placement(_resident(ollama, MODEL))[0] != "gpu":
                    raise ValueError("Probe model did not stay fully on GPU")
                observations.append({"id": row["id"], "profile": name, "query": query,
                                     "score": score_v2(result.get("response"), row["esperado"]),
                                     **{key:result.get(key) for key in ("response", "thinking", "done_reason", "prompt_eval_count", "eval_count")}})
    finally:
        _unload(ollama, MODEL)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump({"model": MODEL, "development_sha256": digest, "observations": observations}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    for name in ("control", "think_only", "grammar_only"):
        group = [row for row in observations if row["profile"] == name]
        print(name, "empty", sum(not row["response"] for row in group), "thinking", sum(bool(row["thinking"]) for row in group),
              "valid", sum(row["score"]["semantic_valid"] for row in group), "exact", sum(row["score"]["exact"] for row in group), flush=True)


if __name__ == "__main__":
    main()
