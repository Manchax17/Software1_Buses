from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai.datasets.generate_v2 import _json, generate
from ai.training.pilot import budget, inputs


class PilotTest(unittest.TestCase):
    def test_only_frozen_train_and_validation_are_read(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            data = generate(42)
            for split in ("train", "validation"):
                (root / f"{split}.jsonl").write_text("".join(_json(row) + "\n" for row in data[split]), encoding="utf-8")
            (root / "test.jsonl").write_text("not JSON")
            train, validation, hashes = inputs(root, steps=2)
            self.assertEqual([row["id"] for row in train], ["train-00001", "train-00002"])
            self.assertEqual(len({row["category"] for row in validation}), 16)
            self.assertEqual(set(hashes), {"train", "validation"})
            (root / "validation.jsonl").write_bytes((root / "train.jsonl").read_bytes())
            with self.assertRaisesRegex(ValueError, "validation"):
                inputs(root, steps=2)

    def test_budget_stops_for_vram_temperature_or_deadline(self):
        with patch("ai.training.pilot.monotonic", return_value=10):
            for line, error in (("6141, 5900, 56.1", "VRAM"), ("6141, 900, 84.0", "Temperatura")):
                with self.subTest(line=line), patch("ai.training.pilot.check_output", return_value=line), self.assertRaisesRegex(ValueError, error):
                    budget(11)
            with self.assertRaisesRegex(ValueError, "Tiempo"):
                budget(10)
            with patch("ai.training.pilot.check_output", return_value="6141, 900, 56.1"):
                self.assertEqual(budget(11), {"gpu_total_mib": 6141, "gpu_used_mib": 900, "temperature_c": 56.1})
