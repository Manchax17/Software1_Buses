"""Smoke de LoRA para Qwen3-0.6B local: hasta ocho pasos, sin red ni holdout."""

import argparse
from hashlib import file_digest
from importlib.metadata import version
import json
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from ai.benchmark import PROMPTS
from asistente.contrato import validate_intent

TRAIN_SPEC = Path(__file__).resolve().parents[1] / "datasets" / "v1.json"
EXAMPLES = 16
MAX_LENGTH = 512
SEED = 42


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load_examples(path: Path) -> tuple[str, list[dict]]:
    reference = json.loads(TRAIN_SPEC.read_text())["sha256"]["train.jsonl"]
    if path.name != "train.jsonl" or digest(path) != reference:
        raise ValueError("Este smoke acepta sólo train.jsonl de v1 con huella verificada")
    rows = []
    with path.open(encoding="utf-8") as lines:
        for _, line in zip(range(EXAMPLES), lines):
            row = json.loads(line)
            validate_intent(row["esperado"])
            rows.append(row)
    return reference, rows


def encode_example(tokenizer, row: dict, max_length: int) -> tuple[list[int], list[int]]:
    messages = [
        {"role": "system", "content": PROMPTS["optimized"]},
        {"role": "user", "content": json.dumps({k: row[k] for k in ("fecha_referencia", "historial", "consulta")}, ensure_ascii=False)},
    ]
    prefix = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=False,
                                           add_generation_prompt=True, enable_thinking=False)
    answer = tokenizer.encode(json.dumps(row["esperado"], ensure_ascii=False, separators=(",", ":")), add_special_tokens=False)
    answer.append(tokenizer.eos_token_id)
    if len(prefix) + len(answer) > max_length:
        raise ValueError("Ejemplo excede el contexto del smoke; no se recorta la etiqueta")
    return prefix + answer, [-100] * len(prefix) + answer


def _train(args, rows, train_sha: str) -> None:
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise ValueError("El smoke requiere CUDA con bfloat16; no se cambia automáticamente a CPU")
    model_dir, output = args.model_dir.resolve(), args.output.resolve()
    weights = sorted(model_dir.glob("*.safetensors"))
    if not weights or model_dir == output or model_dir in output.parents:
        raise ValueError("Se necesita un snapshot local con safetensors y salida fuera de ese directorio")
    config = AutoConfig.from_pretrained(model_dir, local_files_only=True, trust_remote_code=False)
    if (config.model_type, config.hidden_size, config.num_hidden_layers) != ("qwen3", 1024, 28):
        raise ValueError("El smoke está acotado a Qwen3-0.6B")
    manifest = {
        "train_sha256": train_sha,
        "snapshot_sha256": {path.name: digest(path) for path in sorted(model_dir.glob("*.json")) + weights},
        "smoke_sha256": digest(Path(__file__)), "benchmark_prompt_sha256": digest(Path(__file__).parents[1] / "benchmark.py"),
        "versions": {package: version(package) for package in ("torch", "transformers", "peft")},
        "seed": SEED, "examples": len(rows), "max_length": MAX_LENGTH, "learning_rate": 0.0002,
        "adapter": {"r": 8, "lora_alpha": 16, "target_modules": ["q_proj", "v_proj"]},
    }
    manifest_path = output / "manifest.json"
    if args.resume:
        if not manifest_path.is_file() or json.loads(manifest_path.read_text()) != manifest:
            raise ValueError("La corrida no coincide con el manifiesto del checkpoint")
        checkpoints = sorted(output.glob("checkpoint-[0-9][0-9][0-9]"))
        if not checkpoints:
            raise ValueError("No hay checkpoint completo para reanudar")
        checkpoint = checkpoints[-1]
        previous_step = int(checkpoint.name.rsplit("-", 1)[1])
        if previous_step >= args.steps:
            raise ValueError("--steps debe superar el paso guardado")
    elif output.exists():
        raise ValueError("La salida ya existe; usá un directorio nuevo o reanudá explícitamente")
    else:
        checkpoint, previous_step = None, 0

    torch.manual_seed(SEED)
    torch.cuda.reset_peak_memory_stats()
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True, trust_remote_code=False)
    examples = [encode_example(tokenizer, row, MAX_LENGTH) for row in rows]
    base = AutoModelForCausalLM.from_pretrained(model_dir, local_files_only=True, trust_remote_code=False,
                                              use_safetensors=True, dtype=torch.bfloat16).to("cuda")
    base.config.use_cache = False
    model = (get_peft_model(base, LoraConfig(task_type="CAUSAL_LM", **manifest["adapter"])) if checkpoint is None
             else PeftModel.from_pretrained(base, checkpoint, is_trainable=True, local_files_only=True))
    model.train()
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=manifest["learning_rate"])
    if checkpoint is not None:
        saved = torch.load(checkpoint / "training.pt", map_location="cpu", weights_only=True)
        optimizer.load_state_dict(saved["optimizer"])
        torch.set_rng_state(saved["cpu_rng"])
        torch.cuda.set_rng_state(saved["cuda_rng"])
    else:
        output.mkdir(parents=True)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    for step in range(previous_step + 1, args.steps + 1):
        ids, labels = examples[step - 1]
        tokens = torch.tensor([ids], device="cuda")
        target = torch.tensor([labels], device="cuda")
        optimizer.zero_grad(set_to_none=True)
        loss = model(input_ids=tokens, labels=target).loss
        value = loss.detach().item()
        if not isfinite(value):
            raise ValueError(f"Pérdida no finita en el paso {step}")
        loss.backward()
        optimizer.step()
        record = {"step": step, "loss": value, "tokens": len(ids),
                  "vram_peak_allocated_mib": torch.cuda.max_memory_allocated() / 2**20,
                  "vram_peak_reserved_mib": torch.cuda.max_memory_reserved() / 2**20}
        with TemporaryDirectory(prefix=".staging-", dir=output) as folder:
            stage = Path(folder) / "checkpoint"
            model.save_pretrained(stage, safe_serialization=True)
            torch.save({"optimizer": optimizer.state_dict(), "cpu_rng": torch.get_rng_state(),
                        "cuda_rng": torch.cuda.get_rng_state()}, stage / "training.pt")
            (stage / "metrics.json").write_text(json.dumps(record) + "\n")
            stage.rename(output / f"checkpoint-{step:03d}")
        print(json.dumps(record), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True, help="train.jsonl generado con la versión v1")
    parser.add_argument("--model-dir", type=Path, help="Snapshot local de Qwen3-0.6B en safetensors")
    parser.add_argument("--output", type=Path, help="Directorio de checkpoints nuevo o explícitamente reanudado")
    parser.add_argument("--steps", type=int, choices=range(1, 9), default=2, help="Paso total objetivo del smoke (máximo ocho)")
    parser.add_argument("--resume", action="store_true", help="Reanudar desde el último checkpoint completo y compatible")
    parser.add_argument("--plan", action="store_true", help="Verificar las huellas y mostrar el plan sin importar librerías de ML")
    args = parser.parse_args()
    try:
        sha, rows = load_examples(args.train)
        if args.plan:
            print(json.dumps({"model": "Qwen/Qwen3-0.6B", "examples": len(rows), "steps": args.steps, "max_length": MAX_LENGTH,
                              "train_sha256": sha, "seed": SEED}))
        else:
            if args.model_dir is None or args.output is None:
                parser.error("el smoke requiere --model-dir y --output")
            _train(args, rows, sha)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        parser.exit(2, f"Smoke detenido: {error}\n")


if __name__ == "__main__":
    main()
