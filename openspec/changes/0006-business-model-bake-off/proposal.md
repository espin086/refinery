# Business model bake-off: a tuned Gemma labeler against Claude, with batch and live hosting costs

Issue: [#30: Plan: no measured answer to whether a Gemma model trained on a business's own data beats Claude on cost and quality](https://github.com/espin086/refinery/issues/30).
Decision: [ADR 0025](../../../context-lake/decisions/0025-train-on-business-data-labeler-first.md).
Builds on [change 0001](../0001-platform-foundation/proposal.md) (training and evaluation commands)
and [change 0004](../0004-products-and-rights-ledger/proposal.md) (model release and hosting).
This is a planning change: it holds no implementation.

## Why

The brokerage plans to sell trained models and hosted model access. That rests on an
unmeasured claim: a small open model trained on a business's own cleaned records does that
business's task as well as a frontier model at a fraction of the running cost. The training
and evaluation commands exist but have never run, no labeled business dataset has been
chosen, and SageMaker hosting is ruled out by ADR 0017. This change measures the claim
before any selling or gateway work is built.

## What changes

- **Data.** Banking77 (CC-BY-4.0) and Bitext customer support (CDLA-Sharing-1.0) enter the
  platform as supplier uploads through the normal pipeline, under a new `banking-intents`
  dataset type and the existing `support-tickets` type.
- **Bake-off.** Tuned Gemma 4 E4B, a small encoder classifier, Claude Opus 5.5 and Claude
  Haiku 5.5 (Sonnet 5.5 optional) are scored on the same held-out records, Claude both
  zero-shot and few-shot.
- **Batch inference** on SageMaker Batch Transform, so a tuned model can label a whole
  dataset version with nothing running afterwards.
- **A live endpoint test** on a SageMaker real-time endpoint serving the base model with
  LoRA adapters, to measure latency and throughput; deleted when the test ends.
- **The cost report** gains measured cost per million records for each method and the
  monthly break-even for the live endpoint.

## What does not change

- Training stays on SageMaker spot with QLoRA (ADR 0013, 0017).
- Only official, verified model files are used (CONTRACTS section 20).
- No model is sold or hosted for a customer; the release gate of change 0004 still applies.

## Evidence the plan rests on

ADR 0025 holds the prices (AWS Price List API and Anthropic list prices, read 2026-11-22),
the class-A assumptions with their tested ranges, and the unverified items. The bake-off
replaces the assumptions with measurements.

## Risks

- **A tuned model may lose to few-shot Opus.** The thresholds report a loss as a loss; the
  encoder and the cascade remain useful results.
- **Bitext data is template-generated** and may give every method a near-perfect score;
  Banking77 is the deciding test.
- **Claude access:** Bedrock is denied in the `poc` account today.
- **Training on Claude-generated labels** waits on counsel's reading of Anthropic's terms.
