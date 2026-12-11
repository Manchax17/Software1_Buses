"""Piloto Qwen3 acotado: sólo train/validation v2, CUDA y snapshots locales."""

import argparse
from importlib.metadata import version
import json
from math import isfinite
from pathlib import Path
import re
from subprocess import SubprocessError, check_output
from tempfile import TemporaryDirectory
from time import monotonic

from ai.benchmark_v2 import REFERENCE, score_v2, summarize_v2
from ai.training.smoke import MAX_LENGTH, SEED, digest
from asistente.contrato_v2 import load_schema

PROFILES = {"lora-06": ("Qwen/Qwen3-0.6B", 1024, 8), "qlora-06": ("Qwen/Qwen3-0.6B", 1024, 8),
            "qlora-17": ("Qwen/Qwen3-1.7B", 2048, 2)}
ADAPTER = {"r": 8, "lora_alpha": 16, "target_modules": ["q_proj", "v_proj"]}
LR = .0002
WALL_LIMIT = 10 * 60
VRAM_LIMIT = 5900
TEMP_LIMIT = 84.0
VAL_ROWS = 16
PROMPT = (
    "Extrae un objeto JSON de la última consulta de buses. Usa el historial sólo para referencias vigentes. "
    "fecha es de salida (YYYY-MM-DD) y fecha_referencia es hoy en Bogotá. desde/hasta limitan la salida; "
    "llegada_desde/llegada_hasta limitan la llegada (HH:MM). Tarifa máxima por silla. "
    "No inventes datos: campos no solicitados en null; faltantes=[] salvo aclaracion. "
    "Si falta un dato necesario, usa aclaracion y conserva lo conocido. Compras, cancelaciones ejecutables "
    "y temas ajenos: fuera_de_dominio. No ejecutes acciones ni respondas fuera del JSON."
)


def inputs(root: Path, steps: int):
    expected = json.loads(REFERENCE.read_bytes())["sha256"]
    rows, hashes = {}, {}
    for split, count in (("train", steps), ("validation", VAL_ROWS)):
        path = root / f"{split}.jsonl"
        hashes[split] = digest(path)
        if hashes[split] != expected[path.name]:
            raise ValueError(f"El conjunto {split} no coincide con v2")
        with path.open(encoding="utf-8") as lines:
            rows[split] = [json.loads(line) for _, line in zip(range(count), lines)]
    return rows["train"], rows["validation"], hashes


def budget(deadline: float) -> dict:
    if monotonic() >= deadline:
        raise ValueError("Tiempo máximo del piloto alcanzado")
    sample = check_output(["nvidia-smi", "-i", "0", "--query-gpu=memory.total,memory.used,temperature.gpu",
                           "--format=csv,noheader,nounits"], text=True, timeout=3).strip()
    total, used, temp = map(float, sample.split(","))
    if not all(map(isfinite, (total, used, temp))):
        raise ValueError("Medición de GPU no finita")
    if used >= min(VRAM_LIMIT, total - 150):
        raise ValueError(f"Límite de VRAM alcanzado: {used:g}/{total:g} MiB")
    if temp >= TEMP_LIMIT:
        raise ValueError(f"Temperatura límite alcanzada: {temp:g} °C")
    return {"gpu_total_mib": int(total), "gpu_used_mib": int(used), "temperature_c": temp}


def encode(tokenizer, row):
    inputs = json.dumps({key: row[key] for key in ("fecha_referencia", "historial", "consulta")}, ensure_ascii=False)
    prefix = tokenizer.apply_chat_template([{"role": "system", "content": PROMPT}, {"role": "user", "content": inputs}],
                                          tokenize=True, return_dict=False, add_generation_prompt=True, enable_thinking=False)
    answer = tokenizer.encode(json.dumps(row["esperado"], ensure_ascii=False, separators=(",", ":")), add_special_tokens=False)
    answer.append(tokenizer.eos_token_id)
    if len(prefix) + len(answer) > MAX_LENGTH:
        raise ValueError(f"Ejemplo excede {MAX_LENGTH} tokens: {row['id']}")
    return prefix, answer


def run(args, train, validation, hashes):
    deadline = monotonic() + WALL_LIMIT
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    if torch.cuda.device_count() != 1 or not torch.cuda.is_bf16_supported():
        raise ValueError("Se necesita una sola GPU CUDA con soporte bfloat16")
    initial_gpu = budget(deadline)
    model_name, width, _ = PROFILES[args.profile]
    model_dir = args.model_dir.resolve()
    weights = sorted(model_dir.glob("*.safetensors"))
    if not weights or args.output.resolve().is_relative_to(model_dir):
        raise ValueError("Snapshot local en safetensors y salida separada requeridos")
    safe = {"local_files_only": True, "trust_remote_code": False}
    config = AutoConfig.from_pretrained(model_dir, **safe)
    if (config.model_type, config.hidden_size, config.num_hidden_layers) != ("qwen3", width, 28):
        raise ValueError("El snapshot no corresponde al Qwen3 elegido")
    tokenizer = AutoTokenizer.from_pretrained(model_dir, **safe)
    encoded_train = [encode(tokenizer, row) for row in train]
    encoded_val = [encode(tokenizer, row) for row in validation]
    nf4 = args.profile.startswith("qlora")
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                               bnb_4bit_use_double_quant=True) if nf4 else None
    manifest = {"model": model_name, "revision": args.revision, "commit": args.commit, "dataset": "v2", "input_sha256": hashes,
                "weights_sha256": {path.name: digest(path) for path in sorted(model_dir.glob("*.json")) + weights},
                "dependencies": {name: version(name) for name in ("torch", "transformers", "peft", "bitsandbytes")},
                "seed": SEED, "steps": args.steps, "context": MAX_LENGTH, "learning_rate": LR, "batch_size": 1,
                "adapter": ADAPTER, "precision": "nf4-bf16-double-quant" if nf4 else "bf16",
                "validation_ids": [row["id"] for row in validation], "prompt": PROMPT,
                "limits": {"wall_s": WALL_LIMIT, "vram_mib": VRAM_LIMIT, "temperature_c": TEMP_LIMIT}, "initial_gpu": initial_gpu}
    args.output.mkdir(parents=True)
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    torch.manual_seed(SEED)
    torch.cuda.reset_peak_memory_stats()
    base = AutoModelForCausalLM.from_pretrained(model_dir, **safe, device_map={"": 0}, use_safetensors=True,
                                              dtype=torch.bfloat16, quantization_config=quant)
    budget(deadline)
    if nf4:
        base = prepare_model_for_kbit_training(base, use_gradient_checkpointing=True)
    base.config.use_cache = False
    model = get_peft_model(base, LoraConfig(task_type="CAUSAL_LM", **ADAPTER))
    trainable = [param for param in model.parameters() if param.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=LR)
    parameters = sum(param.numel() for param in trainable)
    fields = load_schema()["required"]

    def measure():
        return budget(deadline) | {"allocated_mib": torch.cuda.memory_allocated() / 2**20,
                                   "reserved_mib": torch.cuda.memory_reserved() / 2**20,
                                   "peak_allocated_mib": torch.cuda.max_memory_allocated() / 2**20,
                                   "peak_reserved_mib": torch.cuda.max_memory_reserved() / 2**20}

    def tensor(tokens):
        return torch.tensor([tokens], device="cuda")

    def completion_loss(prefix, answer):
        return model(input_ids=tensor(prefix + answer), labels=tensor([-100] * len(prefix) + answer)).loss

    @torch.no_grad()
    def evaluate(label):
        model.eval()
        samples, losses, gpu = [], [], []
        for row, (prefix, answer) in zip(validation, encoded_val, strict=True):
            budget(deadline)
            loss = completion_loss(prefix, answer).item()
            if not isfinite(loss):
                raise ValueError(f"Pérdida de validación no finita: {row['id']}")
            losses.append(loss)
            start = monotonic()
            output = model.generate(input_ids=tensor(prefix), do_sample=False, max_new_tokens=min(160, MAX_LENGTH - len(prefix)),
                                    pad_token_id=tokenizer.eos_token_id)
            text = tokenizer.decode(output[0][len(prefix):], skip_special_tokens=True)
            gold = row["esperado"]
            samples.append(score_v2(text, gold) | {"id": row["id"], "category": row["category"], "response": text,
                           "loss": loss, "wall_ms": (monotonic() - start) * 1000, "gold_intent": gold["intencion"],
                           "loss_sequence_tokens": len(prefix) + len(answer), "generated_tokens": len(output[0]) - len(prefix),
                           "nonnull_gold": [key for key in fields if gold[key] is not None]})
            gpu.append(measure())
        result = {"validation_loss": sum(losses) / len(losses), "samples": samples, "summary": summarize_v2(samples),
                  "gpu_samples": gpu, "trainable_parameters": parameters}
        (args.output / f"{label}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({"phase": label, "loss": result["validation_loss"], "exact": result["summary"]["exact_accuracy"],
                          "parameters": parameters, **measure()}), flush=True)

    with model.disable_adapter():
        evaluate("before")
    model.train()
    for step, (prefix, answer) in enumerate(encoded_train, 1):
        budget(deadline)
        start = monotonic()
        optimizer.zero_grad(set_to_none=True)
        loss = completion_loss(prefix, answer)
        value = loss.detach().item()
        if not isfinite(value):
            raise ValueError(f"Pérdida no finita en el paso {step}")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(trainable, 1.0, error_if_nonfinite=True)
        optimizer.step()
        torch.cuda.synchronize()
        metrics = {"step": step, "loss": value, "step_seconds": monotonic() - start, "trainable_parameters": parameters,
                   "sequence_tokens": len(prefix) + len(answer), "effective_batch_size": 1, **measure()}
        target = args.output / f"checkpoint-{step:03d}"
        with TemporaryDirectory(dir=args.output, prefix=".staging-") as temp:
            stage = Path(temp) / "checkpoint"
            model.save_pretrained(stage, safe_serialization=True)
            torch.save({"optimizer": optimizer.state_dict(), "cpu_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state()},
                       stage / "training.pt")
            metrics["adapter_sha256"] = digest(stage / "adapter_model.safetensors")
            (stage / "metrics.json").write_text(json.dumps(metrics) + "\n")
            stage.rename(target)
        print(json.dumps(metrics), flush=True)
    evaluate("after")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, required=True, help="LoRA 0.6B, QLoRA 0.6B o QLoRA 1.7B")
    parser.add_argument("--steps", type=int, required=True, help="Máximo 8 pasos para 0.6B y 2 para 1.7B")
    parser.add_argument("--data", type=Path, required=True, help="Raíz de corpus v2; sólo se abre train y validation")
    parser.add_argument("--model-dir", type=Path, required=True, help="Snapshot local, sin código remoto")
    parser.add_argument("--revision", required=True, help="SHA completo de Hugging Face")
    parser.add_argument("--commit", required=True, help="SHA completo de esta versión del código")
    parser.add_argument("--output", type=Path, required=True, help="Corrida nueva dentro del laboratorio ignorado")
    args = parser.parse_args()
    if not 1 <= args.steps <= PROFILES[args.profile][2]:
        parser.error("Pasos fuera del presupuesto")
    if any(not re.fullmatch(r"[a-f0-9]{40}", value) for value in (args.revision, args.commit)):
        parser.error("La revisión y el commit deben ser SHA completos")
    if args.output.exists():
        parser.error("La salida de la corrida ya existe")
    try:
        run(args, *inputs(args.data, args.steps))
    except (ImportError, OSError, RuntimeError, ValueError, SubprocessError) as error:
        parser.exit(2, f"Piloto detenido: {error}\n")


if __name__ == "__main__":
    main()
