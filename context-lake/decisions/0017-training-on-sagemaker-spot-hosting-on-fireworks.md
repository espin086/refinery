# 0017. Data on AWS; train on SageMaker spot, host on Fireworks (a neocloud)

**Status:** proposed · **Date:** 2026-11-20 · **Amends:** [ADR 0008](0008-ephemeral-training-sagemaker-spot.md), [ADR 0013](0013-gemma-fine-tuning-on-aws.md)

## Context

The owner wants model training and hosting on the cheapest capable GPUs, and named Fireworks
AI, a neocloud, as the likely place for both. Data intake, cleaning, PII redaction and
labeling stay on AWS. Facts read on 2026-11-20
([research note](../2026-11-20-fireworks-gemini-evaluation-research.md)): Fireworks lists
Gemma 4 E4B with "Fine-tuning: Not Supported"; its managed fine-tuning jobs no longer accept
new work; it accepts uploaded LoRA adapters for Gemma 1 to 4 from S3; an H100 costs USD 8.00
an hour billed per minute; idle deployments scale to zero after an hour.

## Decision

1. **Train on SageMaker managed spot, ephemerally.** `refinery train run --ephemeral` brings the
   training component up, runs one QLoRA job with checkpoints and a hard deadline, stores the
   adapter, `evaluation.json` and model card in S3, and takes the component down.
2. **The model file lives in S3** under `artifacts/runs/<trn>/`, our durable copy.
3. **Host on Fireworks in a vLLM container** (owner decision: Fireworks supports bring-your-own
   container with vLLM settings, from the owner's own use; not found in public docs, so the
   request is built in one function and confirmed on the first deploy). The container serves
   the official Gemma base with our LoRA adapter (`--enable-lora`). Fireworks' own engine with
   an uploaded adapter is the fallback. `undeploy` deletes the deployment.
   Deployments carry a Refinery deadline and are reaped; the proof run always undeploys.
4. **Training on Fireworks is a backend, not the default.** `--backend fireworks` is for base
   models Fireworks lists as fine-tunable, behind the same `TrainingBackend` port.
5. **No SageMaker endpoints.** They bill by the hour (ADR 0001).

6. **Only official, verified model files** (CONTRACTS section 20): pinned commits from
   allowlisted publishers, safetensors only, no remote code, checksums against the Hub, one
   verified copy in S3 that training and hosting read.

## Consequences

- **Cost:** training is spot GPU minutes; hosting is H100 minutes only while deployed. The
  break-even against a frontier API is computed in the cost report from measured throughput.
- **Risk:** the Fireworks REST paths, delete command and whether the E4B base accepts addons
  are unverified; `refinery doctor` and the first deploy confirm them. If addons are refused,
  the fallback is uploading merged full weights (Fireworks accepts Gemma full weights).
- **Data boundary:** Fireworks sees only cleaned records at inference time and the adapter;
  raw data never leaves AWS. The grant use `external-model` gates it.

## Revisit when

Fireworks lists Gemma 4 E4B as fine-tunable, serverless LoRA serving becomes generally
available for our base, or measured throughput moves the break-even.
