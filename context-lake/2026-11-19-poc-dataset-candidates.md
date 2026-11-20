# Proof-of-concept dataset: candidates and choice

**Date:** 2026-11-19 · **Sources:** Hugging Face dataset API and dataset cards, fetched
2026-11-19. Kaggle was not searched: its API needs credentials this session did not have.

## Why this page exists

The pipeline has to be proven end to end before a real supplier's data goes near it. That
needs a public dataset that looks like business records, contains personal information to
remove, and carries ground truth so that de-identification recall and label quality can be
scored exactly instead of estimated.

## What the PoC dataset must have

1. Business text: emails, invoices, tickets, forms, notes.
2. Personal information with span-level ground truth, to score the recall gate exactly.
3. A field usable as a label, to score model pre-labels and to give Gemma a tuning task.
4. A license that allows commercial use and derivatives.
5. No real people, so a PoC mistake harms nobody.
6. A held-out split.

## Candidates

| Dataset | Size | Languages | License | Ground truth | Verdict |
|---|---|---|---|---|---|
| [nvidia/Nemotron-PII](https://huggingface.co/datasets/nvidia/Nemotron-PII) | 100,000 records, 50,000 train and 50,000 test | English | CC BY 4.0, card states ready for commercial use | Character spans for 55+ PII and PHI types; `domain`, `document_type` and `document_format` fields; 50+ industries; structured and unstructured documents | **Chosen** |
| [gretelai/synthetic_pii_finance_multilingual](https://huggingface.co/datasets/gretelai/synthetic_pii_finance_multilingual) | 55,940 records | English, French, German, Dutch, Spanish, Italian | Apache-2.0 | PII spans; `document_type`; finance documents | **Second**, for non-English detectors |
| [bitext/Bitext-customer-support-llm-chatbot-training-dataset](https://huggingface.co/datasets/bitext/Bitext-customer-support-llm-chatbot-training-dataset) | 26,872 question and answer pairs | English | CDLA-Sharing-1.0 | 27 intents in 10 categories; placeholders instead of PII | **Third**, for the `support-tickets` plugin and label agreement. No PII ground truth |
| ai4privacy/pii-masking-300k and 400k | 100 thousand to 1 million | Six languages | Listed as "other" | PII spans | Not used until the license text is read |
| Isotonic/pii-masking-200k | 209,261 records | Four languages | CC BY-NC 4.0 | PII spans | Rejected: non-commercial |

## Why Nemotron-PII

- It meets all six requirements, and its mix of structured and unstructured business
  documents across industries is the closest public match to the six source families in the
  [market reference](2026-11-19-market-reference-operating-data-broker.md).
- Span ground truth turns the recall gate into an exact measurement: after
  de-identification, search the clean zone for every original span value. A hit is a miss.
- `document_type` and `domain` give a label task with known answers, so model pre-label
  accuracy and human and model agreement can be scored without paying labelers to create
  truth. A small human verification job still runs to exercise Ground Truth.
- The 50,000-record test split is the held-out set for the Gemma evaluation.

## How it is used

| Stage | PoC use | Pass measure |
|---|---|---|
| Ingest | Loaded as supplier `poc-synthetic` with a self-issued grant that records the CC BY 4.0 license | Run starts, lineage complete |
| De-identify | Detector chain on `text`; `spans` held back as truth | Recall and precision per entity type; zero original span values in the clean zone above the threshold |
| Surrogates | Same entity value across records | Same surrogate every time |
| Pre-label | Predict `document_type` from clean text | Accuracy against the field |
| Human labels | At least 5,000 records: 500 by the owner (private tier, the audit set) and at least 4,500 through Mechanical Turk with 3 workers each. That is 13,500 crowd judgments, about 170 worker-hours at an assumed 80 per hour, spread across many workers; the owner's 500 take about 6 hours | Accuracy per tier against `document_type`; at least 5,000 records published at the `human-verified` tier |
| Publish | Version `poc-business-documents@2026.12.0`, at least 5,000 records at the `human-verified` tier and the rest `model-labeled` | `refinery dataset verify` passes; card credits the source dataset |
| Train | QLoRA on `gemma-4-E4B-it`, task: clean document to `domain` and `document_type` | Tuned accuracy on the test split above base accuracy |
| Throughput | Records resampled to 1 GB of text | Clean within 15 minutes; measured characters per second |

## Limits to keep in mind

- Synthetic personal information is more regular than real business text. Recall measured
  here is an upper bound on what a real archive will show.
- English only. The Gretel set covers five more languages.
- 100,000 records is far below the 100 GB target workload, so throughput is tested on
  resampled data, which measures the pipeline and not data variety.
- CC BY 4.0 requires attribution. The PoC version stays internal and its dataset card
  credits NVIDIA and links the license. It is never sold.
