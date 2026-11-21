# Runbook 07: the whole proof of concept

Two ways to run it.

## Guided (you act where a person would)

Before a run with `--train`, set the evaluation keys (runbook 09 step 1); `poc run` checks them
first and stops if one is missing, so a long training run never ends in a missing-key error:

```bash
refinery secrets set gemini_api_key
refinery secrets set fireworks_api_key
refinery secrets set fireworks_account_id
```

```bash
refinery poc download && refinery poc prepare
refinery model import google/gemma-4-E4B-it@4ecc2ba63bcac23ba4a767fc87025b1450f84c9c   # 16 GB, verified, to S3
refinery poc run --labelers private,public --train
```

`prepare` writes `poc-data/upload/supplier-a.jsonl`, `supplier-b.jsonl` and `recall-set.jsonl`
(2,000 Nemotron documents for supplier A), `poc-data/canaries.json`, `agreement.txt` and
`pool-summary.json`. The pool is 909 + 758 Nemotron records, 1,715 Gretel records and a stable
2,500 Bitext sample (5,882 in all), split by hash between two synthetic suppliers. Every record
carries its supplier's canary sentence.

`poc run` creates the two suppliers with grants (training and external-model, tiers private and
public, pooling on), prints an upload link for each and waits while you upload the files in a
browser, follows the pipeline, starts your 500-record private labeling job and the Mechanical Turk
job, waits for them, consolidates, records approval, publishes `support-tickets@<YYYY.MM.N>`
pooled from both suppliers, searches both suppliers' zones and the Lambda logs for the other
supplier's canary (a hit stops the run), trains Gemma with `--ephemeral`, evaluates the tuned
model on Fireworks against Gemini and builds the cost report. State is kept in
`poc-data/state.json`; `--skip-upload` resumes from it.

## Automatic (no browser, no people)

```bash
refinery poc run --auto --train
```

Uploads through the same link service from the CLI and skips human labeling (model labels are
consolidated), so it proves everything except the people steps. Use it first, to check the
deployment. Evaluation needs the secrets above; the vLLM image is already pinned by digest in `vllm.toml`.

## The report

```bash
refinery poc throughput --gb 1          # resamples to 1 GB, measures time to the clean zone
refinery poc report --out poc-report.md
```

Each poc-validation measure is listed as PASS, FAIL or NOT MEASURED: recall, human-labeled count
(at least 5,000; an `--auto` run fails it by design), accuracy by tier, source mix, the canary
result, the 1 GB throughput run, Gemma's base and tuned accuracy, and the cost report with AWS
actuals by tag. The pooled version holds both suppliers' records by design (both grants allow
pooling), so the canary check covers each supplier's own zones and the logs, not the published
version. Sixteen Gretel rows carry a span past the end of their text; they stay in the pool and
the parser drops those spans, which keeps the pool at 5,882. Real supplier data stays out until the
report passes.
