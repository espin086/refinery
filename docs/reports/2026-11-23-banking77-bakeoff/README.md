# Banking77 labeling bake-off, 2026-11-23: raw results

Every number in [ADR 0025](../../../context-lake/decisions/0025-train-on-business-data-labeler-first.md)'s "Early local measurements" and in the [bake-off research note](../../../context-lake/2026-11-23-labeling-bakeoff-local-results.md) comes from a file in this folder, so a reviewer can check each figure and rerun it. The analysis lives in the research note; this folder holds the evidence.

## Results

All on the full Banking77 test split (3,080 records) unless stated; trained runs used the 10,003-record train split. One Apple laptop.

| Method | Accuracy | Macro F1 | File |
|---|---|---|---|
| bge-base-en-v1.5, 5 nearest neighbours | 0.939 | 0.939 | [`results/knn-bge-base-en-v1.5.json`](results/knn-bge-base-en-v1.5.json) (also k = 1, 10 and logistic regression) |
| ModernBERT-base, fine-tuned 3 epochs | 0.936 | 0.936 | [`results/modernbert-base-ft.json`](results/modernbert-base-ft.json) |
| Laya 0.5.2, learned from 10,003 labels | 0.876 | 0.876 | [`results/laya-learned.json`](results/laya-learned.json) |
| Claude Sonnet 5.5, zero-shot | 0.821 | 0.813 | [`results/claude-sonnet-zeroshot.json`](results/claude-sonnet-zeroshot.json), per-record [`predictions/claude-sonnet-zeroshot-preds.csv`](predictions/claude-sonnet-zeroshot-preds.csv) |
| Gemma 4 E4B 4-bit, LoRA-tuned | 0.814 | 0.824 | [`results/gemma-4-e4b-tuned.json`](results/gemma-4-e4b-tuned.json), adapter settings [`results/gemma-adapter-config.json`](results/gemma-adapter-config.json) |
| ModernBERT-base raw embeddings, 5 nearest neighbours | 0.757 | 0.758 | [`results/knn-modernbert-base.json`](results/knn-modernbert-base.json) |
| Claude Haiku 5.5, zero-shot | 0.711 | 0.712 | [`results/claude-haiku-zeroshot.json`](results/claude-haiku-zeroshot.json), per-record [`predictions/claude-haiku-zeroshot-preds.csv`](predictions/claude-haiku-zeroshot-preds.csv) |
| Gemma 4 E4B 4-bit, zero-shot | 0.621 | 0.616 | [`results/gemma-4-e4b-base.json`](results/gemma-4-e4b-base.json) |
| Laya 0.5.2, zero-shot (500-record seeded sample) | 0.456 | 0.425 | [`results/laya-zeroshot-n500.json`](results/laya-zeroshot-n500.json) |

Smoke runs, too small to report and not used in any conclusion: `gemma-4-e4b-base-n5.json`, `gemma-4-e4b-base-n8.json`, `claude-haiku-zeroshot-n20.json`, `laya-zeroshot-n20.json`, `laya-learned-n20.json`.

**How Claude was scored:** through the local Claude Code CLI (`claude -p` with settings, hooks, MCP servers, tools and slash commands disabled; one record per call), because Bedrock access to Claude is still denied in the `poc` account. Each result file records the served model, token counts and the CLI's list-price-equivalent cost. To be re-run through Bedrock once access is granted.

## Logs

`logs/` holds each run's console output with colour codes and progress bars removed: Gemma training (`gemma-train.log`, loss every 50 iterations and validation every 600) and every evaluation run. The home-folder path is replaced with `~`.

## Reproduce

Scripts are in `scripts/` as run, after `ruff format`. They expect a folder `~/refinery-trial-logs/bakeoff/` with `data/b77-train.parquet`, `data/b77-test.parquet` and `data/b77-labels.json` built from [`PolyAI/banking77`](https://huggingface.co/datasets/PolyAI/banking77) (CC-BY-4.0).

| Run | Command |
|---|---|
| Fetch and convert Gemma 4 E4B | `python fetch_gemma.py`, then `mlx_lm.convert` to 4-bit (`convert_cpu.py` for the CPU check) |
| Tune Gemma | `mlx_lm.lora --model models/gemma-4-E4B-it-4bit --data data/gemma --train --iters 2400 --batch-size 4 --num-layers 16` (settings in `results/gemma-adapter-config.json`) |
| Score Gemma | `python eval_gemma.py base all` and `python eval_gemma.py tuned all runs/gemma-adapter` |
| Fine-tune ModernBERT | `python train_encoder.py answerdotai/ModernBERT-base modernbert-base-ft 3` |
| Nearest neighbours | `python knn_baseline.py answerdotai/ModernBERT-base mean` and `python knn_baseline.py BAAI/bge-base-en-v1.5 cls "Represent this sentence for searching relevant passages: "` |
| Laya | `python run_laya.py zeroshot 500` and `LAYA_DEVICE=mps python run_laya.py learned` |
| Claude | `python eval_claude_cli.py haiku all 8` and `python eval_claude_cli.py sonnet all 8` |

Not included: the Gemma model and adapter weights (about 27 MB per adapter checkpoint and several GB for the model), ModernBERT's per-record probabilities, and the Claude response caches. They stay on the laptop.
