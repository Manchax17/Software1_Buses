from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ai.datasets.generate_v2 import audit, generate, relative_day


class DatasetV2Test(unittest.TestCase):
    def test_calendar_rollovers(self):
        self.assertEqual(relative_day(date(2027, 12, 31), "mañana"), date(2028, 1, 1))
        self.assertEqual(relative_day(date(2028, 2, 28), "mañana"), date(2028, 2, 29))
        self.assertEqual(relative_day(date(2028, 2, 29), "mañana"), date(2028, 3, 1))
        saturday = date(2028, 12, 30)
        self.assertEqual(relative_day(saturday, "sábado siguiente"), saturday + timedelta(days=7))

    def test_versioned_command_is_reproducible_and_preserves_splits(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a", "b"):
                run = subprocess.run([sys.executable, "-m", "ai.datasets.generate_v2", "--seed", "42", "--output", str(root / name)], capture_output=True, text=True)
                self.assertEqual((run.returncode, run.stderr), (0, ""), run.stdout)
            expected = json.loads(Path("ai/datasets/v2.json").read_text())
            self.assertEqual(expected, json.loads((root / "a" / "manifest.json").read_text()))
            self.assertEqual(expected["counts"], {"train": 5600, "development": 200, "validation": 200, "test": 200})
            for name, digest in expected["sha256"].items():
                first = (root / "a" / name).read_bytes()
                self.assertEqual(first, (root / "b" / name).read_bytes())
                self.assertEqual(hashlib.sha256(first).hexdigest(), digest)

    def test_audit_rejects_leakage_and_label_corruption(self):
        data = generate(42)
        with self.assertRaisesRegex(ValueError, "duplicado"):
            audit(data | {"development": data["development"][:-1] + [data["train"][0]]}, seed=42)
        reversed_arrival = data["development"][0]["esperado"] | {"llegada_desde": "21:00", "llegada_hasta": "08:00"}
        corrupted = data["development"][0] | {"esperado": reversed_arrival}
        with self.assertRaisesRegex(ValueError, "Ventana invertida"):
            audit(data | {"development": [corrupted, *data["development"][1:]]}, seed=42)
        wrong = data["development"][0] | {"esperado": data["development"][0]["esperado"] | {"fecha": "2030-01-01"}}
        with self.assertRaisesRegex(ValueError, "Caso incoherente"):
            audit(data | {"development": [wrong, *data["development"][1:]]}, seed=42)
