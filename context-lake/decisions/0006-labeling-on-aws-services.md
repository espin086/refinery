# 0006. Labeling on AWS services: model pre-labels, people verify

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

Labels and structure are what turn cleaned text into a dataset a buyer can scope and price.
People are also the last check for personal information the detectors missed. But people are
the slowest part of the pipeline by orders of magnitude: at an assumed 80 records per
labeler-hour, one million records with two annotators each is 25,000 labeler-hours. A design
that sends every record to a person cannot meet any delivery promise. The owner asked for
AWS services for the labeling job.

## Decision

Labeling is three AWS-managed steps behind one `LabelingBackend` port.

1. **Model pre-labels on every record.** Amazon Bedrock batch inference runs the dataset
   type's labeling prompt over the clean zone and writes a label and a confidence per record.
   Batch mode is asynchronous and priced below on-demand inference. The model reads clean
   text only, so the PII boundary holds. The model is a mid-size Claude model on Bedrock, with
   the exact choice confirmed by a cost and accuracy test on the PoC data (task 5.3). The
   owner accepts that a model reads cleaned text; a supplier that does not can be set to
   people-only labeling at a higher cost.
2. **People verify a slice.** A SageMaker Ground Truth labeling job with a private workforce
   receives (a) every record below the confidence threshold and (b) a stratified random
   audit sample of the rest (default 2 percent, minimum 500 records per dataset version).
   The task shows the pre-label for the person to confirm or correct, and always carries a
   "contains personal information" flag.
3. **Agreement is measured and published.** Human and model agreement on the audit sample
   goes into the quality scorecard. Below the configured agreement, the version cannot be
   published at the `human-verified` tier.

Dataset versions carry a label tier: `clean` (no labels), `model-labeled`, or
`human-verified` (pre-labels plus a passed audit). Publishing at the first two tiers does
not wait for people.

The pipeline waits on Ground Truth with a task token, so waiting costs nothing.

## AWS services considered

| Service | Use here |
|---|---|
| SageMaker Ground Truth, private workforce | **Chosen** for human verification. No idle cost, JSON Lines manifests, custom templates, workforce sign-in included |
| Amazon Bedrock batch inference | **Chosen** for pre-labels. No infrastructure, scales to millions of records per job |
| Ground Truth automated data labeling (active learning) | Built into Ground Truth for built-in task types such as text classification. Use it when a dataset type's task fits a built-in type; custom tasks use Bedrock pre-labels |
| SageMaker Ground Truth Plus | AWS supplies and manages the workforce. The fallback when the private workforce is the bottleneck, subject to supplier contracts allowing outside reviewers |
| Amazon Augmented AI (A2I) | Human review loops for live inference. Ground Truth verification jobs cover the batch case, so A2I is not needed yet |
| Amazon Comprehend custom classification | Needs a trained classifier per task and bills for training and inference; Bedrock covers new tasks with a prompt |
| Amazon Mechanical Turk public workforce | Not for whole records. Allowed for low-expertise tasks on cleaned short excerpts when the supplier permits it, under the tier rules of [ADR 0016](0016-outsourcing-redaction-and-labeling.md) |

## Options outside AWS

Self-hosted Label Studio or Argilla on Fargate has no per-object fee and richer interfaces,
but needs a database and a web endpoint, which either runs all the time (breaks ADR 0001) or
must be started per batch. It stays the alternative behind the port if Ground Truth fees or
template limits become the problem.

## Consequences

- **Cost:** nothing while idle. Bedrock batch bills per token; Ground Truth bills per object
  reviewed (about USD 0.08 at the first tier, unverified) plus labeler pay. Human cost now
  scales with the audit fraction, not with dataset size.
- **Throughput:** pre-labeling is bounded by Bedrock batch quotas, not by people. Human work
  per version is `low-confidence records + audit sample`. See
  [ADR 0010](0010-throughput-targets-and-scaling.md).
- **Extensibility:** a dataset type ships a prompt, a Ground Truth template and an answer
  schema. A new label task on an existing type is a new prompt and template.
- **Risk:** model labels can be confidently wrong in a consistent way. The random audit
  sample (not only low-confidence records) exists to catch that, and the scorecard reports
  agreement so a buyer can judge.
- **Trade-off:** which Bedrock model is used is a per-type setting with its own price and
  quality; changing it changes labels, so the model id and prompt version are recorded on
  every record.

## Revisit when

Audit agreement stays below target for a dataset type (raise the human fraction or change
the model), a supplier contract forbids model processing of even clean text, or monthly
reviewed objects make a self-hosted tool cheaper.
