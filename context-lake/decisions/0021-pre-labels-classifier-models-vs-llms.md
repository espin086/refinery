# 0021. Pre-labels for simple tasks: a small classifier model or an LLM

**Status:** proposed · **Date:** 2026-11-21 · **Issue:** [#9](https://github.com/espin086/refinery/issues/9)
**Amends:** [ADR 0006](0006-labeling-on-aws-services.md), which chose a mid-size Claude model on Bedrock for every pre-label.

## Context

The first labeling task is simple: put a short support message into one of 13 categories
(`src/refinery/dataset_types/support_tickets/policy.py`). ADR 0006 sends every clean record
to a mid-size Claude model for that. The owner asked whether a hosted open-source
classifier would be easier and cheaper, and how the two compare on speed and quality.

Two kinds of model can do this job:

- **A classifier model** (an encoder such as DeBERTa or ModernBERT, about 100 to 400 million
  parameters). It reads the text once and outputs a probability for each label. It cannot
  write text. It either needs labeled examples to train on, or is a "zero-shot" variant that
  takes the label names as input.
- **An LLM** (Claude, Gemini, Gemma). It reads a prompt with the label list and writes the
  answer. It needs no training data, only a prompt.

One fact about today's code matters here. The pipeline sends a record to a person when the
model's confidence is below a threshold, and that confidence is a number the LLM writes about
its own answer (`prelabel_prompt` in `src/refinery/dataset_types/_common.py` asks for
`"confidence": <0 to 1>`). The whole human workload is steered by that number.

Nothing below was measured in this repository. Hugging Face was not reachable from the
session that wrote this record, so no model was run. The numbers are from the cited sources
or are arithmetic on stated assumptions.

## What the sources say

All read 2026-11-21.

| Question | Finding | Source |
|---|---|---|
| Quality, with training data | Fine-tuned encoders reach competitive and often better macro F1 than zero-shot and few-shot LLM prompting on standard topic and sentiment sets (IMDB, SST-2, AG News, DBPedia) | [arXiv 2602.06370](https://arxiv.org/abs/2602.06370) |
| Quality, with training data | Fine-tuned small models, DeBERTa-v3 among them, beat zero-shot GPT-4 and Claude Opus across text classification tasks | [arXiv 2406.08660](https://arxiv.org/pdf/2406.08660) |
| Speed and cost | The same benchmark puts encoders at one to two orders of magnitude lower latency and cost than LLM prompting, and recommends LLMs as one part of a hybrid | [arXiv 2602.06370](https://arxiv.org/abs/2602.06370) |
| Few examples | SetFit with 8 labeled examples per class is reported competitive with fine-tuning on thousands; 0.87 accuracy on AG News in a tutorial. Authors' figures, no LLM comparison | [SetFit paper](https://arxiv.org/pdf/2209.11055), [Hugging Face blog](https://huggingface.co/blog/setfit) |
| No examples | GLiClass, a zero-shot classifier, is claimed by its authors to match cross-encoder quality at about ten times the speed. No independent comparison with LLMs was found | [arXiv 2508.07662](https://www.arxiv.org/pdf/2508.07662), [GLiClass repository](https://github.com/Knowledgator/GLiClass) |
| Encoder choice | In a controlled comparison DeBERTa-v3 was more accurate and ModernBERT clearly faster to train and run. French data, so indicative only | [arXiv 2504.08716](https://arxiv.org/abs/2504.08716) |
| Confidence | An LLM's stated confidence tends to run high. A classifier trained on labels outputs probabilities that can be calibrated with a standard method. One study measured a calibration error of 0.403 for the LLM and 0.228 for a BERT model trained from it | [arXiv 2410.06707](https://arxiv.org/html/2410.06707v1), [arXiv 2605.11954](https://arxiv.org/pdf/2605.11954) |

Gaps: no source compares these models on support-ticket categories, on current small LLMs,
or on cleaned text with surrogate names in it. Zero-shot classifier quality against an LLM
is unknown.

## Cost per million records

Assumption: 300 input tokens and 15 output tokens per record for the LLM (the prompt, the 13
labels and one short message). That is an estimate, not a measurement.

| Option | Rate | Per 1M records | The 5,882-record PoC |
|---|---|---|---|
| Mid-size Claude, on demand (today's placeholder in `prices.toml`) | USD 3.00 in, 15.00 out per 1M tokens, unverified | USD 1,125 | USD 6.62 |
| Claude Haiku 4.5, batch | USD 0.50 in, 2.50 out ([Claude pricing](https://platform.claude.com/docs/en/about-claude/pricing), read 2026-11-21) | USD 187.50 | USD 1.10 |
| Claude Haiku 5.5, batch | USD 0.05 in, 0.25 out (same page, same date) | USD 18.75 | USD 0.11 |
| Classifier in a Lambda function, CPU | USD 0.0000166667 per GB-second (unverified); assumes 30 ms per record at 2 GB, unmeasured | about USD 1 | under USD 0.01 |

The Claude rates are Anthropic's list prices. The same page says Bedrock regional endpoints
carry a 10 percent premium and that Bedrock's own page is authoritative; the Bedrock rates
were not read.

Two things follow. A smaller LLM in batch mode already removes most of the cost, with no new
model to host. And at pilot volume every option costs less than one hour of a labeler's
time, so cost only decides the question in the tens of millions of records.

## Decision

1. **The pre-label model becomes a per-task choice between two adapters** behind the existing
   `PreLabeler` port: the LLM adapter and a new classifier adapter. Neither is the default
   for every task.
2. **A new task starts on an LLM.** With no labeled examples there is nothing to train a
   classifier on. The LLM for a simple task is the smallest one that passes the bake-off,
   in batch mode, not a mid-size model.
3. **A task moves to a classifier once it has labels and the classifier wins.** The labels
   come from work the pipeline already does: the human-verified audit set, plus the LLM's
   labels on the rest. The switch happens when, on a held-out human-verified set, the
   classifier's accuracy is within one point of the LLM's and its calibration error is lower.
4. **Routing to people uses the classifier's probability when a classifier is in use.**
5. **Classifiers run inside AWS with no idle cost**, first as a Lambda container on CPU.
   Weights come in through the same supply-chain rules as Gemma (CONTRACTS section 20):
   official publisher, pinned revision, safetensors only, one verified copy in S3.
6. **A bake-off on the PoC data settles the numbers before any adapter is written.** It
   replaces the model choice in task 5.3 of change 0001.

## The bake-off

Data: the Bitext support pool already used by the PoC, which carries known categories.
Candidates:

| Candidate | Needs labels |
|---|---|
| Mid-size Claude (today) | No |
| Smallest current Claude Haiku, batch | No |
| Gemma, the base the platform already fine-tunes | No |
| GLiClass, zero-shot | No |
| A natural-language-inference zero-shot model (`bart-large-mnli`) | No |
| SetFit, 8 and 64 examples per class | A few |
| DeBERTa-v3-base and ModernBERT-base, fine-tuned on LLM labels and on human labels | Yes |
| Any model the owner names | |

Measures, each on the same held-out records: accuracy and macro F1 against the known
category; calibration error; the share of wrong labels that fall under the confidence
threshold (this is what the human slice buys); records per second; cost per million
records. Results go in the PoC report and back into this record.

## Options considered

| Option | Why not, or when |
|---|---|
| Keep a mid-size Claude model for everything | Simplest, and right for tasks that need reading comprehension. For a 13-way category it is the most expensive option by one to two orders of magnitude and its confidence is self-reported |
| Switch to a smaller LLM only | Most of the saving with a one-line change. Does not fix confidence, and stays slower than a classifier. It is step 2 of the decision |
| Zero-shot classifier only (GLiClass, NLI) | No training data and very cheap, but quality against an LLM is unproven. In the bake-off |
| Fine-tuned classifier from day one | Best speed and cost, but needs labels that do not exist for a new task, and a trained model per task and per label change |
| Amazon Comprehend custom classification | ADR 0006 rejected it: billed training and inference, and a classifier per task anyway |
| A classifier on an outside host (Hugging Face endpoints, Fireworks) | Sends clean text to another provider, which needs the grant use `external-model`. Whether Fireworks serves encoder classifiers is unverified |
| A SageMaker real-time endpoint | Bills by the hour; breaks [ADR 0001](0001-aws-serverless-zero-idle-cost.md) |

## Consequences

- **Cost:** falls for simple tasks under every branch of the decision. Nothing new bills
  while idle.
- **Throughput:** a classifier labels a shard in the same Lambda fan-out as de-identification
  and is not bound by Bedrock quotas. The first limit becomes Lambda concurrency
  ([ADR 0010](0010-throughput-targets-and-scaling.md)).
- **Quality risk:** a classifier trained on LLM labels inherits the LLM's consistent mistakes.
  The random audit sample from ADR 0006 still applies, and training on the human-verified
  set is one of the bake-off arms for this reason.
- **More to maintain:** a trained model per task, retrained when the label list changes. The
  model id and version are already recorded on every judgment, so the ledger shows which
  model produced which label.
- **Dataset types:** a plugin keeps its prompt and gains an optional classifier reference.
  A task that needs judgment, extraction or free text stays on an LLM.
- **PII boundary and tenants:** unchanged. Both adapters read clean text only. A classifier
  trained on one supplier's records is used for that supplier unless every grant allows
  pooling ([ADR 0015](0015-tenant-isolation.md)).

## Revisit when

The bake-off is in (accept, change or withdraw this record on its numbers), a task's label
list changes often enough that retraining costs more than prompting, or a small LLM's batch
price falls below the cost of keeping classifiers trained.
