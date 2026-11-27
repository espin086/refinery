# Labeling bake-off on Banking77: trained and untrained models, frontier models, vector search and human labelers

**Date:** 2026-11-23 · **Issue:** [#30: Plan: no measured answer to whether a Gemma model trained on a business's own data beats Claude on cost and quality](https://github.com/espin086/refinery/issues/30) · **Decision:** [ADR 0025](decisions/0025-train-on-business-data-labeler-first.md) · Local measurements and desk research, not the cloud bake-off the ADR plans.

## Why this note exists

The model products in [ADR 0022](decisions/0022-four-products-one-rights-chain.md) assume that a business gains from training a model on its own cleaned and labeled records. A buyer has cheaper alternatives: prompt a frontier model, put its history in a vector database, or pay people to label. This note puts all of them on the same 3,080 held-out records so the value of training, and of the labeled data behind it, can be read off one table.

**In one line:** labeled data is what buys accuracy. Every method that used the 10,003 labeled training records reached 81 to 94 percent, and training added 18 to 42 points to each open model; the best method without them reached 82 percent at about USD 5,550 per million labels. With that many labels, a well-chosen embedding model with nearest-neighbour search matches a fine-tuned classifier, so training a model is not the only way to cash in on clean labels.

## Setup

- **Data:** [`PolyAI/banking77`](https://huggingface.co/datasets/PolyAI/banking77) (CC-BY-4.0), 77 intents, 10,003 train and 3,080 test records. Every method below is scored on the identical 3,080 test records unless stated.
- **Hardware:** one Apple laptop. Gemma on the GPU with MLX; ModernBERT, bge and Laya's learning step with PyTorch; Laya's full run on the GPU (MPS).
- **Claude:** scored through the local Claude Code CLI (`claude -p` with settings, hooks, MCP servers, tools and slash commands disabled, a one-line system prompt, one record per call), **because Bedrock access to Claude is still denied in the `poc` account.** The served model is recorded per call. To be re-run through Bedrock once access is granted. Cost is the CLI's reported list-price equivalent; usage was billed to a Claude subscription.
- **Zero-shot prompt:** the same for base Gemma, Haiku and Sonnet: the 77 label names, the message, "reply with the label only".
- Raw outputs: `refinery-trial-logs/bakeoff/runs/` on the laptop, not in the repo. Scripts: `eval_gemma.py`, `eval_claude_cli.py`, `knn_baseline.py`, `run_laya.py`, `train_encoder.py`.

## Results

| Model | Untrained | Trained on the 10,003 labels | Gain from training | Cost to label the 3,080 records |
|---|---|---|---|---|
| ModernBERT-base | 0.757 (5 nearest neighbours on raw embeddings) | **0.936** (fine-tuned, 3 epochs) | +17.9 points | laptop CPU, 33 s |
| Gemma 4 E4B, 4-bit | 0.621 (81 invalid answers) | 0.814 (LoRA rank 8, 2,400 iterations; 97 invalid) | +19.3 points | laptop GPU, 23 to 86 min |
| Laya 0.5.2, 0.8B reader | 0.456 (500-record sample) | **0.876** (learned from all 10,003 labels in 3 h 25 min on the laptop GPU; no weights changed) | +42.0 points | laptop GPU, 29 min |
| bge-base-en-v1.5 + nearest neighbours (vector-search stand-in) | **0.939** with k = 5 (0.931 with k = 1) | 0.930 with a logistic layer on the frozen embeddings | none needed | laptop CPU, 5 min to embed 13,083 records |
| Claude Haiku 5.5 | 0.711 (83 invalid) | not trained | | USD 0.28 |
| Claude Sonnet 5.5 | 0.821 (38 invalid) | not trained | | USD 17.10 |

Macro F1 tracks accuracy within 0.01 for every full-set run. Each figure is one run. Laya's trained score matches its authors' reported 0.875 on Banking77 with a 4B reader after 4,928 rows (self-reported, [Laya README and preprint](https://doi.org/10.20944/preprints202611.0781.v1)); here the default 0.8B reader learned from all 10,003. Laya also returns a calibrated probability, an abstain flag and a review route with every answer, which the other open models do not; those were not scored here.

**Cost per million labels at the measured token use** (about 1,350 input tokens a record, because the prompt lists all 77 labels; ADR 0025 assumed 650): Haiku about USD 90, Sonnet about USD 5,550, list price, on demand, no batch discount. Batch pricing halves both; caching the label list would cut more.

## Human labelers (desk research, no Banking77-specific study exists)

No published re-labeling, agreement or timing study of Banking77 was found. The figures are anchored on adjacent studies and are assumptions to test.

| Labeler | Accuracy, central (range) | Time per label | Cost per 1,000 labels | Class |
|---|---|---|---|---|
| One crowd worker | 0.65 (0.50 to 0.80) | about 30 s | USD 90 to 110 | A, anchored on [Gilardi et al. 2023, PNAS](https://pmc.ncbi.nlm.nih.gov/articles/PMC10372638) (crowd agreement about 56%) |
| One trained vendor annotator | 0.85 (0.75 to 0.92) | about 45 s (80 an hour) | USD 188 to 313 at USD 15 to 25 an hour, US | A; trained-coder agreement about 79% in Gilardi et al. |
| Majority of three trained annotators | 0.90 (0.85 to 0.94) | three passes plus adjudication of 10 to 15% | USD 600 to 1,000 | D from the single-annotator figure; errors cluster on the same ambiguous intents, so set below the independent-error 0.94 |
| GPT-4, few-shot, 2023 (for reference) | 0.845 to 0.877 micro-F1 on the same test set | seconds | USD 270 to 740 for the test set at 2023 prices | M, [Loukas et al. 2023, arXiv 2311.06102](https://arxiv.org/pdf/2311.06102) (preprint) |

**The answer key itself is noisy.** [Ying and Thomas 2022, "Label Errors in BANKING77"](https://aclanthology.org/2022.insights-1.19) flagged about 1,400 of the 10,003 training labels (14%) as possible errors; only 127 were flagged by both of their methods, and none were checked by people. The test set has not been re-labeled. The most problematic intents are the card-arrival group (`card_arrival`, `card_delivery_estimate`), the top-up group (`top_up_failed`, `top_up_reverted`, `pending_top_up`) and the transfer group (`transfer_not_received_by_recipient`, `balance_not_updated_after_bank_transfer`, `pending_transfer`). The dataset paper itself says some intents partly overlap ([Casanueva et al. 2020](https://arxiv.org/abs/2003.04807)). So scores near 0.94 against the shipped labels may be close to the ceiling, and a careful human can be marked wrong where the key is wrong. A fair human column needs an adjudicated re-label of a test sample.

**Proposed pilot (not approved):** two vendor annotators label 300 test records with timing logged, a third adjudicates; about USD 150 to 250. It replaces every assumption in the table above.

**Platform status, checked 2026-11-23:** Mechanical Turk closed on 2026-09-30 ([Carnegie Mellon notice](https://www.cmu.edu/research-compliance/human-subjects-research/documents/amazon-mturk-closure-information-website-1.pdf)). The AWS documentation says Ground Truth is no longer open to new customers ([AWS docs](https://docs.aws.amazon.com/sagemaker/latest/dg/sms.html)); the Carnegie Mellon notice reads as if the closure also removes Ground Truth's Mechanical Turk workforce while existing customers keep private and vendor workforces. ADR 0027's plan does not change.

## Vector database as a competitor

Measured above: with 10,003 labeled records, an open embedding model (bge-base) and nearest-neighbour voting reach 0.939, level with the fine-tuned classifier. Raw ModernBERT embeddings, which were not trained for similarity, reach only 0.757, so the choice of embedding model decides whether "we connected a vector database" works.

The typical stacks for a mid-sized business (Pinecone, Amazon OpenSearch, pgvector), their monthly cost at 100 thousand to 10 million records, and their build and maintenance hours are being researched; this section is updated when that research lands. No vector-database service was provisioned or called for this note.

## What this means for Refinery

- **The product is the clean labeled data, more than the model.** The two methods at about 94 percent both depend on the 10,003 correct labels. Without labels the best measured option is Sonnet at 0.821 and about USD 5,550 per million labels, and the human options cost USD 190 to 1,000 per thousand with estimated accuracy of 0.85 to 0.90.
- **Training pays when labels exist and volume is high.** A trained classifier or a vector lookup labels a million messages for compute cost only, against USD 90 (Haiku) to USD 5,550 (Sonnet) and 11 to 22 points less accuracy.
- **Who should train a model, and who should not,** depends on volume, label supply and maintenance capacity; the company-size analysis follows the vector-database cost research.

## Not proven

- Public data, short single-sentence messages, fixed labels: the easiest case for retrieval and for a small classifier. Real supplier records are longer and messier.
- One run per method; no confidence intervals reported.
- Claude through the CLI, not Bedrock; Opus not run.
- Human figures are assumptions until a pilot measures them.
