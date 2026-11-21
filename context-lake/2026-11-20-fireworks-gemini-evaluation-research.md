# Research: Fireworks, Gemini and LLM evaluation options (read 2026-11-20)

**Why this page exists:** the owner moved model training and hosting toward Fireworks AI (a
neocloud) and asked for a frontier-model comparison and an evaluation step. These are the
facts the design in `docs/dev/CONTRACTS.md` sections 16 to 18 rests on. Quotes are as returned
by a page-fetching tool, not raw HTML; re-check prices in each console before budgeting.

## Fireworks AI

| Fact | Source | Status |
|---|---|---|
| SFT data is JSONL, 3 to 3 million lines, each with a `messages` array; roles `system`, `user`, `assistant`, `tool`; optional `weight`, `trainable`, `tools` | https://docs.fireworks.ai/fine-tuning/fine-tuning-models | verified |
| Extra top-level keys such as `metadata` | same page, not stated | unverified; strip them |
| Gemma 4 E4B: "Fine-tuning: Not Supported", "Serverless: Not Supported", on-demand only, id `accounts/fireworks/models/gemma-4-e4b` | https://fireworks.ai/models/fireworks/gemma-4-e4b | verified |
| Managed SFT and DPO "no longer accept new jobs"; replaced by Serverless Training (own loop, billed per token) and Dedicated Training (from USD 8.00 per GPU-hour) | https://docs.fireworks.ai/fine-tuning/fine-tuning-models, https://docs.fireworks.ai/fine-tuning/finetuning-intro, https://fireworks.ai/pricing | verified, managed-SFT wording partly |
| Custom model upload accepts Gemma 1 to 4; LoRA adapters need `adapter_config.json` + `adapter_model.safetensors`, rank 4 to 64; sources include Amazon S3 | https://docs.fireworks.ai/models/uploading-custom-models | verified |
| On-demand H100 80 GB: USD 0.134 per minute, USD 8.00 per hour; idle deployments scale to zero after one hour by default | https://fireworks.ai/pricing | verified |
| Serverless LoRA serving is "in Preview and available on request" | https://docs.fireworks.ai/fine-tuning/deploying-loras | verified |
| Inference is OpenAI-compatible at `https://api.fireworks.ai/inference/v1` | https://docs.fireworks.ai/tools-sdks/openai-compatibility | verified |
| "Fireworks does not log or store prompt or generation data for open models, without explicit user opt-in" | https://docs.fireworks.ai/guides/security_compliance/data_handling | verified |
| REST paths for upload and deployments, delete command, fine-tuned model id format | | unverified |

## Google Gemini API

| Fact | Source | Status |
|---|---|---|
| `gemini-3.8-flash`: USD 0.75 input / 3.75 output per 1M tokens through 2026-12-31, then 1.50 / 7.50 | https://aistudio.google.com/docs/pricing | verified |
| Only Pro is `gemini-3.1-pro-preview` (USD 2.00 / 12.00 up to 200k tokens), a preview | same | verified |
| Header `x-goog-api-key`; docs show the Interactions API at `generativelanguage.googleapis.com/v1beta/interactions` | https://aistudio.google.com/docs/text-generation | verified |
| Paid tier: Google "doesn't use your prompts ... or responses to improve our products" | https://aistudio.google.com/docs/terms | verified |

## Evaluation on AWS

| Fact | Source | Status |
|---|---|---|
| SageMaker Clarify foundation model evaluation runs on JumpStart models; `fmeval` supports models outside AWS; includes classification | https://docs.aws.amazon.com/sagemaker/latest/dg/clarify-foundation-model-evaluate.html | verified |
| Bedrock evaluation jobs support LLM-as-a-judge and bring-your-own inference responses for models outside Bedrock | https://docs.aws.amazon.com/bedrock/latest/userguide/evaluation-judge.html | verified |
| Bedrock Custom Model Import does not list Gemma | https://docs.aws.amazon.com/bedrock/latest/userguide/model-customization-import-model.html | verified |

## What it changed

1. Training stays on SageMaker spot for Gemma 4 E4B; the adapter is stored in S3.
2. Hosting moves to a Fireworks on-demand deployment, created for an evaluation or serving
   burst and deleted after.
3. The export for Fireworks is `messages` only, with a sidecar of ids and labels.
4. Scoring is deterministic accuracy against known labels; Bedrock LLM-as-a-judge with
   bring-your-own responses is optional for generative tasks.
