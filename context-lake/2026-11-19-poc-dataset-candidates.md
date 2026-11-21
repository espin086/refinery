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

## Does the support-ticket data reach the 5,000-label bar? (checked 2026-11-20)

No, not on its own. The owner set the bar at 5,000 human-labeled records and chose support
tickets as the first real dataset type, so the labeled set should be support data. Counted
from the parquet files on Hugging Face, one count per document (Nemotron-PII stores each of
its 100,000 documents as two text versions, 200,000 rows), dropping lookalikes such as weight
tickets, event ticket sales and harassment complaints:

| Use case | Source | Records | Has PII ground truth | Has a category label |
|---|---|---|---|---|
| Support tickets and service requests | Nemotron-PII, 17 document types | 909 | Yes | No |
| IT support tickets and support chat logs, English | Gretel finance | 1,715 | Yes | No |
| Customer complaints and feedback | Nemotron-PII, 15 document types | 758 | Yes | No |
| Same Gretel tickets and logs, 6 other languages | Gretel finance | 1,576 | Yes | No |
| Customer support requests | Bitext, 24,635 unique, 11 categories, 27 intents | up to 24,635 | No, placeholders instead of PII | Yes |

- **Tickets alone:** 909 + 1,715 = 2,624 English records. Short by about half.
- **All support data with PII ground truth, English:** adding complaints gives 3,382. Still short.
- **Adding the other six languages:** 4,958, still under 5,000, and it needs detectors the
  first release does not have.

**Plan: combine three support use cases into one pool of 5,882 and label at least 5,000 of it.**
The pool is the 3,382 English records with PII ground truth plus a random 2,500 from Bitext.
The 882 spare records (about 15 percent) cover records held by the recall gate or dropped by
quality checks. All three sources go through the same `support-tickets` plugin, one parser
per source layout. The label task is the issue category (Bitext's 11 categories plus `other`
and `technical`), which a buyer of support data cares about more than a document type.

- **What each source proves:** the PII sources test redaction against known spans, Bitext
  tests label accuracy against known categories, and the owner's 500-record audit set is drawn
  from all three.
- **Licenses:** Nemotron-PII CC BY 4.0, Gretel Apache-2.0, Bitext CDLA-Sharing-1.0. The PoC
  version stays internal and is never sold; its card credits all three.

## How it is used

| Stage | PoC use | Pass measure |
|---|---|---|
| Ingest | Loaded as supplier `poc-synthetic` with a self-issued grant that records the CC BY 4.0 license | Run starts, lineage complete |
| De-identify | Detector chain on `text`; `spans` held back as truth | Recall and precision per entity type; zero original span values in the clean zone above the threshold |
| Surrogates | Same entity value across records | Same surrogate every time |
| Pre-label | Predict `document_type` for all 100,000 documents, and the issue category for the 5,882-record support pool | Accuracy against `document_type`; accuracy against Bitext categories |
| Human labels | At least 5,000 records from the support pool: 500 by the owner (private tier, the audit set) and at least 4,500 through Mechanical Turk with 3 workers each. That is 13,500 crowd judgments, about 170 worker-hours at an assumed 80 per hour, spread across many workers; the owner's 500 take about 6 hours | Accuracy per tier against `document_type`; at least 5,000 records published at the `human-verified` tier |
| Publish | Version `poc-business-documents@2026.12.0`, at least 5,000 records at the `human-verified` tier and the rest `model-labeled` | `refinery dataset verify` passes; card credits the source dataset |
| Train | QLoRA on `gemma-4-E4B-it`, task: support message to issue category, trained on the human-labeled support set | Tuned accuracy above base accuracy on held-out Bitext records with known categories |
| Throughput | Records resampled to 1 GB of text | Clean within 15 minutes; measured characters per second |

## Limits to keep in mind

- Synthetic personal information is more regular than real business text. Recall measured
  here is an upper bound on what a real archive will show.
- English only. The Gretel set covers five more languages.
- 100,000 records is far below the 100 GB target workload, so throughput is tested on
  resampled data, which measures the pipeline and not data variety.
- CC BY 4.0 requires attribution. The PoC version stays internal and its dataset card
  credits NVIDIA and links the license. It is never sold.
