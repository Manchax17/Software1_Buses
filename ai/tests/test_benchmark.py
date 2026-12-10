from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ai import benchmark
from ai.datasets.generate import supervised


class BenchmarkTest(TestCase):
    def test_run_resumes_and_rejects_changed_gold(self):
        case = supervised(42)["development"][0]
        model = benchmark.MODELS[0]
        calls = []
        loaded = False

        def ollama(path, payload=None, timeout=60, port=11434):
            nonlocal loaded
            if path == "/api/tags":
                return {"models": [{"name": model, "digest": "test-digest"}]}
            if path == "/api/version":
                return {"version": "test"}
            if path == "/api/ps":
                return {"models": [{"name": model, "size": 750, "size_vram": 0}] if loaded else []}
            loaded = payload["keep_alive"] != 0
            calls.append(payload)
            return {"response": json.dumps(case["esperado"]), "eval_count": 20, "eval_duration": 500_000_000}

        with TemporaryDirectory() as directory, patch.object(benchmark, "ollama", side_effect=ollama):
            path = Path(directory)
            dataset = path / "development.jsonl"
            dataset.write_text(json.dumps(case), encoding="utf-8")
            args = ["--dataset", str(dataset), "--output", str(path / "run"), "--model", model,
                    "--prompt", "basic", "--think", "off", "--device", "cpu", "--startup", "warm"]
            benchmark.main(args)
            before = len(calls)
            self.assertEqual(calls[-1]["options"]["num_gpu"], 0)
            self.assertEqual(calls[-1]["think"], False)
            benchmark.main(args)
            self.assertEqual(len(calls), before)
            row, = [json.loads(line) for line in (path / "run" / "samples.jsonl").read_text().splitlines()]
            self.assertTrue(row["exact"])
            self.assertEqual(row["placement"], "cpu")
            self.assertEqual(row["tokens_per_second"], 40)
            dataset.write_text(json.dumps(case | {"consulta": "otra consulta"}), encoding="utf-8")
            stderr = StringIO()
            with redirect_stderr(stderr), self.assertRaises(SystemExit) as failure:
                benchmark.main(args)
            self.assertEqual(failure.exception.code, 2)
            self.assertIn("el manifiesto del directorio no coincide", stderr.getvalue())

    def test_cold_request_waits_for_confirmed_unload(self):
        case = supervised(42)["development"][0]
        model = benchmark.MODELS[0]
        placements = iter([[{"name": model}], [], [], [{"name": model, "size": 5, "size_vram": 5}]])

        def ollama(path, payload=None):
            if path == "/api/ps":
                return {"models": next(placements)}
            return {"response": json.dumps(case["esperado"])}

        row = benchmark._run(ollama, case, model, "cell", {}, "basic", False, False)
        self.assertTrue(row.get("exact"), row)
        self.assertEqual(row["placement"], "gpu")

    def test_semantic_invalid_and_transport_errors_are_scored_as_failures(self):
        case = supervised(42)["development"][0]
        gold = case["esperado"]
        valid_json = json.dumps(gold | {"plan": "valor no permitido"})
        malformed = benchmark.score("{", gold)
        invalid = benchmark.score(valid_json, gold)
        self.assertFalse(malformed["json_valid"])
        self.assertTrue(invalid["json_valid"])
        self.assertFalse(invalid["semantic_valid"])
        self.assertFalse(invalid["exact"])
        wrong = benchmark.score(json.dumps(gold | {"fecha": "2028-01-01"}), gold)
        self.assertIn("fecha", wrong["unexpected_nonnull"])
        good = benchmark.score(json.dumps(gold), gold)
        base = {"gold_intent": gold["intencion"], "category": case["category"], "wall_ms": 100}
        summary = benchmark.summarize([base | good, base | invalid, base | {"error": "TimeoutError"}])
        self.assertEqual(summary["exact_accuracy"], 1 / 3)
        self.assertEqual(summary["json_valid_rate"], 2 / 3)
        self.assertEqual(summary["intent"][gold["intencion"]]["recall"], 1 / 3)
        self.assertEqual(summary["intent"][gold["intencion"]]["accuracy"], 1 / 3)
