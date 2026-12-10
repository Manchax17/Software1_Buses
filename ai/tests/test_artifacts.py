from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class ArtifactLabTest(unittest.TestCase):
    def test_verified_copy_is_idempotent_by_refusing_overwrite(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            checkpoint = source / "checkpoint-001"
            checkpoint.mkdir(parents=True)
            contents = b"test-adapter"
            (checkpoint / "adapter_model.safetensors").write_bytes(contents)
            for name in ("adapter_config.json", "metrics.json", "training.pt"):
                (checkpoint / name).write_text("{}")
            provenance = {"train_sha256": "versioned", "versions": {"torch": "test"}}
            (source / "manifest.json").write_text(json.dumps(provenance))
            report = root / "report.json"
            evidence = {"model": "Qwen/Qwen3-0.6B", "revision": "f" * 40,
                        "manifest": provenance, "observations": [{"step": 1, "loss": 0.5, "adapter_sha256": sha256(contents).hexdigest()}]}
            report.write_text(json.dumps(evidence))
            lock = root / "uv.lock"
            lock.write_text("version = 1\n")
            lab = root / "lab"
            args = [sys.executable, "-m", "ai.artifacts", "--source", str(source), "--report", str(report),
                    "--lock", str(lock), "--lab", str(lab), "--name", "smoke", "--dataset", "v1", "--commit", "a" * 40]
            ok = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, str(lab / "smoke" / "manifest.json") + "\n", ""))
            manifest = json.loads((lab / "smoke" / "manifest.json").read_text())
            self.assertEqual((manifest["dataset_version"], manifest["commit"], manifest["revision"]), ("v1", "a" * 40, "f" * 40))
            self.assertEqual(manifest["results"], evidence["observations"])
            key = "checkpoint-001/adapter_model.safetensors"
            self.assertEqual(manifest["files"][key], sha256(contents).hexdigest())
            self.assertEqual((lab / "smoke" / key).read_bytes(), contents)
            rejected = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual((rejected.returncode, rejected.stdout), (2, ""))
            self.assertIn("El destino ya existe", rejected.stderr)
            (checkpoint / "adapter_model.safetensors").write_bytes(b"changed")
            args[args.index("smoke")] = "corrupt"
            refused = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual((refused.returncode, refused.stdout), (2, ""))
            self.assertIn("Huella de adaptador distinta", refused.stderr)
            self.assertFalse((lab / "corrupt").exists())
            self.assertEqual((lab / "smoke" / key).read_bytes(), contents)
