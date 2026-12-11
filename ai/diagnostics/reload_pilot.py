"""Run from the training worktree's CUDA container, on snapshots and validation only."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from time import monotonic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True, help="Mount only train, development and validation files")
    args = parser.parse_args()
    import torch
    from peft import PeftModel, get_peft_model_state_dict, prepare_model_for_kbit_training
    from safetensors.torch import load_file
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from ai.training.pilot import MAX_LENGTH, PROMPT, REFERENCE, budget, encode
    from ai.training.smoke import digest

    deadline = monotonic() + 10 * 60
    manifest = json.loads((args.run / "manifest.json").read_bytes())
    profile = manifest["precision"]
    for file, expected in manifest["weights_sha256"].items():
        if digest(args.snapshot / file) != expected:
            raise ValueError(f"Unexpected base snapshot: {file}")
    checkpoint = args.run / f"checkpoint-{manifest['steps']:03d}"
    weights = checkpoint / "adapter_model.safetensors"
    recorded = json.loads((checkpoint / "metrics.json").read_bytes())
    if digest(weights) != recorded["adapter_sha256"]:
        raise ValueError("Adapter does not match the frozen digest")
    safe = {"local_files_only": True, "trust_remote_code": False}
    tokenizer = AutoTokenizer.from_pretrained(args.snapshot, **safe)
    groups = {}
    probe = None
    expected_hashes = json.loads(REFERENCE.read_bytes())["sha256"]
    for split in ("train", "development", "validation"):
        path = args.data / f"{split}.jsonl"
        if digest(path) != expected_hashes[path.name]:
            raise ValueError(f"Changed input: {split}")
        lengths, overflow, prompt_lengths, answer_lengths = [], [], [], []
        for line in path.read_bytes().splitlines():
            row = json.loads(line)
            text = json.dumps({key: row[key] for key in ("fecha_referencia", "historial", "consulta")}, ensure_ascii=False)
            prefix = tokenizer.apply_chat_template([{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
                                                  tokenize=True, return_dict=False, add_generation_prompt=True, enable_thinking=False)
            answer = tokenizer.encode(json.dumps(row["esperado"], ensure_ascii=False, separators=(",", ":")), add_special_tokens=False)
            answer.append(tokenizer.eos_token_id)
            length = len(prefix) + len(answer)
            lengths.append(length)
            prompt_lengths.append(len(prefix))
            answer_lengths.append(len(answer))
            if length > MAX_LENGTH:
                overflow.append(row["id"])
            if split == "validation" and probe is None:
                if (prefix, answer) != encode(tokenizer, row):
                    raise ValueError("Diagnostic tokenization differs from pilot encoding")
                probe = prefix, answer, row["id"]
        groups[split] = {"n": len(lengths), "min": min(lengths), "p50": median(lengths), "max": max(lengths),
                         "over_512_ids": overflow, "max_prompt": max(prompt_lengths), "max_answer": max(answer_lengths)}

    actual_gpu_before = budget(deadline)
    nf4 = profile == "nf4-bf16-double-quant"
    config = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                                bnb_4bit_use_double_quant=True) if nf4 else None
    base = AutoModelForCausalLM.from_pretrained(args.snapshot, **safe, use_safetensors=True, dtype=torch.bfloat16,
                                              device_map={"": 0}, quantization_config=config)
    if nf4:
        base = prepare_model_for_kbit_training(base, use_gradient_checkpointing=True)
    model = PeftModel.from_pretrained(base, checkpoint, is_trainable=False, local_files_only=True).eval()
    actual_weights = get_peft_model_state_dict(model)
    expected_weights = load_file(weights)
    if actual_weights.keys() != expected_weights.keys() or not all(torch.equal(v.cpu(), expected_weights[k]) for k, v in actual_weights.items()):
        raise ValueError("Loaded tensors differ from safetensors")
    prefix, answer, probe_id = probe
    labels = [-100] * len(prefix) + answer
    input_ids = torch.tensor([prefix + answer], device="cuda")
    label_tensor = torch.tensor([labels], device="cuda")
    options = {"input_ids": input_ids, "attention_mask": torch.ones_like(input_ids), "labels": label_tensor, "use_cache": False}
    with torch.inference_mode():
        with model.disable_adapter():
            baseline = model(**options)
        adapted = model(**options)
        delta = (adapted.logits[0, -2].float() - baseline.logits[0, -2].float()).abs().max().item()
        shifted_logits = adapted.logits[:, :-1, :].reshape(-1, adapted.logits.shape[-1]).float()
        shifted_labels = label_tensor[:, 1:].reshape(-1)
        manual = torch.nn.functional.cross_entropy(shifted_logits, shifted_labels, ignore_index=-100)
        if not delta > 0 or not torch.isclose(adapted.loss.float(), manual, atol=.002):
            raise ValueError("Adapter activation or completion-only loss check failed")
    proof = {"model": manifest["model"], "precision": profile, "adapter_sha256": digest(weights),
             "tensor_count": len(expected_weights), "probe_id": probe_id, "ignored_prefix_tokens": len(prefix),
             "supervised_tokens": len(answer), "max_logit_delta": delta, "manual_loss": manual.item(),
             "model_loss": adapted.loss.item(), "lengths": groups, "gpu_before": actual_gpu_before, "gpu_after": budget(deadline),
             "template_sha256": sha256(tokenizer.chat_template.encode()).hexdigest(),
             "prefix_suffix": tokenizer.decode(prefix[-14:], skip_special_tokens=False)}
    print(json.dumps(proof, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
