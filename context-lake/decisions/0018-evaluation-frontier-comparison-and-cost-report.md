# 0018. Evaluation, frontier-model comparison and the end-to-end cost report

**Status:** proposed · **Date:** 2026-11-20

## Context

The proof of value is not complete without comparing the fine-tuned model to a frontier model
on quality and cost. The owner asked how scoring works, whether SageMaker offers an ephemeral
LLM evaluation job or LLM-as-a-judge, and for a final report of what cleaning, labeling,
training and serving cost and what the training saves.

## Decision

1. **Score against known answers.** Accuracy, macro F1 and a confusion matrix on the same
   held-out records for: base Gemma and tuned Gemma (inside the ephemeral training job), the
   tuned Gemma on its Fireworks deployment, and Gemini (`gemini-3.8-flash` by default) through
   its API; optionally Claude on Bedrock. Same prompt, temperature 0; latency and tokens recorded.
2. **LLM-as-a-judge is optional**, for generative tasks only: an Amazon Bedrock evaluation job
   with bring-your-own responses and a Claude judge (Bedrock documents both). SageMaker Clarify
   (`fmeval`) also supports classification evaluation but adds nothing over our deterministic
   scorer for this task.
3. **API keys** for Gemini and Fireworks live in SSM Parameter Store SecureString parameters
   (no monthly fee), entered at a hidden prompt.
4. **The cost report** (`refinery report build`) combines measured usage x a sourced price table
   with AWS Cost Explorer actuals by tag, and shows cost per stage, cost per 1M requests on
   Fireworks versus Gemini at measured throughput and tokens, monthly cost at a projected
   volume, savings, and accuracy beside each. `refinery report draft` writes a narrative with a
   Claude model on Bedrock, or a prompt for Claude locally.
5. **Governance:** sending cleaned records to Gemini or Fireworks needs the grant use
   `external-model`.

## Consequences

The comparison is reproducible (same records, prompt and seed) and every number in the report
traces to a measurement or a dated price. Gemini prices change on 2027-01-01, so the report
shows both.
