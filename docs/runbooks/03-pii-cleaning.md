# Runbook 03: run and check PII cleaning

**Goal:** the uploaded records cleaned, measured against the 99 percent gate, and either
released to labeling or held.

The pipeline starts by itself when an upload finishes. To follow it:

```bash
refinery runs list --supplier sup_...
refinery runs status run_... --watch
```

Status moves `ingested → parsing → deidentifying → gated → clean → prelabeling → prelabeled`.
`runs status` shows shards done, characters per second, time to finish, and the measured
recall once the gate has run.

## The recall gate records by default

Since change 0005 the gate measures and does not hold. Where a run has ground truth, recall,
per-label recall and leaked values are stored on the run (`refinery runs status run_... --json`:
`recall`, `recall_by_label`, `leaks`, `meets_recall_bar`, `gate_mode`) and the run goes on to
labeling. Real supplier data has no answer key, so its runs show `check_set: none`. The quality
bar was set on labeled test data and is in
`docs/reports/2026-11-22-pii-redaction-methodology.md`.

To hold runs below `recall_threshold` again, set `recall_gate` to `enforce` for the stage and run
`refinery infra up ingestion`. The table below describes that mode.

## Reading the gate

| Result | Meaning | What to do |
|---|---|---|
| `clean`, recall at or above 0.99 | Cleaned records are released to labeling | Go to [runbook 04](04-labeling.md) |
| `held`, recall below 0.99 | Nothing left quarantine; an alert was sent | Look at `by_label` in `runs status --json` to see which kinds of detail were missed. Re-run after a detector change with `refinery runs start run_... --from parse` (it asks first, because it replaces the cleaned shards and pre-labels) |
| `integrity-failed` | A file's checksum did not match the upload manifest | Ask the supplier to upload again with a new link |
| `failed` | A step errored | `refinery runs status run_... --json` names the step; CloudWatch logs carry the run id |

Recall is measured only where the source has known answers (all PoC data does). A real
supplier's data needs a labeled check set before the gate means anything.

## Check the cleaned output yourself

```bash
refinery review export --run run_... --out ./review
```

It writes a sample of cleaned records and the scorecard. Names should be realistic fakes,
the same fake for the same person everywhere.

## Choosing the detectors

The stage's `ner` setting decides what the cleaning step runs. Each step up catches more and
costs more.

| `ner` | What runs | When to use it |
|---|---|---|
| `comprehend` (default) | Amazon Comprehend PII detection and the built-in rules | Direct identifiers only |
| `comprehend+gliner` (**recommended**) | Comprehend PII detection, the rules, then an open GLiNER model as the second scan | The best precision for the recall, and no second Comprehend charge. Needs the container image |
| `comprehend+entities` | The above and Comprehend entity detection | Company names and record or employee numbers matter. Doubles the Comprehend charge |
| `comprehend+entities+gliner` | The above, with an open GLiNER model as a second opinion on the entity scan and as the detector for sensitive attributes | Precision matters, or race, religion, political view and sexual orientation must be removed |

The two settings with `gliner` need the cleaning function to run from a container image, because
the model does not fit a zip package:

```bash
refinery infra up ingestion                       # creates the image repository
python scripts/build_deidentify_image.py --repository <deidentify_repository_url> --tag <tag>
```

Then set these for the stage (the `extra` map in `~/.refinery/<stage>.settings.json`) and run
`refinery infra up ingestion` again. The first apply after `deidentify_image_uri` is set replaces
the cleaning function, so the CLI asks for confirmation.

| Setting | Value | Why |
|---|---|---|
| `ner` | `comprehend+gliner` | Comprehend first, the open model second |
| `gliner_threshold` | `0.7` (default) | Confidence at which the model's finds are replaced. Higher is more precise and catches less |
| `deidentify_image_uri` | The `image:` line the build script printed | The image with the pinned model |
| `shard_bytes` | `150000` | The model takes about 3 seconds a record on Lambda; a shard must finish inside 15 minutes |
| `pipeline_concurrency` | Below the account's Lambda concurrent-executions limit (6 for a limit of 10) | Shards run for minutes, and throttled ones fail the run once their retries are spent |

Measured results for each setting are in `docs/reports/2026-11-22-second-scan-comparison.md`.
