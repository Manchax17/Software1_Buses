import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai.training.smoke import encode_example


class TrainingSmokeTest(TestCase):
    def test_plan_uses_versioned_train_and_cannot_read_holdout_or_exceed_smoke_budget(self):
        with TemporaryDirectory() as folder:
            data = Path(folder) / "v1"
            subprocess.run([sys.executable, "-m", "ai.datasets.generate", "--seed", "42", "--output", str(data)],
                           check=True, capture_output=True, text=True)
            cli = [sys.executable, "-m", "ai.training.smoke", "--plan"]
            result = subprocess.run(cli + ["--train", str(data / "train.jsonl")], capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
            plan = json.loads(result.stdout)
            self.assertEqual((plan["examples"], plan["steps"], plan["max_length"]), (16, 2, 512))
            self.assertFalse((data / "run").exists())
            for train, flags, error in [
                ("test.jsonl", [], "sólo train.jsonl de v1"),
                ("train.jsonl", ["--steps", "9"], "invalid choice"),
            ]:
                fail = subprocess.run(cli + ["--train", str(data / train), *flags], capture_output=True, text=True)
                self.assertEqual((fail.returncode, fail.stdout), (2, ""))
                self.assertIn(error, fail.stderr)

    def test_completion_only_learning_and_context_budget(self):
        class Tokenizer:
            eos_token_id = 99

            def apply_chat_template(self, turns, **kwargs):
                self.turns, self.settings = turns, kwargs
                return [1, 2, 3]

            def encode(self, target, add_special_tokens):
                self.target = json.loads(target)
                return [4, 5]

        tok = Tokenizer()
        item = {"consulta": "Viajes a Cúcuta", "historial": [], "fecha_referencia": "2027-01-12",
                "esperado": {"destino": "Cúcuta"}}
        ids, labels = encode_example(tok, item, 6)
        self.assertEqual(ids, [1, 2, 3, 4, 5, 99])
        self.assertEqual(labels, [-100, -100, -100, 4, 5, 99])
        self.assertEqual(tok.target, item["esperado"])
        self.assertFalse(tok.settings["enable_thinking"])
        self.assertNotIn("esperado", json.loads(tok.turns[-1]["content"]))
        with self.assertRaisesRegex(ValueError, "contexto"):
            encode_example(tok, item, 5)
