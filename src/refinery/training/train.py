"""SageMaker script-mode entry point: QLoRA fine-tune of a Gemma model on one dataset version.

Runs inside the AWS PyTorch GPU training container, not in the refinery venv. Heavy libraries
(torch, transformers, peft) are imported inside functions so `parse_args` is testable anywhere.
Never import this module from Lambda code.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

try:  # local tests import it as a package; SageMaker runs it flat from the source dir
    from refinery.training import data
except ImportError:  # pragma: no cover
    import data  # type: ignore[no-redef]

CHECKPOINT_DIR = "/opt/ml/checkpoints"
LM_LINEARS = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
NON_TEXT_MARKERS = ("vision", "visual", "image", "audio", "multi_modal", "mm_")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="QLoRA fine-tune on a refinery dataset version")
    p.add_argument("--base_model", default="google/gemma-4-E4B-it")
    p.add_argument("--revision", default="main")
    p.add_argument("--task", default="issue-category")
    p.add_argument("--categories", default="", help="comma-separated category names")
    p.add_argument("--dataset_version", default="unknown")
    p.add_argument("--epochs", type=float, default=3)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--lora_r", type=int, default=16)
    p.add_argument("--lora_alpha", type=int, default=32)
    p.add_argument("--max_seq_len", type=int, default=2048)
    p.add_argument("--batch_size", type=int, default=4)
    p.add_argument("--grad_accum", type=int, default=4)
    p.add_argument("--eval_fraction", type=float, default=0.1)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max_eval", type=int, default=500)
    p.add_argument("--hf_token_env", default="HF_TOKEN")
    return p.parse_args(argv)


def emit(**metrics: float) -> None:
    """Metric lines for the SageMaker regex: name=value;"""
    for name, value in metrics.items():
        print(f"{name}={value};", flush=True)


def load_model(args: argparse.Namespace) -> tuple[Any, Any]:
    import torch
    from transformers import AutoModel, AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    token = os.environ.get(args.hf_token_env) or None
    tok = AutoTokenizer.from_pretrained(args.base_model, revision=args.revision, token=token)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    quant = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    classes = [AutoModelForCausalLM]
    try:
        from transformers import AutoModelForImageTextToText

        classes.append(AutoModelForImageTextToText)
    except ImportError:
        pass
    classes.append(AutoModel)
    last: Exception | None = None
    for cls in classes:
        try:
            model = cls.from_pretrained(
                args.base_model,
                revision=args.revision,
                token=token,
                quantization_config=quant,
                torch_dtype=torch.bfloat16,
                device_map={"": 0},
            )
            print(f"model_class={cls.__name__}", flush=True)
            return model, tok
        except Exception as exc:
            print(f"{cls.__name__} failed: {exc!r}", file=sys.stderr, flush=True)
            last = exc
    raise RuntimeError("no auto class could load the base model") from last


def find_lora_targets(model: Any) -> list[str]:
    """Names of attention/MLP linears, skipping any vision or audio tower."""
    names = [
        name
        for name, module in model.named_modules()
        if name.rsplit(".", 1)[-1] in LM_LINEARS
        and hasattr(module, "weight")
        and not any(m in name.lower() for m in NON_TEXT_MARKERS)
    ]
    if not names:
        raise RuntimeError("no LoRA target modules found in the language model")
    return names


def encode_example(tok: Any, example: dict[str, Any], max_len: int) -> dict[str, list[int]] | None:
    """Tokenize with the model's chat template; loss only on the assistant answer."""
    msgs = data.build_messages(example)
    prompt = tok.apply_chat_template(msgs[:1], tokenize=False, add_generation_prompt=True)
    full = tok.apply_chat_template(msgs, tokenize=False)
    if not full.startswith(prompt):  # template reshapes the prefix; train on the whole text
        prompt = ""
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"] if prompt else []
    f_ids = tok(full, add_special_tokens=False)["input_ids"]
    if len(f_ids) > max_len:
        return None
    labels = [-100] * len(p_ids) + f_ids[len(p_ids) :]
    return {"input_ids": f_ids, "attention_mask": [1] * len(f_ids), "labels": labels}


def build_train_dataset(tok: Any, examples: list[dict[str, Any]], max_len: int) -> list[dict]:
    rows = [encode_example(tok, e, max_len) for e in examples]
    kept = [r for r in rows if r is not None]
    print(f"train_rows_kept={len(kept)} dropped_too_long={len(rows) - len(kept)}", flush=True)
    return kept


def collate(tok: Any):
    import torch

    def fn(batch: list[dict]) -> dict[str, Any]:
        width = max(len(b["input_ids"]) for b in batch)
        pad = tok.pad_token_id

        def right(key: str, fill: int) -> Any:
            return torch.tensor([b[key] + [fill] * (width - len(b[key])) for b in batch])

        return {
            "input_ids": right("input_ids", pad),
            "attention_mask": right("attention_mask", 0),
            "labels": right("labels", -100),
        }

    return fn


def evaluate(
    model: Any, tok: Any, examples: list[dict], categories: list[str], bs: int = 8
) -> float:
    import torch

    model.eval()
    preds: list[str] = []
    for i in range(0, len(examples), bs):
        chunk = examples[i : i + bs]
        prompts = [
            tok.apply_chat_template(
                data.build_messages(e, include_target=False),
                tokenize=False,
                add_generation_prompt=True,
            )
            for e in chunk
        ]
        enc = tok(prompts, return_tensors="pt", padding=True, add_special_tokens=False)
        enc = {k: v.to(model.device) for k, v in enc.items()}
        with torch.no_grad():
            out = model.generate(**enc, max_new_tokens=8, do_sample=False)
        texts = tok.batch_decode(out[:, enc["input_ids"].shape[1] :], skip_special_tokens=True)
        preds.extend(data.normalize_label(t, categories) for t in texts)
    return data.exact_match_accuracy(preds, [e["label"] for e in examples])


def latest_checkpoint(directory: str) -> str | None:
    found = sorted(Path(directory).glob("checkpoint-*"), key=lambda p: int(p.name.split("-")[-1]))
    return str(found[-1]) if found else None


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    t0 = time.time()
    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import Trainer, TrainingArguments, set_seed

    set_seed(args.seed)
    model_dir = Path(os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    train_dir = os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train")
    eval_dir = os.environ.get("SM_CHANNEL_EVAL")
    model_dir.mkdir(parents=True, exist_ok=True)

    train_records = data.load_records(train_dir)
    categories = [c.strip() for c in args.categories.split(",") if c.strip()]
    if not categories:
        labels = {(r.get("metadata") or {}).get("label") for r in train_records}
        categories = sorted(str(x) for x in labels if x)
    examples = data.build_examples(train_records, categories)
    if eval_dir and Path(eval_dir).exists() and any(Path(eval_dir).rglob("*.jsonl*")):
        train_ex = examples
        eval_ex = data.build_examples(data.load_records(eval_dir), categories)
    else:
        train_ex, eval_ex = data.split_examples(examples, args.eval_fraction, args.seed)
    eval_ex = eval_ex[: args.max_eval]
    if not train_ex or not eval_ex:
        raise SystemExit(f"need train and eval examples, got {len(train_ex)} and {len(eval_ex)}")
    emit(train_records=len(train_ex), eval_records=len(eval_ex))

    model, tok = load_model(args)
    base_acc = evaluate(model, tok, eval_ex, categories)
    emit(base_accuracy=base_acc)

    model = prepare_model_for_kbit_training(model)
    lora = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=0.05,
        target_modules=find_lora_targets(model),
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    ckpt = CHECKPOINT_DIR if Path(CHECKPOINT_DIR).exists() else str(model_dir / "checkpoints")
    trainer = Trainer(
        model=model,
        args=TrainingArguments(
            output_dir=ckpt,
            num_train_epochs=args.epochs,
            learning_rate=args.lr,
            per_device_train_batch_size=args.batch_size,
            gradient_accumulation_steps=args.grad_accum,
            bf16=True,
            logging_steps=10,
            save_strategy="steps",
            save_steps=50,
            save_total_limit=2,
            seed=args.seed,
            report_to="none",
            remove_unused_columns=False,
            gradient_checkpointing=True,
            lr_scheduler_type="cosine",
            warmup_ratio=0.03,
        ),
        train_dataset=build_train_dataset(tok, train_ex, args.max_seq_len),
        data_collator=collate(tok),
    )
    trainer.train(resume_from_checkpoint=latest_checkpoint(ckpt))
    for row in trainer.state.log_history:
        if "loss" in row:
            emit(train_loss=row["loss"])

    tuned_acc = evaluate(model, tok, eval_ex, categories)
    emit(tuned_accuracy=tuned_acc, delta=tuned_acc - base_acc)

    model.save_pretrained(str(model_dir / "adapter"), safe_serialization=True)
    tok.save_pretrained(str(model_dir / "adapter"))
    report = {
        "base_model": args.base_model,
        "revision": args.revision,
        "task": args.task,
        "eval_records": len(eval_ex),
        "base_accuracy": base_acc,
        "tuned_accuracy": tuned_acc,
        "delta": tuned_acc - base_acc,
        "seed": args.seed,
        "categories": categories,
        "train_records": len(train_ex),
        "seconds": round(time.time() - t0, 1),
    }
    (model_dir / "evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (model_dir / "model_card.md").write_text(
        f"# LoRA adapter: {args.task}\n\n"
        f"- Dataset version: {args.dataset_version}\n"
        f"- Base model: {args.base_model} at revision {args.revision}\n"
        f"- Method: QLoRA (r={args.lora_r}, alpha={args.lora_alpha}), seed {args.seed}\n"
        f"- Held-out accuracy: base {base_acc:.4f}, tuned {tuned_acc:.4f} "
        f"on {len(eval_ex)} records\n",
        encoding="utf-8",
    )
    torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
