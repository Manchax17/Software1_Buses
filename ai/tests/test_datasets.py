import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from asistente.contrato import validate_intent


class DatasetTest(unittest.TestCase):
    def test_versioned_generation_and_disjoint_families(self):
        with TemporaryDirectory() as root:
            paths = [Path(root) / name for name in ("one", "two")]
            for path in paths:
                run = subprocess.run([sys.executable, "-m", "ai.datasets.generate", "--output", str(path), "--seed", "42"], capture_output=True, text=True)
                self.assertEqual((run.returncode, run.stderr), (0, ""), run.stdout)
            manifest = json.loads((paths[0] / "manifest.json").read_text())
            self.assertEqual(manifest["seed"], 42)
            self.assertEqual(manifest, json.loads(Path("ai/datasets/v1.json").read_text()))
            for item, digest in manifest["sha256"].items():
                raw = (paths[0] / item).read_bytes()
                self.assertEqual(raw, (paths[1] / item).read_bytes())
                self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)

            families, text, ids = set(), set(), set()
            for split, count in (("train", 5000), ("development", 200), ("validation", 200), ("test", 200)):
                entries = [json.loads(s) for s in (paths[0] / f"{split}.jsonl").read_text().splitlines()]
                self.assertEqual(len(entries), count)
                group = {row["family"] for row in entries}
                self.assertTrue(families.isdisjoint(group))
                families.update(group)
                self.assertEqual(len({row["category"] for row in entries}), 13)
                for row in entries:
                    validate_intent(row["esperado"])
                    key = tuple(" ".join(part.casefold().split()) for part in [*row["historial"], row["consulta"]])
                    self.assertNotIn(key, text)
                    self.assertNotIn(row["id"], ids)
                    text.add(key)
                    ids.add(row["id"])

    def test_operations_uphold_capacity_routes_and_departures(self):
        from ai.datasets.generate import operations

        data = operations(42)
        self.assertEqual(data, operations(42))
        self.assertNotEqual(data, operations(43))
        routes = {row["id_ruta"]: row for row in data["rutas"]}
        buses = {row["id_bus"]: row["capacidad"] for row in data["buses"]}
        self.assertTrue(data["viajes"])
        for trip in data["viajes"]:
            route = routes[trip["id_ruta"]]
            self.assertNotEqual(route["origen"], route["destino"])
            self.assertGreater(route["tarifa_base_cop"], 0)
            self.assertLess(trip["fecha_hora_salida"], trip["fecha_hora_llegada"])
            self.assertLessEqual(0, trip["sillas_disponibles"])
            self.assertLessEqual(trip["sillas_disponibles"], buses[trip["id_bus"]])
