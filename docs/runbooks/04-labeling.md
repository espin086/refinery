# Runbook 04: AI pre-labels and human labeling

**Goal:** every record has a model label; at least 5,000 PoC records have a human label,
500 from you (private tier) and the rest from Mechanical Turk (public tier).

## 1. AI pre-labels (automatic)

The pipeline pre-labels every cleaned record with the Bedrock model you deployed with. Check:

```bash
refinery runs status run_...     # status prelabeled, with mean model confidence
```

## 2. Your 500-record audit set (private tier)

```bash
refinery label verify --run run_... --workforce private --records 500
```

Open the labeling portal link from the Cognito invitation, sign in, and label. Each task
shows the model's suggestion; confirm or correct it, or mark "This contains personal
information", which pauses the batch and raises an alert.

## 3. Mechanical Turk (public tier)

```bash
refinery label verify --run run_... --workforce public --records 4500 --price-usd 0.036
```

It refuses unless the supplier's grant lists `public`. Workers see short cleaned excerpts
with no company name or record id, three workers per item. Cost is in runbook 00 section 6.

## 4. Follow and merge

```bash
refinery label status job_...
refinery label consolidate --run run_...
```

`consolidate` merges every judgment into the label ledger, computes agreement by tier and
accuracy against known categories (Bitext records), and marks records `labeled`.

## Choosing who labels

`refinery sourcing set --supplier sup_... --workforce auto --rule cheapest` lets the system
pick within the grant. `--workforce` on `label verify` overrides it for one job.
