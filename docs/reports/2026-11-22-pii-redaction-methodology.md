# PII redaction: the method, how it was measured, and what it scores

**Date:** 2026-11-22. **Stage:** `poc`, us-west-2. **Status:** the PII redaction part of the pipeline is complete. **Change:** `openspec/changes/0005-pii-redaction-open-model-and-recorded-gate`.

## Why this document exists

This is the record of how Refinery removes personal data, how that was measured, and the precision and recall it reached on AWS. Real supplier data arrives without an answer key, so it cannot be scored run by run. The quality bar is therefore set here, on labeled test data, and the pipeline's recall gate now records its measurement without holding a run. Anyone asking "how good is the redaction, and how do you know" should be able to answer from this page.

## Result

Measured on AWS on 2026-11-22, with the chosen setting, on three files from two suppliers.

| Records scored | Precision | Recall (span) | Recall (token) | F1 | Accuracy |
|---|---|---|---|---|---|
| **Leaving out Nemotron train records: 3,546 records, 30,331 labeled items** | **0.930** | **0.843** | 0.812 | **0.867** | 0.980 |
| All scored records: 5,345 records, 43,538 labeled items | 0.941 | 0.866 | 0.830 | 0.882 | 0.982 |

The first row is the one to quote. The Nemotron dataset's train split is left out because an open model may have been trained on it; see "Leakage" below.

- **Precision 0.930:** of every 100 tokens the pipeline replaced, 93 were labeled personal data. This is a lower bound, because the test labels do not mark everything that is personal.
- **Recall 0.843:** of every 100 labeled personal items, 84 were replaced.
- **Accuracy 0.980** says little: 92 percent of tokens are not personal data, so doing nothing scores 0.92.

## The method

The stage setting is `ner = comprehend+gliner`.

1. **Rules and secrets.** Refinery's own patterns run on every text: emails, phone numbers, card numbers, keys and similar fixed formats (`core/detectors/rules.py`, `secrets.py`).
2. **First scan: Amazon Comprehend PII detection.** One `DetectPiiEntities` call per text. It is the most precise detector tested and it is strongest on direct identifiers.
3. **Second scan: an open model on our own compute.** `knowledgator/gliner-pii-base-v1.0`, a GLiNER model, is asked for 26 entity types in plain words, including the ones Comprehend's PII detection does not return: organizations, record and employee numbers, and sensitive attributes. A find is used when the model's confidence is 0.7 or higher (`gliner_threshold`).
4. **Merge and replace.** Overlapping finds are merged, keeping the longer span. Each kept span is replaced with a realistic surrogate, the same surrogate for the same value within a supplier; secrets are removed outright.

The model runs inside the cleaning function, which is deployed as a container image. The image carries the model at revision `61726e0ad791dcab3e29339bbec3ad42ded65641` with its weights checked against a pinned SHA-256, and the function loads it with network access to the model hub disabled. No record text leaves the account except the Comprehend call.

**Why this combination.** Comprehend alone leaves company names and identifier formats in the text. A second Comprehend call (entity detection) fixes that but doubles the per-character charge and over-replaces. The open model covers the same gap for compute cost only, and at a confidence of 0.7 it adds almost no wrong replacements.

## How it was measured

- **Data.** `refinery poc prepare` builds a pool of 5,882 public synthetic records: Nemotron-PII and Gretel `synthetic_pii_finance_multilingual` records that carry labeled spans, and Bitext support templates that carry none. It writes two supplier files and a 2,000-record recall set. Of the 7,882 records uploaded, 5,345 have labels and are scored.
- **Runs.** Each file was uploaded through a one-time link with `refinery ingest` and cleaned by the deployed pipeline. Final runs: `run_01M829YFSRXEBGKFEWSV6WXXGY` (recall set), `run_01M82AHK48MPKE97KHV5HFDN4T` (supplier A), `run_01M82BD8W0Z7A7EE1HTS6HC3K8` (supplier B).
- **Recall (span).** The pipeline's own figure: a labeled span counts as caught when at least half of it was replaced (`core/recall.py`). Seven attribute labels are ignored: occupation, employment status, education level, language, gender, blood type and time.
- **Precision, token recall, F1, accuracy.** The pipeline does not log what it replaced, so `scripts/poc_quality_report.py` recovers it by comparing each original record with its cleaned copy, token by token, and scores the result against the labels. Recall recomputed this way matches the pipeline's figure within 0.2 points on every run.
- **Canary tokens** added by `poc prepare` are counted separately and kept out of precision.
- **Leakage.** Each record's dataset split was read from its source reference. Nemotron train records (1,799) are excluded from the headline. Nemotron test records score the same as train records with this method (precision 0.970 against 0.969), so no leakage shows, but the exclusion is kept because the model's publisher does not state its training data.

## Against each tool by itself

Same 696 records for every row: a 20 percent sample of the scored records with Nemotron train records removed (361 Nemotron test, 335 Gretel; 5,935 labeled items). Refinery's row is its actual AWS output on those records; the single tools were run over the same original text.

| Method | Precision | Recall (span) | F1 | Accuracy |
|---|---|---|---|---|
| **Refinery (chosen setting, as run on AWS)** | 0.926 | 0.838 | **0.859** | **0.979** |
| Amazon Comprehend entity detection alone | 0.849 | **0.854** | 0.853 | 0.977 |
| Amazon Comprehend PII detection alone | **0.933** | 0.778 | 0.836 | 0.977 |
| NVIDIA GLiNER-PII alone | 0.891 | 0.729 | 0.791 | 0.970 |
| Microsoft Presidio alone (default recognizers, spaCy large) | 0.726 | 0.815 | 0.743 | 0.959 |
| GLiNER multi PII alone (`urchade/gliner_multi_pii-v1`) | 0.679 | 0.621 | 0.659 | 0.948 |
| GLiNER PII base alone (`knowledgator/gliner-pii-base-v1.0`) | 0.898 | 0.469 | 0.630 | 0.955 |

- **Refinery has the highest F1 and the highest accuracy.** The margin over the next method is small (0.859 against 0.853).
- **It does not have the highest precision.** Comprehend PII detection alone is 0.7 points more precise and catches 6 points less. Any second detector can only add replacements, so precision cannot rise above the first scan's.
- **It does not have the highest recall.** Comprehend entity detection alone catches 1.6 points more and is 7.7 points less precise.
- **It is the only method in the top two on both measures.**

## The versions that were run on AWS

All 5,345 scored records, pooled.

| Version | `ner` setting | Precision | Recall (span) | F1 | Wrong replacements | Comprehend charge for the pool |
|---|---|---|---|---|---|---|
| First runs | `comprehend` | 0.948 | 0.798 | 0.846 | 2,658 | about USD 8.73 |
| Two Comprehend scans | `comprehend+entities` | 0.864 | 0.944 | 0.888 | 9,062 | about USD 17.45 |
| Two scans, model as second opinion | `comprehend+entities+gliner` | 0.898 | 0.938 | 0.903 | 6,508 | about USD 17.45 |
| **Chosen: Comprehend, then the model** | `comprehend+gliner` | **0.941** | 0.866 | 0.882 | 3,293 | about USD 8.73 |

The chosen setting was picked for precision and cost: it keeps almost all of the first scan's precision, adds 7 points of recall, and pays one Comprehend charge. The setting with the best F1 (0.903) is the third row; it costs twice as much and replaces twice as much text that was not labeled personal. All four stay available.

Per file with the chosen setting:

| File | Records scored | Precision | Recall (span) | F1 |
|---|---|---|---|---|
| `recall-set.jsonl` (business documents) | 2,000 | 0.965 | 0.896 | 0.903 |
| `supplier-a.jsonl` (support tickets) | 1,665 | 0.925 | 0.849 | 0.867 |
| `supplier-b.jsonl` (support tickets) | 1,680 | 0.934 | 0.852 | 0.878 |

## The recall gate

**Decision (owner, 2026-11-22):** the recall gate is removed as a hold before labeling. The gate still measures recall and leaked values wherever a run has labels and stores them on the run; it no longer stops the run. `recall_gate = enforce` restores the hold for a stage.

**Why.** Business data has no labels, so its runs cannot be scored at all; the old gate passed them unmeasured. On labeled test data the gate held every run on a 0.99 bar that the best published systems do not reach (0.94 to 0.97 on clinical text; see the second-scan report). The bar is now this document.

**What follows from it.** With recall at 0.84 to 0.87, roughly one labeled personal item in six is still in the text when it reaches labeling. Most of what remains is Gretel phrases that are not personal data ("today", "IT Support Team"), but real misses remain too. The controls that stand in for the hold:

- a labeled sample from each supplier at onboarding, scored with `scripts/poc_quality_report.py`;
- the labeling tier each grant allows, so sensitive suppliers can be kept to the private workforce;
- `recall_gate = enforce` for any stage or supplier that needs it.

## Cost and speed

- **Comprehend:** one PII scan, about USD 1.13 per million characters of this pool (87,261 billing units for 7.74 million characters, because short texts are charged a 3-unit minimum). The price is from the AWS pricing page's PII example, read 2026-11-22; no bill was checked.
- **The model:** Lambda compute only. About 1.5 seconds a record on a 3,008 MB function, so a 2,000-record file takes about 12 minutes at a concurrency of 6. The Lambda cost was not measured from a bill.
- **Account limits that shaped the settings:** 10 concurrent Lambda executions (`pipeline_concurrency = 6`) and 3,008 MB per function (`shard_bytes = 150000`, bounded model input pieces). Shards peaked at 2.99 GB, so the memory headroom is thin until the account's limit is raised.

## Limits

- **Synthetic public data.** Real supplier text will be harder and is unlabeled.
- **Precision is a lower bound** and is recovered from text comparison, not logged.
- **The confidence threshold was chosen on the same data it is reported on,** so the figures are somewhat optimistic.
- **The standalone comparison is a 696-record sample;** differences under a point are within noise.
- **The model's training data is undisclosed** and its weights are a PyTorch pickle, pinned by checksum.
- **The tenant-isolation canary is replaced during cleaning** in 69 to 83 percent of records with this setting (issue #24), so the clean-zone canary check cannot be relied on yet.
- **Not covered:** languages other than English, documents longer than the test set's, and any stage after cleaning. In this account the runs stop at pre-labeling because Bedrock access is still denied.

## Reproduce

```bash
refinery poc download && refinery poc prepare
refinery ingest poc-data/upload/recall-set.jsonl --supplier <sup> --type business-documents
aws s3 sync s3://refinery-<stage>-quarantine-<account>-<region>/<sup>/<run>/ q/<run>/ --exclude 'upload/*'
aws s3 sync s3://refinery-<stage>-clean-<account>-<region>/<sup>/<run>/ c/<run>/
python scripts/poc_quality_report.py q/<run> c/<run>
```

Deploying the chosen setting is in runbook 03, "Choosing the detectors". The comparisons that led to it are in `2026-11-21-poc-cleaning-quality.md` and `2026-11-22-second-scan-comparison.md`.
