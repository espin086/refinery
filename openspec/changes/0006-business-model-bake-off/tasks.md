# Tasks

One pull request for the implementation (`.claude/rules/one-pr-per-spec.md`), after this plan
merges. Tests named here are the proof. Every task that creates AWS resources names how they
are destroyed. The measured figures go into a report under `docs/reports/`.

## 0. Plan

- [x] 0.1 Issue [#30: Plan: no measured answer to whether a Gemma model trained on a business's own data beats Claude on cost and quality](https://github.com/espin086/refinery/issues/30), ADR 0025 and this change folder.

## 1. Data

- [ ] 1.1 `banking-intents` dataset type: parser for Banking77 rows (text, label), 77
      categories, the labeler prompt and the training prompt. Proof:
      `tests/dataset_types/test_banking_intents.py`.
- [ ] 1.2 `refinery poc download --set business`: Banking77 and Bitext customer support at
      pinned revisions and checksums. Proof: `tests/test_poc_download.py`.
- [ ] 1.3 Bitext test split excludes the 2,500 records already in the PoC pool, by content
      hash. Proof: a test that fails on any overlap.
- [ ] 1.4 Both sets uploaded, cleaned and published through the pipeline as supplier data.
      Proof: two published dataset versions and their run records.

## 2. Training

- [ ] 2.1 QLoRA run of Gemma 4 E4B on each published version (`refinery train run
      --ephemeral`). Proof: adapter, `evaluation.json` and model card in
      `artifacts/runs/<trn>/`. Destroy: the ephemeral component is removed by the command.
- [ ] 2.2 Encoder classifier (ModernBERT-base or DeBERTa-v3-base) trained on the same
      version, behind the `PreLabeler` port of ADR 0021. Proof: held-out accuracy in its
      evaluation file.

## 3. Claude columns

- [ ] 3.1 Claude adapter for `refinery eval run` through the Anthropic API or Bedrock:
      Opus 5.5 at effort `low`, Haiku 5.5 with thinking off, Sonnet 5.5 optional; batch
      mode; zero-shot and few-shot prompts, the few-shot examples in a cached prefix taken
      from the training split only. Proof: `tests/ml/test_eval_claude.py` with a stub client.
- [ ] 3.2 Usage, including thinking tokens, recorded per request and priced from
      `prices.toml`. Proof: the eval summary's cost fields.

## 4. Hosting

- [ ] 4.1 SageMaker Batch Transform for a tuned adapter on `ml.g6.xlarge`, with a deadline.
      Proof: a job that labels the Banking77 test set and records records per second.
      Destroy: the job ends by itself; the model object is deleted after.
- [ ] 4.2 SageMaker real-time endpoint with vLLM serving the base and two adapters, behind a
      deadline and the reaper. Proof: p50 and p95 latency and throughput at 1, 8 and 32
      concurrent callers. Destroy: `refinery hosting undeploy`; the reaper deletes it at
      the deadline.

## 5. Report

- [ ] 5.1 Bake-off report: accuracy, macro F1, McNemar test against few-shot Opus, cost per
      million records for each method, monthly break-even for the live endpoint, and which
      ADR 0025 thresholds passed. Proof: `docs/reports/<date>-business-model-bake-off.md`.
- [ ] 5.2 `prices.toml` gains the Claude 5.x and SageMaker rates used, each with its source
      and read date. Proof: `tests/ops/test_prices.py` passes with the new keys.
