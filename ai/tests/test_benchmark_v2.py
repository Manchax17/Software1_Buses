import json
import unittest

from ai.benchmark_v2 import main, score_v2, summarize_v2
from ai.tests.test_contract_v2 import TRIP


class BenchmarkV2Test(unittest.TestCase):
    def test_score_distinguishes_shape_constraints_and_wrong_extraction(self):
        for text, expected in (
            ("not JSON", "representation_json"),
            (json.dumps(TRIP | {"llegada_hasta": "25:00"}), "representation_schema"),
            (json.dumps(TRIP | {"llegada_hasta": "08:00"}), "semantic_contract"),
            (json.dumps(TRIP | {"llegada_hasta": "15:00"}), "semantic_extraction"),
        ):
            with self.subTest(expected=expected):
                result = score_v2(text, TRIP)
                self.assertFalse(result["exact"])
                self.assertEqual(result["error"], expected)
        self.assertTrue(score_v2(json.dumps(TRIP), TRIP)["exact"])

    def test_category_and_applicable_field_metrics_count_failures(self):
        common = {"category": "ventanas", "gold_intent": TRIP["intencion"], "nonnull_gold": ["llegada_hasta"]}
        samples = [common | score_v2(json.dumps(TRIP), TRIP) | {"wall_ms": 100},
                   common | score_v2("not JSON", TRIP) | {"wall_ms": 200}]
        group = summarize_v2(samples)["categories"]["ventanas"]
        self.assertEqual(group["exact_accuracy"], 0.5)
        self.assertEqual(group["field_accuracy"]["llegada_hasta"], 0.5)
        self.assertEqual(group["where_gold_nonnull"]["llegada_hasta"], {"support": 2, "accuracy": 0.5})
        self.assertAlmostEqual(group["intent"][TRIP["intencion"]]["f1"], 2 / 3)
        self.assertEqual(group["wall_ms"]["p95"], 200)

    def test_v2_rejects_non_development_data_before_touching_ollama_or_output(self):
        from contextlib import redirect_stderr
        import io
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            dataset, out = Path(tmp) / "test.jsonl", Path(tmp) / "out"
            dataset.write_text(json.dumps({"id": "test-00001", "esperado": TRIP}))
            error = io.StringIO()
            with patch("ai.benchmark_v2.ollama") as ollama, redirect_stderr(error), self.assertRaises(SystemExit) as rejected:
                main(["--device", "auto", "--dataset", str(dataset), "--output", str(out)])
            self.assertEqual(rejected.exception.code, 2)
            self.assertIn("sólo admite el desarrollo v2 versionado", error.getvalue())
            ollama.assert_not_called()
            self.assertFalse(out.exists())
