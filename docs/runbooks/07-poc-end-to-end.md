# Runbook 07: the whole proof of concept

Two ways to run it.

## Guided (you act where a person would)

```bash
refinery poc download && refinery poc prepare
refinery poc run --labelers private,public --train
```

It creates two synthetic suppliers with grants, prints an upload link for each and waits
while you upload the files in a browser, follows the pipeline, starts your 500-record labeling
job and the Mechanical Turk job, waits for them, consolidates, records approval, publishes,
trains Gemma and writes the report.

## Automatic (no browser, no people)

```bash
refinery poc run --auto --train
```

Uploads through the same link service from the CLI and skips human labeling, so it proves
everything except the people steps. Use it first, to check the deployment.

## The report

```bash
refinery poc report --out poc-report.md
```

It states every measure the proof run must show: recall and leaks, human-labeled count and
accuracy by tier, the two-supplier canary result, the 1 GB throughput run, Gemma's base and
tuned accuracy, and the AWS cost by tag. Real supplier data stays out until it passes.
