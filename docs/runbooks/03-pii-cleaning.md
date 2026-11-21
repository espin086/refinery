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
