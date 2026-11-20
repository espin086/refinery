# Runbook 06: train Gemma on a published version

Needs a published dataset version, an imported base model (runbook 09, step 2) and the SageMaker
quota from runbook 00 step 4.

```bash
refinery train run --dataset support-tickets@2026.12.1 --base google/gemma-4-E4B-it \
  --revision <40-char commit> --instance ml.g5.2xlarge --max-hours 4 --ephemeral --wait
refinery train status trn_...
refinery train results trn_...
refinery train stop trn_...        # asks first; checkpoints stay in S3
```

`--base` and `--revision` default to `hosting/models.toml`. The base is read only from the
verified copy under `artifacts/base-models/` (channel `base`; the job re-checks every SHA-256 and
refuses anything that is not safetensors). The job runs on managed Spot with checkpoints in
`artifacts/runs/<trn>/checkpoints/`, resumes if interrupted and stops at `--max-hours`; the reaper
stops anything past its `refinery:deadline` tag. `--on-demand` uses regular capacity.

`--ephemeral` brings the training component up before the job and takes it down afterwards, even
when the job fails (it requires `--wait`). Nothing about training exists between runs.

Outputs in `artifacts/runs/<trn>/`: `adapter/adapter_model.safetensors`,
`adapter/adapter_config.json`, `evaluation.json` (base and tuned accuracy on held-out records)
and `model_card.md` (adapter SHA-256s, base revision and license). `--backend fireworks` is
refused unless the base is listed in `fireworks_trainable` in `models.toml` (empty today).
