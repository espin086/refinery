# Runbook 09: import a base model, host on Fireworks, evaluate, report

Why: the proof of value compares the tuned Gemma with a frontier model on the same records and
puts a cost next to every quality figure. This runbook covers the steps after training
(runbook 06). Design: `docs/dev/CONTRACTS.md` sections 15 to 18 and 20, ADR 0017 and 0018.

## 1. Secrets (once)

```bash
refinery secrets set gemini_api_key        # hidden prompt, never an argument
refinery secrets set fireworks_api_key
refinery secrets set fireworks_account_id
refinery secrets set hf_token              # optional: Gemma 4 is Apache-2.0
```

## 2. Import the base model (once per revision)

Only repositories in `src/refinery/hosting/models.toml` are accepted, at a full 40-character
commit, safetensors only, with every SHA-256 compared to the Hub's LFS id.

```bash
# Pinned in hosting/models.toml: commit 4ecc2ba63bcac23ba4a767fc87025b1450f84c9c (read 2026-11-20)
refinery model import google/gemma-4-E4B-it@4ecc2ba63bcac23ba4a767fc87025b1450f84c9c
refinery model verify google/gemma-4-E4B-it@4ecc2ba63bcac23ba4a767fc87025b1450f84c9c
refinery model resolve google/gemma-4-E4B-it      # optional: shows a newer head to review before re-pinning
refinery model list
```

Training and hosting read only `artifacts/base-models/<repo>/<commit>/`. A branch name, a
fork, a `.bin` file or a config with `auto_map` is refused.

## 3. Train

```bash
refinery train run --dataset support-tickets@2026.12.1 --ephemeral --wait
refinery train results trn_...
```

The adapter (`adapter_model.safetensors` + `adapter_config.json`, rank 16 by default, 4 to 64
allowed), `evaluation.json` and the model card land in `artifacts/runs/<trn>/`. The model card
holds the adapter SHA-256s and the base model license. `--backend fireworks` is refused for
Gemma 4 E4B, which Fireworks lists as "Fine-tuning: Not Supported".

## 4. Host on Fireworks with vLLM (default engine)

Fireworks runs our vLLM container (confirmed to work by the owner). The image, vLLM flags and GPU
shape are in `src/refinery/hosting/vllm.toml`. The image is pinned to `vllm/vllm-openai:v0.34.0`
by digest (read 2026-11-20); deploying without a digest is refused. Bump it deliberately.

```bash
refinery fireworks deploy trn_... --dry-run      # prints every request, key redacted, sends nothing
refinery fireworks deploy trn_... --wait         # creates the deployment with a deadline (default 4 h)
refinery fireworks deployments list
refinery fireworks predict '<model id from deploy>' 'My package never arrived'
refinery fireworks undeploy <deployment id>      # asks first (class 1); --yes to skip the prompt
refinery fireworks reap                          # deletes deployments past their deadline
```

Fallback engine: `--engine fireworks` uploads the adapter to Fireworks' own engine on its copy
of the base (`refinery fireworks upload-model --run trn_...` does the upload alone). An H100 is
USD 8.00 per hour billed per minute; forgetting a deployment costs about USD 192 a day, which is
what the deadline and `reap` are for.

## 5. Evaluate

```bash
refinery eval run --dataset support-tickets@2026.12.1 --models tuned-fireworks,gemini \
  --run trn_... --records 500
refinery eval results eval-...
```

Same held-out records (ordered by record id, so the cap is repeatable), same prompt (the plugin's
pre-label prompt), temperature 0. The tuned model is deployed if needed and always undeployed
afterwards, even on an error, unless `--keep`. Every supplier in the version needs the grant use
`external-model` (the PoC grants have it). Add `claude-bedrock` for a third column. Output:
`artifacts/evals/<eval_id>/requests-<model>.jsonl` and `summary.json` (accuracy, macro F1,
confusion matrix, latency percentiles, tokens, throughput).

The tuned model was trained with the training prompt; scoring it with the pre-label prompt is the
fair same-prompt comparison but can understate it. The summary records the prompt used.

Optional, for generative tasks only: `refinery eval judge eval-... --judge-model <Claude id>`
writes the bring-your-own-responses input for a Bedrock evaluation job; `--confirm-cost` starts it.

## 6. Cost and value report

```bash
refinery report build --volume 5000000 --out report-poc
refinery report draft report-poc --with-bedrock     # Claude on Bedrock writes draft.md
refinery report draft report-poc                    # or: draft-prompt.md for Claude locally
```

`report.md` has cost by stage, quality against cost per model, serving cost per 1M requests,
monthly cost at `--volume`, savings against Gemini (both Gemini price periods) and the price
table. Every figure says estimate or actual and whether its price is verified. AWS actuals appear
when the `refinery:stage` and `refinery:run` cost allocation tags are activated in Billing;
Cost Explorer lags about a day. The draft sees only `report.json`.

## What is unverified until a real account or key confirms it

- Fireworks REST paths and field names for model upload, `:getUploadEndpoint`, `:validateUpload`,
  deployments, and the bring-your-own-container request body (all in
  `refinery.hosting.fireworks`; the container request is one function,
  `container_deployment_request`, to adjust on the first deploy).
- How the deployment obtains the base weights from the S3 copy and mounts the adapter, the
  fine-tuned model id format and the `adapter#deployment` model string.
- Whether Gemma 4 E4B accepts LoRA addons on Fireworks (ADR 0017 fallback: merged full weights).
- The Gemini model id `gemini-3.8-flash` and the `generateContent` endpoint (Google also documents
  an Interactions API; the endpoint is a setting in `prices.toml`).
- The Bedrock evaluation-job request shape.
- Every price marked `verified = false` in `src/refinery/prices.toml`.
- Gemma 4 E4B is pinned in `models.toml`; E2B and 12B are empty until you pin them with `refinery model resolve`.
