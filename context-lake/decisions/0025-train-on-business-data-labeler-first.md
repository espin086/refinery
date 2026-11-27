# 0025. Training on a business's own data: a tuned Gemma labeler first, scored against Claude, hosted on SageMaker

**Status:** proposed · **Date:** 2026-11-22 · **Issue:** [#30: Plan: no measured answer to whether a Gemma model trained on a business's own data beats Claude on cost and quality](https://github.com/espin086/refinery/issues/30) · **Change:** [0006-business-model-bake-off](../../openspec/changes/0006-business-model-bake-off/proposal.md)
**Amends:** [ADR 0017](0017-training-on-sagemaker-spot-hosting-on-fireworks.md) decision 5 (no SageMaker endpoints), [ADR 0024](0024-selling-and-hosting-models.md) decision 4 (Fireworks hosts every model), [ADR 0021](0021-pre-labels-classifier-models-vs-llms.md) (adds a tuned Gemma to its bake-off)

## Context

The brokerage plans to sell trained models and hosted model access, not only data ([ADR 0022](0022-four-products-one-rights-chain.md)). That product rests on one claim nobody has measured: that a small open model trained on a business's own cleaned records can do that business's task as well as a frontier model, at a fraction of the running cost. If the claim fails, the model products are not worth building.

Where things stand on 2026-11-22:

- **Cleaning is complete.** PII redaction runs on AWS with precision 0.930 and recall 0.843 on held-out labeled data ([methodology](../../docs/reports/2026-11-22-pii-redaction-methodology.md)).
- **Training and evaluation code exists but has never run in the cloud.** A first local run on a laptop is recorded under "Early local measurements" below. `refinery train run` fine-tunes Gemma 4 E4B with QLoRA on SageMaker spot ([ADR 0013](0013-gemma-fine-tuning-on-aws.md), runbook 06). `refinery eval run` scores a tuned model against Gemini and optionally Claude on Bedrock ([ADR 0018](0018-evaluation-frontier-comparison-and-cost-report.md), runbook 09).
- **No labeled business dataset has been chosen** beyond the PoC pool, whose labels are PII spans, not business decisions.
- **Bedrock access is denied in the `poc` account** (new-account hold), so a Claude column through Bedrock cannot run today.

"Train" here means fine-tuning a released Gemma model with a small adapter (QLoRA), not pre-training a model from scratch. Pre-training would cost thousands of GPU-hours and is not considered.

The owner asked five questions. Each is answered below, then the decision.

## 1. Labeler or chatbot first

| | Labeler: put a message in one of N fixed categories | Chatbot: write an answer in free text |
|---|---|---|
| How it is scored | Accuracy and macro F1 against known answers; no judge | Needs a judge model or people; scores move with the judge |
| Public test data | Real customer messages with fixed labels and a fixed test split exist (Banking77) | The public answer sets are templated, so a tuned model learns the template and a judge rewards it |
| Where a small tuned model is strongest | Narrow, fixed-label tasks: published studies find fine-tuned small models beat zero-shot frontier models on text classification ([arXiv 2406.08660](https://arxiv.org/pdf/2406.08660), cited in ADR 0021) | Open-ended answers, where frontier models are strongest |
| Where it goes in software | A routing, triage or tagging decision inside an application: one call, a few output tokens | A user-facing assistant with safety, tone and hallucination risk |
| Risk of a misleading win | Low | High |

**The first model is a labeler.** The decision models the owner described, ones that sit inside software, are labelers. A chatbot is phase 2, on the same pipeline, once the labeler result is in.

## 2. Which labeled business data

All read from the Hugging Face API on 2026-11-22.

| Dataset | License | Size | Labels | Use |
|---|---|---|---|---|
| [`PolyAI/banking77`](https://huggingface.co/datasets/PolyAI/banking77) | CC-BY-4.0 | 10,003 train, 3,080 test | 77 intents on real-style customer banking messages | **Primary.** Fixed test split, commercial use allowed, and many categories, which is where prompting a general model is hardest |
| [`bitext/Bitext-customer-support-llm-chatbot-training-dataset`](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset) | CDLA-Sharing-1.0 | 26,872 | 27 intents, 11 categories, plus a written answer | Second labeler test, matched to the PoC's support-ticket type; the chatbot phase |
| [`bitext/Bitext-retail-banking-llm-chatbot-training-dataset`](https://huggingface.co/datasets/bitext/Bitext-retail-banking-llm-chatbot-training-dataset) | CDLA-Sharing-1.0 | 25,545 | intents, categories, answers | Chatbot phase |
| [`bitext/Bitext-retail-ecommerce-llm-chatbot-training-dataset`](https://huggingface.co/datasets/bitext/Bitext-retail-ecommerce-llm-chatbot-training-dataset) | CDLA-Sharing-1.0 | 44,884 | intents, categories, answers | Chatbot phase |
| `Tobi-Bueck/customer-support-tickets` | CC-BY-NC-4.0 | 61,765 | queue, priority, type, tags | **Not used.** Non-commercial license |

Two cautions:

- **Leakage.** 2,500 Bitext customer-support records are already in the PoC pool. They are excluded from any Bitext test set by content hash, the same way Nemotron train records were excluded from the PII result.
- **Ceiling.** Bitext data is template-generated, so every method may score near 100 percent on it. Banking77 is the test that separates methods.

Data goes through the Refinery pipeline like a supplier's upload (intake, cleaning, publish), so the run proves the whole product path, not only training.

## 3. Which Claude model to compare against

The comparison is cheap at this size. Scoring the 3,080 Banking77 test records by batch, at list prices and the token assumptions under "Cost", costs:

| Claude model | Zero-shot, batch | Extra if it thinks 200 tokens per record | Few-shot (231 examples in a cached prefix) |
|---|---|---|---|
| Haiku 5.5 | USD 0.11 | USD 0.15 | about USD 1.60 |
| Sonnet 5.5 | USD 2.16 | USD 3.08 | USD 2.09 |
| Opus 5.5 | USD 4.31 | USD 6.16 | USD 4.19 |
| Fable 5.2 | USD 8.62 | USD 12.32 | USD 5.30 |

Token spend is not the constraint; credibility is. **Compare against Opus 5.5 as the quality ceiling and Haiku 5.5 as the cost bar.**

- **Opus 5.5** is the most capable model at the Opus price (USD 4 in, 20 out per million tokens). A tuned 4-billion-parameter model that beats it on the business's own task is the claim worth selling. Fable 5.2 costs twice as much, and beating Opus is already the headline.
- **Haiku 5.5** is the price the tuned model has to beat to be worth hosting. At USD 0.10 in and 0.50 out per million tokens it costs USD 70 per million labeling calls on demand, USD 35 by batch.
- **Sonnet 5.5** runs as an optional middle column; it adds little to either claim.
- **Fairness.** Each Claude model is scored zero-shot and few-shot (three examples per label in a cached prefix). Winning only against zero-shot prompting would not convince a buyer who knows prompting.
- **Thinking.** Opus 5.5 cannot turn thinking off; it runs at effort `low`, and its thinking tokens are counted in its cost. Haiku 5.5 runs with thinking off.

Realistic expectation: published results make a tuned model's win over zero-shot frontier prompting on a narrow 77-way task plausible. A win over few-shot Opus is not assured, and that is the measurement this plan buys.

## 4. Cost: batch and live

**Prices,** read 2026-11-22. Claude: Anthropic list prices from the Claude API reference (USD per million input and output tokens: Haiku 5.5 0.10 and 0.50, Sonnet 5.5 2 and 10, Opus 5.5 4 and 20, Fable 5.2 8 and 40; batch half price; cache reads 0.10 for Sonnet, 0.20 for Opus and Fable). Bedrock rates were not read; Anthropic's pricing page says Bedrock regional endpoints carry a 10 percent premium (read 2026-11-21, ADR 0021). SageMaker, us-west-2, from the AWS Price List API: `ml.g6.xlarge` (one NVIDIA L4, 24 GB) USD 1.1267 an hour for hosting, batch transform and async inference; `ml.g5.2xlarge` USD 1.515; `ml.g6e.xlarge` USD 2.6054; `ml.inf2.xlarge` USD 0.99 for hosting. Fireworks H100: USD 8.00 an hour (`prices.toml`, read 2026-11-20).

**Assumptions, all class A** (none measured; the bake-off measures them):

| Parameter | Value | Tested range |
|---|---|---|
| Claude labeler prompt | 650 tokens: instructions and 77 label names (610, cacheable) plus the message (40) | 400 to 1,000 |
| Claude labeler answer | 10 tokens | 5 to 20 |
| Tuned Gemma prompt | 60 tokens: the labels are learned, not listed | 40 to 120 |
| Tuned Gemma throughput on one L4 with vLLM | 100 records a second | 25 to 250 |
| Chatbot turn | 500 tokens in, 200 out | |
| Gemma generation throughput on one L4 | 300 to 1,000 output tokens a second, batched | |

**Labeling, per million records:**

| Method | On demand | Batch | Note |
|---|---|---|---|
| Opus 5.5 | USD 2,800 | USD 1,400 | USD 6,800 on demand if it thinks 200 tokens a record; USD 482 with the label list cached |
| Sonnet 5.5 | USD 1,400 | USD 700 | USD 241 with caching |
| Haiku 5.5 | USD 70 | USD 35 | |
| Tuned Gemma, SageMaker Batch Transform on `ml.g6.xlarge` | | USD 1.25 to 12.50, plus about USD 0.28 to start each job | Nothing runs between jobs |
| Small encoder classifier on Lambda (ADR 0021) | about USD 1 | | Not generative; cannot become a chatbot |

**Live API, fixed cost per month:**

| Setup | USD a month | Notes |
|---|---|---|
| SageMaker real-time, one `ml.g6.xlarge` | 822 | One instance has no failover |
| Same, two instances | 1,645 | The minimum for a paid API |
| SageMaker real-time, one `ml.inf2.xlarge` | 723 | Needs Neuron compilation; Gemma 4 support unverified |
| Fireworks, one H100 kept running | 5,840 | Sized for much larger models |

At the assumed throughput one L4 serves far more than any early customer sends, so the live cost is the fixed monthly fee. **Break-even against Claude on demand, monthly labeling calls:**

| Against | One instance | Two instances |
|---|---|---|
| Opus 5.5 | 0.29 million | 0.59 million |
| Sonnet 5.5 | 0.59 million | 1.17 million |
| Haiku 5.5 | 11.75 million | 23.5 million |

**Chatbot, per million turns:** Opus 5.5 USD 6,000, Sonnet 5.5 USD 3,000, Haiku 5.5 USD 150, tuned Gemma on one L4 USD 63 to 209 of instance time.

What follows:

- **Batch beats every Claude option on cost** once a model is trained, and Batch Transform keeps zero idle cost ([ADR 0001](0001-aws-serverless-zero-idle-cost.md)).
- **A live API beats Opus and Sonnet at a few hundred thousand calls a month, but needs about 12 million a month to beat Haiku.** The live product's case against Haiku is accuracy on the business's task, privacy (records never leave our account) and a fixed price, not cost per call.
- **One instance can carry many businesses.** vLLM serves many LoRA adapters on one base model, so one endpoint can host a separate tuned model per customer and the USD 822 to 1,645 a month is shared. This is the lever that makes the live product pay.

## 5. Where Gemma runs

- **Batch:** SageMaker Batch Transform on `ml.g6.xlarge`, in our account, next to the data. It starts, runs and stops, so it fits zero idle cost without an exception.
- **Live:** a SageMaker real-time endpoint on `ml.g6.xlarge`, behind the gateway in ADR 0024 decision 5, serving the base model plus one adapter per customer. Two instances once a customer pays. For a model of this size an L4 hour costs one seventh of a Fireworks H100 hour; whether Fireworks offers a smaller GPU was not checked.
- **Fireworks** stays the host for models of 12 billion parameters and up, where an L4 is too small.
- **Inferentia (`inf2`)** is a later cost step, once Gemma 4 is confirmed to compile.

## Early local measurements (2026-11-23)

Measured on one Apple laptop (MLX for Gemma, PyTorch on the CPU for the encoder), outside the Refinery
pipeline, on the public Banking77 split: 10,003 training records, all 3,080 test records. Raw outputs are
in the local trial logs (`refinery-trial-logs/bakeoff/runs/`), not in the repo.

| Method | Untrained | Trained on the 10,003 labels | Throughput |
|---|---|---|---|
| ModernBERT-base | 0.757 (5 nearest neighbours, raw embeddings) | **0.936** (fine-tuned, 3 epochs, 1,566 s) | 92 records a second, CPU |
| Gemma 4 E4B (4-bit), LoRA rank 8 on 16 layers, 2,400 iterations, batch 4, lr 1e-4 | 0.621 | **0.814** (about 1 h 43 min; final validation loss 0.062) | 0.6 untrained, 2.27 tuned, records a second |
| Laya 0.5.2, 0.8B reader | 0.456 (500-record sample) | **0.876** (learned from all 10,003 labels in 3 h 25 min, laptop GPU) | 0.44 untrained (CPU), 1.78 learned (GPU), records a second |
| bge-base-en-v1.5 + 5 nearest neighbours (vector-search stand-in) | **0.939** | not needed | CPU, 5 min to embed |
| Claude Haiku 5.5, zero-shot | 0.711 | | USD 0.28 for 3,080 records |
| Claude Sonnet 5.5, zero-shot | 0.821 | | USD 17.10 for 3,080 records |

All on the full 3,080-record test set unless stated. **Claude was scored through the local Claude Code CLI until Bedrock access to Claude is granted in the `poc` account,** and is to be re-run through Bedrock then. Full write-up, human-labeler estimates and the vector-search comparison: [2026-11-23-labeling-bakeoff-local-results.md](../2026-11-23-labeling-bakeoff-local-results.md).

- **The encoder check in decision 4 is met in the encoder's favour:** it beats tuned Gemma by 12.2
  points, not merely within 1. On this evidence the labeler product ships the encoder, and Gemma is
  kept for work that needs generation.
- **Gemma's errors include format failures:** 97 of 3,080 answers (3.1 percent) were not one of the 77
  labels; accuracy on the remaining 2,983 is 0.841. Constrained decoding or a label-only output head
  would remove that class of error. Hyperparameters were not searched.
- **Not yet measured:** Claude Opus, Claude through Bedrock, few-shot Claude, the SageMaker pipeline path, and Bitext. These figures
  are one run each and do not replace the pass thresholds' measurements.
- Earlier smoke runs of base Gemma on 5 and 8 records are too small to report and are not used.
- **A vector lookup matches the fine-tuned encoder** (0.939 against 0.936): with this many labels, training is one of two ways to use them, and the labels are what carry the accuracy.
- **Untrained Sonnet costs about USD 5,550 per million labels** at the measured 1,350 input tokens a record (the full label list), not the 650 assumed under "Cost"; the cost tables above use the assumption and are not yet corrected.

## Decision

1. **The first business model is a labeler.** A chatbot follows on the same pipeline as phase 2.
2. **Banking77 is the primary test,** with Bitext customer support as the second; both go through the Refinery pipeline as a supplier upload. Datasets with non-commercial licenses are not used.
3. **The bake-off compares five methods on the same held-out records:** tuned Gemma 4 E4B (QLoRA), a small encoder classifier (ADR 0021), Claude Opus 5.5, Claude Haiku 5.5, and optionally Claude Sonnet 5.5. Each Claude model runs zero-shot and few-shot.
4. **Pass thresholds:**
   - *Quality claim:* tuned Gemma's accuracy beats few-shot Opus 5.5 on the Banking77 test, with a paired test (McNemar) significant at 5 percent. A tie or a loss is reported as such.
   - *Business case:* tuned Gemma comes within 1 accuracy point of the best Claude method, at under one tenth of Haiku 5.5's batch cost per million records, measured.
   - *Encoder check:* if the encoder matches Gemma within 1 point, the labeler product ships the encoder, and Gemma is kept for tasks that need generation.
5. **Batch runs on SageMaker Batch Transform; the live API on a SageMaker real-time endpoint with one adapter per customer.** This amends ADR 0017 decision 5 and ADR 0024 decision 4 for models up to about 8 billion parameters. The live endpoint is an hourly-billed resource and falls under ADR 0024's exception: it exists only while a paid license covers it.
6. **When a business has no labels,** labels come from the fixed human audit set ([ADR 0026](0026-economics-of-deidentification-and-labeling.md), labeled in the self-hosted tool of [ADR 0027](0027-human-labeling-after-the-clouds-left.md)), topped up by Opus-generated labels that people spot-check. Claude-generated labels train a model only after counsel confirms Anthropic's terms allow it (open question below).
7. **Every model passes the release gate in ADR 0024,** memorization test included, before it is sold or hosted.

## Other things that add value

- **A confidence cascade.** The tuned model labels the records it is sure of and sends the rest to Claude or a person. At 90 percent handled locally, Claude costs fall by ten times with little loss of accuracy. The threshold is set on held-out data and recorded.
- **Calibrated confidence.** ADR 0021 found an LLM's stated confidence runs high. A trained model's probabilities can be calibrated, which makes the cascade and the human-review routing honest.
- **Per-business adapters.** Each customer's adapter is small (tens of megabytes) and trains in about an hour, so a customer can have its own model retrained on a schedule, with its own evaluation file, without a separate endpoint.
- **The cleaning stage is the moat.** The model trains on surrogate-replaced records, so the weights hold no supplier's real names or numbers. The memorization test checks it.

## Options considered

| Option | Why not, or not yet |
|---|---|
| Chatbot first | Scoring needs a judge, public answer sets are templated, and frontier models are strongest at free text |
| Compare against Fable 5.2 | Twice Opus's price; beating Opus is already the claim |
| Compare against Haiku 5.5 only | Cheap, but a win over the smallest model does not show quality |
| Pre-training a model | Thousands of GPU-hours; fine-tuning a released model is enough for a narrow task |
| Host live on Fireworks H100 | USD 5,840 a month for one GPU sized for much larger models |
| SageMaker Serverless Inference | CPU only; too slow for a generative model |
| Larger Gemma (12B) | Needs `ml.g6e.xlarge` at USD 2.6054 an hour; tried only if E4B fails the quality claim |

## Consequences

- **Cost of the plan's measurements:** about USD 30 to 60 in total, mostly the Opus columns on two test sets. Two QLoRA runs at about USD 1.50 an hour each, all Claude columns by batch, one Batch Transform job, and a real-time endpoint test of an hour or two.
- **The model products get a go or no-go number** before any selling or gateway work is built.
- **SageMaker endpoints enter the architecture,** bounded by ADR 0024's paid-license rule.

## Unverified

- Gemma 4 E4B on vLLM on an L4, and its throughput: assumed, not measured.
- SageMaker's vLLM container (LMI) and Gemma 4 support; the repo's own pinned vLLM image may be needed.
- Gemma 4 on Inferentia.
- Bedrock's Claude rates and Claude 5.x availability on Bedrock in us-west-2.
- Spot training discount for these instances: the Price List API returned the on-demand rate for "Spot Training".
- The Gemma 4 license page (ADR 0013 noted it unread).
- Whether CDLA-Sharing-1.0 places duties on a model trained on the data, as opposed to redistributed data.

## Open questions

1. **Anthropic's terms on using Claude outputs to train a model** (decision 6). Not read in this session. Counsel, before any Claude-labeled training set.
2. **Claude access for the bake-off:** Bedrock is denied in the `poc` account. Wait for the hold to clear, or score Claude through the Anthropic API with a key, which needs the grant use `external-model` (the PoC grants have it).
3. **Does a paying customer exist** for the live API? The break-even says the endpoint should not run until one does.
