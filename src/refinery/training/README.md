# Training entry point

`train.py` fine-tunes a Gemma model with QLoRA on one published dataset version, scoring the base
and tuned model on held-out records. It runs inside the AWS PyTorch GPU training container via
SageMaker script mode, not in the refinery venv, and is excluded from the Lambda zip. Do not import
it from Lambda code. `data.py` is pure Python and unit-tested locally.

## How the CLI submits it

`refinery train run` tars this directory to `s3://<artifacts>/runs/<trn>/source/sourcedir.tar.gz`
and sets the hyperparameters `sagemaker_program=train.py` and `sagemaker_submit_directory=<s3 uri>`
next to the model arguments (`base_model`, `revision`, `task`, `categories`, `dataset_version`,
`epochs`, `lr`, ...). `requirements.txt` is installed by the training toolkit at job start.
Channels: `train` (the version's `shards/`), optional `eval`, and `base` (the verified base-model
copy). The base is loaded only from `SM_CHANNEL_BASE`: `verify_base_dir` re-checks every SHA-256 in
`provenance.json`, refuses any non-safetensors weight or Python file and `auto_map` configs, and
loading uses `trust_remote_code=False`, `use_safetensors=True`, `local_files_only=True`. LoRA rank
must be 4 to 64. Without `eval`, `--eval_fraction`
of records is held out by hash of `record_id` (deterministic).

## Outputs (`SM_MODEL_DIR`)

`adapter/` (safetensors, with the tokenizer), plus at the top level the two files that are uploaded
and stored (`adapter_model.safetensors`, `adapter_config.json`), `evaluation.json` and
`model_card.md` (adapter SHA-256s, base revision, license). Metrics print as `name=value;`
(`base_accuracy`, `tuned_accuracy`, `delta`, `train_loss`, ...) for the job's metric regexes.

## Instances

`ml.g5.2xlarge` for E2B and E4B; `ml.g6e.xlarge` for 12B (ADR 0013). Spot by default: checkpoints go
to `/opt/ml/checkpoints` every 50 steps and training resumes from the newest one after an
interruption. The CLI must set `checkpoint_s3_uri` for that directory to persist.

## Unverified

- Exact `transformers` floor for Gemma 4 (`>=4.57` is a placeholder; the model card was not read).
- Which auto class loads Gemma 4 (`AutoModelForCausalLM`, then `AutoModelForImageTextToText`,
  then `AutoModel`); the job logs `model_class=`.
- LoRA target discovery skips modules whose name contains vision/audio markers; real module names
  are unchecked. `trl` is pinned but unused (plain `Trainer`).
- Chat template accepts a user/assistant-only conversation and its generation prompt is a prefix of
  the full text; 4-bit load plus `prepare_model_for_kbit_training` on a multimodal checkpoint.
- Memory fit and batch size 4 at 2048 tokens on 24 GB; run time.
