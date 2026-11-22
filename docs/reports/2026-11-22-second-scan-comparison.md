# Second PII scan: Comprehend entity detection against Presidio, and the full rerun

**Date:** 2026-11-22. **Stage:** `poc`, us-west-2. **Issue:** #25. **Earlier report:** `2026-11-21-poc-cleaning-quality.md` (PR #23).

## Why this report exists

The first PoC cleaning runs were held at a recall of 0.77 to 0.81 against a gate of 0.99. Most misses were company names and identifier formats that Amazon Comprehend's PII detection does not return. This report measures two ways to add a second scan, picks one, reruns the whole cleaning process on AWS with it, and states what it costs.

## Summary

- **A second scan with Comprehend entity detection lifts recall from 0.798 to 0.944** across the three PoC files, measured on AWS. Precision falls from 0.948 to 0.864 and F1 rises from 0.846 to 0.888.
- **It doubles the detection cost.** The second call is billed like the first: about USD 8.73 more for the PoC pool, if entity detection is priced like PII detection (see Cost).
- **Presidio scored lower on both measures** in the offline test: recall 0.901 and precision 0.752 with its named-entity types. It has no per-character fee, but it cannot ship in the current zip-packaged functions.
- **All three reruns are still held.** 0.93 to 0.95 is below 0.99. What remains is mostly truth labels that are not personal data, and sensitive attributes such as race and religion.
- **The canary problem got worse.** The second scan replaces the tenant-isolation canary in nearly every record (issue #24).

## What was tested

**Step 1, offline, on existing data.** Each second scan was run over the original text of the 5,345 scored records from the first three runs. Its detections were added to what the pipeline had already replaced, and the union was scored against the truth spans. This answers "would a second scan have helped" without cleaning anything again. Both scans' raw output was cached, so every combination below was scored from the same two passes.

**Step 2, on AWS.** The best combination was built into the cleaning step behind the stage's `ner` setting (`comprehend+entities`), deployed, and all three files were uploaded and cleaned again.

Scoring is the same as in the earlier report: span recall uses the gate's rule (a truth span is caught when at least half of it is covered); precision, F1 and accuracy are token-level and recovered by comparing original and cleaned text. Precision is a lower bound because the truth files do not label everything personal.

## Step 1: second scan on existing data

All figures are for the three runs pooled.

| Second scan added to the AWS baseline | Span recall | Precision | Token recall | F1 | Wrong replacements |
|---|---|---|---|---|---|
| None (baseline as run on AWS) | 0.798 | 0.948 | 0.764 | 0.846 | 2,658 |
| Comprehend entities: organization | 0.841 | 0.920 | 0.827 | 0.871 | 4,547 |
| Comprehend entities: organization, person | 0.872 | 0.919 | 0.852 | 0.884 | 4,719 |
| Comprehend entities: organization, person, location, date | 0.891 | 0.903 | 0.877 | 0.890 | 5,949 |
| **Comprehend entities: the four above, plus "other" values that contain a digit** | **0.945** | **0.863** | **0.919** | **0.890** | 9,209 |
| Comprehend entities: the four above, plus every "other" value | 0.950 | 0.846 | 0.924 | 0.883 | 10,601 |
| Presidio: organization | 0.838 | 0.804 | 0.826 | 0.815 | 12,664 |
| Presidio: organization, person | 0.864 | 0.785 | 0.849 | 0.816 | 14,635 |
| Presidio: organization, person, location, date, nationality | 0.901 | 0.752 | 0.891 | 0.815 | 18,578 |
| Presidio: every recognizer | 0.931 | 0.748 | 0.913 | 0.822 | 19,458 |
| Both scans, everything | 0.966 | 0.713 | 0.947 | 0.813 | 24,064 |

- **Comprehend entity detection beats Presidio at every matching scope.** For organizations alone the recall gain is the same (0.84) but Presidio makes almost three times as many wrong replacements.
- **The "other" type carries the identifier formats.** Comprehend tags record, employee and plan numbers as OTHER. Keeping only OTHER values with a digit gets nearly all of the gain (0.945 against 0.950) with 1,392 fewer wrong replacements.
- **Running both scans adds two recall points and costs fifteen points of precision.** Not worth it.

Presidio 2.2.366 with spaCy 3.8.18 and `en_core_web_lg`, default recognizers, organization entities enabled. No tuning was tried; a tuned Presidio could do better than shown.

## Step 2: full rerun on AWS with the second scan

| File | Records | Recall, first run | Recall, rerun | Leaks found by the gate, first run | Leaks, rerun | Result |
|---|---|---|---|---|---|---|
| `recall-set.jsonl` | 2,000 | 0.774 | 0.954 | 450 | 94 | held |
| `supplier-a.jsonl` | 2,972 | 0.809 | 0.935 | 348 | 118 | held |
| `supplier-b.jsonl` | 2,910 | 0.810 | 0.941 | 340 | 98 | held |

Runs: `run_01M81JF3VGDVAZKW6MRGGPP95Y`, `run_01M81JFBNG23BZ00VEFBWVFTMJ`, `run_01M81JFGHRS8SCMWEM9NWQ0FCP`. Every Step Functions execution succeeded.

Token-level figures for the scored records, three runs pooled:

| Measure | First runs | Reruns with the second scan |
|---|---|---|
| Span recall | 0.798 | 0.944 |
| Token recall | 0.764 | 0.913 |
| Precision (lower bound) | 0.948 | 0.864 |
| F1 | 0.846 | 0.888 |
| Accuracy | 0.978 | 0.982 |
| Missed tokens | 14,877 | 5,461 |
| Wrong replacements | 2,658 | 9,062 |

The AWS rerun matches the offline prediction (0.944 against 0.945), so step 1 is a sound way to test further detector changes before paying for a rerun.

### What moved, by label

| Label | Truth spans | Missed, first runs | Missed, reruns |
|---|---|---|---|
| `company_name` (Nemotron) | 1,474 | 1,469 | 100 |
| `name` (Gretel) | 6,941 | 1,361 | 180 |
| `customer_id` | 1,361 | 739 | 27 |
| `date` (Gretel) | 7,420 | 1,428 | 711 |
| `company` (Gretel) | 997 | 944 | 593 |
| `race_ethnicity` | 208 | 206 | 202 |
| `political_view` | 152 | 152 | 130 |
| `religious_belief` | 165 | 164 | 112 |

### What is still missed

2,446 spans remain. The two largest groups are Gretel `date` and `company`, which the earlier report showed are largely phrases such as "today" and "IT Support Team" that are not personal data. The next group is sensitive attributes. Neither is a detector problem: the first needs a corrected check set, the second a policy decision.

### The canary

With the second scan the canary token is replaced in 1,658 of 1,662 scored records for supplier A and 1,673 of 1,678 for supplier B, up from 65 and 77 percent. Its mix of letters and digits is exactly what the "other with a digit" rule keeps. Issue #24 has to be settled before the second scan is used with the clean-zone canary check.

## Cost

Comprehend bills per unit of 100 characters with a minimum of 3 units per request. The AWS pricing page gives USD 0.0001 per unit in its PII example (read 2026-11-22). The page's rate table for entity recognition did not load when read, so the entity price below assumes the same rate and is unverified. No AWS bill was checked. The pricing page also lists a free tier of 50,000 units per API per month for an account's first 12 months, which may reduce what this account is actually charged.

The pipeline sends each text of a record as its own request, so the pool's 7,882 records are 10,382 requests. Many of the Bitext texts are shorter than 300 characters and are billed at the 3-unit minimum, so the pool is 87,261 units per scan, not the 77,449 that its 7,744,860 characters alone would give. Earlier figures in this project that divided characters by 100 (about USD 7.74 per scan) were 11 percent low.

| Item | Units | Cost at USD 0.0001 per unit |
|---|---|---|
| PII detection alone, full pool (the first runs) | 87,261 | about USD 8.73 |
| Second scan, full pool (added by the rerun) | 87,261 | about USD 8.73 |
| PII detection plus second scan, full pool | 174,522 | about USD 17.45 |
| Step 1 offline entity scan, scored records only | 61,840 | about USD 6.18 |
| Document screen, full pool, at USD 0.000002 per unit | 87,261 | about USD 0.17 |

- **Per million characters of this pool:** about USD 1.13 for PII detection alone, about USD 2.25 with the second scan.
- **What the extra charge buys:** 14.6 points of span recall and 9,416 fewer missed tokens on this pool, for 6,404 more wrong replacements.
- **Presidio:** no per-character fee. The offline pass took 95 seconds of laptop CPU for 5.9 million characters. Running it in the pipeline needs a container-image function, because the model (about 400 MB) does not fit a zip package; that packaging work is the real cost and was not done.

## Can both scans run as one call to save money

No. AWS documents no call that returns PII types and general entity types together, so the second scan is always a second charge.

- `DetectPiiEntities` takes only the text and a language and returns PII types only ([API reference](https://docs.aws.amazon.com/comprehend/latest/APIReference/API_DetectPiiEntities.html)).
- The general types (organization, person, location and the rest) come only from `DetectEntities`, `BatchDetectEntities` and entity detection jobs ([entities guide](https://docs.aws.amazon.com/comprehend/latest/dg/how-entities.html)).
- The asynchronous PII job has two modes, redaction or offsets, and both are PII only.
- No lower price for batch or asynchronous use of the built-in detectors was found on the [pricing page](https://aws.amazon.com/comprehend/pricing/). Its rate tables did not load when read on 2026-11-22, so volume tiers for PII and entity detection are unconfirmed.

Ways to lower the bill that do exist:

| Option | Saving | Status |
|---|---|---|
| Free tier: 50,000 units (5 million characters) per API per month for an account's first 12 months | Covers most of a PoC-sized run for each of the two calls | On the pricing page; not checked against a bill |
| Screen with `ContainsPiiEntities` first and run full PII detection only on documents it flags | The pricing page's example prices it at USD 0.000002 per unit, one fiftieth of PII detection | Tested below. It saves 14 percent at best and is unsafe as the only gate |
| Run the second scan only for dataset types that need it | The whole second charge for the others | The gain was 18.0 points on business documents and 12.6 to 13.1 on support tickets |
| Replace the second call with rules for identifier formats and an open-source detector for organizations | The whole second charge | Not built. Offline, the "other" identifiers were 5.4 of the 14.7 recall points; organizations, people, locations and dates were the rest |


## The document screen, tested

`ContainsPiiEntities` answers one question per document: which PII types does it contain. It costs one fiftieth of PII detection, so the idea is to screen every text and pay for full detection only where the screen says there is something to find. It was run over all 10,382 texts of the pool for about USD 0.17, and the result was replayed against the cached detections.

**The screen misses too much to be a gate.**

| Scored records | Records with labeled personal data | Not flagged by the screen | Share of truth spans in records it did not flag |
|---|---|---|---|
| All | 5,314 | 694 (13.1%) | 9.3% |
| Nemotron | 3,666 | 436 (11.9%) | 9.8% |
| Gretel | 1,648 | 258 (15.7%) | 8.4% |

**Where it saves money, the answer is unknown.** The screen flags 88 percent of Nemotron texts and 84 percent of Gretel texts, so there is little to skip. It flags only 22 percent of the 5,000 Bitext texts, which is where the saving would come from, but those have no truth labels, so what would be lost by skipping them cannot be measured here.

**Five ways to combine the screen with the two scans**, scored on the 5,345 labeled records, with list-price cost for the whole pool:

| Strategy | Span recall | Precision | F1 | Cost |
|---|---|---|---|---|
| 1. PII scan only (the first runs) | 0.798 | 0.948 | 0.846 | USD 8.73 |
| 2. PII scan and entity scan on everything (the reruns) | 0.945 | 0.863 | 0.890 | USD 17.45 |
| 3. Screen, then both scans on flagged texts only | 0.862 | 0.868 | 0.849 | USD 12.27 |
| 4. Screen, PII scan on flagged texts only, entity scan on everything | 0.940 | 0.863 | 0.889 | USD 14.95 |
| 5. PII scan on everything, screen, entity scan on flagged texts only | 0.930 | 0.873 | 0.887 | USD 14.95 |
| 6. Entity scan only, no PII scan | 0.872 | 0.865 | 0.868 | USD 8.73 |

- **The screen does not raise any score.** It can only remove detections, so the best it can do is hold recall while cutting cost.
- **Strategy 4 is the only sensible use:** it gives up half a recall point to save USD 2.50, or 14 percent. Nearly all of that saving is on Bitext texts whose loss is unmeasured.
- **Strategy 3 is not safe.** Skipping both scans where the screen is silent drops recall by eight points.
- **Strategy 6 is a finding in its own right.** For the price of the PII scan alone, the entity scan alone reaches 0.872 against 0.798. It is a floor, because this replay also drops the repo's own rules for those records. Precision is eight points lower.
- **The screen cannot check cleaned output either.** The pipeline replaces values with realistic fakes, and the screen would flag those as personal data.

Strategies 3 to 6 are replays on cached detections, not AWS runs. In a record the screen does not flag, the replay drops everything the first run replaced, including what the repo's own rules found, so the figures for 3, 4 and 6 are slightly pessimistic.

**Decision:** the screen is not added to the pipeline. At PoC volume it saves cents, and at production volume its 13 percent miss rate would have to be re-measured on real data before any text is skipped on its word.

## What else in Comprehend could raise the score

| Feature | What it could add | Cost and limits | Verdict |
|---|---|---|---|
| Custom entity recognition | A recognizer trained for the types still missed: record, employee and plan numbers, or a list of known company names. Trains from an entity list or from annotations (at least 25 per type), up to 25 types per model | Training USD 3 per hour, USD 0.50 per month per model, asynchronous inference USD 0.0005 per unit, which is five times the PII price. A real-time endpoint bills per second from start until it is deleted, and accepts 5 KB per document | Works, but a third and dearer call. Rules for identifier formats do the same job at no running cost |
| Comprehend Medical `DetectPHI` | An `ID` type aimed at record and plan numbers, plus name, date, address, phone, email, age, URL and profession | English only, 20 KB per document. Its price was not found | Only relevant if suppliers send medical text |
| Score threshold | Nothing. There is no sensitivity setting in the request; each result carries a score and filtering is done by the caller | None | The pipeline already keeps every detection whatever its score, so there is no recall left to gain here |
| Asynchronous PII redaction job | Nothing for recall. Its settings choose which types to mask and how | Same detector | No |
| Flywheels | Retraining for custom models only | Not documented for built-in PII | No |

Not found in the documentation: whether a custom recognizer also returns the built-in types in the same call. If it does, a custom model could replace the second scan instead of adding a third.

Within Comprehend the entity scan in this PR is the main lever, and it is already used. What is left is cheaper to get outside Comprehend: identifier rules, a corrected check set and the policy decisions listed in the earlier report.

## How these numbers compare with published work

**No regulation sets a number.** HIPAA's expert determination requires that the re-identification risk be "very small", and its Safe Harbor method lists identifiers to remove without a detection threshold ([45 CFR 164.514](https://www.law.cornell.edu/cfr/text/45/164.514)). GDPR Recital 26 tests "all the means reasonably likely to be used" to identify a person. NIST SP 800-188 speaks of standards "with measurable performance levels" and names none (abstract read only). The 0.99 gate is this project's own bar.

**The one published bar for "acceptable"** comes from Ferrández and others (2012), as quoted by Steinkamp and others (2020): recall of 95 percent and precision of 80 percent for patient names and social security numbers, and recall of 85 percent and precision of 70 percent for other identifier types. The 2012 paper itself was not opened.

| Reference point | Recall | Precision | How it was measured |
|---|---|---|---|
| **This PoC, first runs**, identifier categories in the HIPAA list | 0.855 | 0.948 (all labels) | Recall: span, caught when half is covered. Precision: token level, lower bound. Synthetic data |
| **This PoC, with the second scan**, same categories | 0.970 | 0.864 (all labels) | Same |
| This PoC, names: first runs, then second scan | 0.876, then 0.985 | not measured per type | Same |
| Best system, i2b2/UTHealth 2014 challenge, HIPAA identifiers ([Stubbs and others, 2015](https://pmc.ncbi.nlm.nih.gov/articles/PMC4989908/)) | 0.939 | 0.976 | Entity level, exact span and type. 1,304 real clinical records |
| Same system, same challenge | 0.963 | 0.989 | Token level |
| Neural model on i2b2 2014 ([Dernoncourt and others, 2017](https://pmc.ncbi.nlm.nih.gov/articles/PMC7787254)) | 0.974 | 0.983 | Token level, HIPAA types |
| Philter on 2,000 UCSF notes ([Norgeot and others, 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7156708)) | 0.995 | 0.783 | Word level. Built to put recall first |
| Rule-based software on nursing notes, test set ([Neamatullah and others, 2008](https://pmc.ncbi.nlm.nih.gov/articles/PMC2526997)) | 0.943 | not measured | Per identifier instance |
| One clinician removing identifiers by hand (same paper) | 0.81, range 0.63 to 0.94 | | Against a gold standard |
| Two clinicians; three clinicians (same paper) | 0.94; 0.98 | | Same |
| Amazon Comprehend Medical, names only ([Xiao and others, 2023](https://arxiv.org/abs/2305.11348), preprint) | 0.925 | 0.923 | 16,000 synthetic notes |
| Azure PII and Google Cloud DLP, names only (same preprint) | 0.960 and 0.869 | 0.664 and 0.609 | Same |

What this says about the PoC numbers:

- **Against the published bar, the second scan passes and the first runs do not.** With the second scan, names are at 0.985 and SSNs at 0.986, above 95 percent, and every other identifier category is at 0.90 or higher, above 85 percent. Overall precision of 0.864 is above 80 percent, though precision was not measured per type. Without the second scan, names are at 0.876 and medical record numbers at 0.042.
- **0.970 is in the range of the best published research systems** (0.94 to 0.97 on real clinical text) and above one clinician working by hand (0.81).
- **The 0.99 gate is stricter than almost everything published.** Only Philter reports recall above 0.99, and it gives up precision to get there (0.78). Three clinicians together reached 0.98.
- **Precision of 0.864 is below the research systems** (0.98) and above the recall-first tools (0.78). It is a lower bound here.

These comparisons are loose, for four reasons. The PoC data are synthetic, and synthetic text is usually easier than real records. The published figures are for clinical notes, not support tickets or business documents. Matching rules differ: the PoC's half-coverage rule is more lenient than exact entity matching and closer to token-level scoring. And the label sets differ, so "HIPAA categories" here is a mapping from the PoC's labels made for this report. No published baseline was found for the two datasets used here (Nemotron-PII and Gretel), and no independent evaluation of Presidio was found.

The published figures were read from the linked pages on 2026-11-22 and were not checked against the papers' PDFs.

### Newer work, 2024 to 2026

Most recent results are preprints, and several test language models instead of the detector services used here. They were read from the linked pages on 2026-11-22 through a summarizing fetch and were not checked against the PDFs.

| Paper | Status | Data | Result | Matching rule |
|---|---|---|---|---|
| [Altalla' and others, 2025](https://pmc.ncbi.nlm.nih.gov/articles/PMC11785955/), GPT models on clinical notes | Peer-reviewed, Scientific Reports | 100 discharge summaries, one hospital | GPT-4 with no examples: recall 0.832, precision 0.993 | Not stated |
| [Singh and others, 2025](https://arxiv.org/abs/2505.18380), RedactOR | Preprint, vendor-authored | 100 notes sampled from i2b2 2014 | Their product: recall 0.953, precision 0.977. The AWS service they tested: recall 0.943, precision 0.955 | Entity level, text and label must match |
| [Aghakasiri and others, 2025](https://arxiv.org/abs/2509.14464) | Preprint, listed as accepted to EMNLP 2025 | Survey of other studies plus their own test | Cites GPT-4 with one example at recall 0.97 on i2b2 and 0.87 on n2c2; 0.75 with no example | Varies by cited study |
| [Garza and others, 2025](https://arxiv.org/abs/2508.05545), PRvL | Preprint | AI4Privacy synthetic sets, 1,000 test records | Fine-tuned open model: recall 0.981, precision 0.973 | Span correct |
| [Ponomarenko and others, 2026](https://arxiv.org/abs/2602.10074), CAPID | Preprint | 200 synthetic samples and 150 Reddit excerpts | Presidio: recall 0.439, precision 0.702. GPT-4.1-mini: recall 0.944, precision 0.872 | Mixed token and character span |
| [Vats and others, 2026](https://arxiv.org/abs/2606.19881), REDACT | Preprint, vendor-authored | Synthetic, 25 languages, 12 domains including customer service | F1 with partial overlap: Claude Sonnet 4.6 0.636, GPT-4.1 0.597, Presidio 0.195 | Partial overlap |
| [Jha, 2026](https://arxiv.org/abs/2604.15776), PIIBench | Preprint | Ten public datasets merged, 48 entity types | Eight baselines, all below 0.14 F1; Presidio highest at 0.139 | Span level, strict |
| [Morris and others, 2024](https://arxiv.org/abs/2410.17035), re-identification after redaction | Preprint | Clinical notes masked by the best of three tools | A language-model adversary still re-identified 9 percent of notes | Not shown on the page |

What the newer work adds:

- **Presidio's low precision here is consistent with other tests.** Two 2026 preprints on non-clinical text put Presidio's recall at 0.44 and its F1 below 0.20, well under the language models they compare it with. Both use synthetic data and one is vendor-authored.
- **A general language model with no examples does not beat the result in this PoC.** The one peer-reviewed test has GPT-4 at recall 0.83 on clinical notes; with one example other studies report 0.87 to 0.97.
- **Fine-tuned open models report the highest figures on synthetic PII data** (recall 0.98), which is the kind of data used here. No such model was tested in this PoC.
- **Scores swing with the matching rule.** The same family of tools scores 0.95 on one benchmark and under 0.14 on another that demands exact spans across 48 types. A recall figure means little without its rule.
- **Redaction recall is not the same as privacy.** One preprint re-identified 9 percent of notes after the best available masking, using what the text still implied.
- **Still missing:** no peer-reviewed comparison of Amazon Comprehend with the other cloud services on support tickets or business documents was found, and no paper proposing a numeric recall threshold.

### Recall by identifier category, three runs pooled

| Category | Truth spans | First runs | With the second scan |
|---|---|---|---|
| Names | 12,741 | 0.876 | 0.985 |
| Geographic, below state | 3,087 | 0.940 | 0.980 |
| Dates | 8,711 | 0.833 | 0.916 |
| Phone and fax | 1,972 | 0.998 | 0.998 |
| Email | 3,092 | 0.996 | 0.996 |
| Social security number | 209 | 0.981 | 0.986 |
| Medical record number | 240 | 0.042 | 0.983 |
| Health plan number | 216 | 0.116 | 0.903 |
| Account numbers | 1,468 | 0.954 | 0.997 |
| Certificate or license | 490 | 0.831 | 0.988 |
| Vehicle and device identifiers | 582 | 0.825 | 0.976 |
| URL and IP address | 1,695 | 0.998 | 1.000 |
| Biometric identifier | 379 | 0.206 | 0.995 |
| Other unique identifiers | 2,602 | 0.534 | 0.976 |
| **All of the above** | 37,484 | **0.855** | **0.970** |

Company names, sensitive attributes, passwords and other secrets, age, state and country are outside these categories; they are in the all-label figures earlier in this report.

## Open fine-tuned models, tested locally

The second scan raised recall and cost eight points of precision. This test asks whether an open model that runs on our own compute can win some of that precision back, or lift the categories that are still weak, and whether a model trained on the PoC's own datasets would flatter the result.

### Models and what they were trained on

| Model | License | Training data, as its model card states | Trained on the PoC's datasets? |
|---|---|---|---|
| [`knowledgator/gliner-pii-base-v1.0`](https://huggingface.co/knowledgator/gliner-pii-base-v1.0) | Apache-2.0 | Not stated | Unknown. The card does not say |
| [`urchade/gliner_multi_pii-v1`](https://huggingface.co/urchade/gliner_multi_pii-v1) | Apache-2.0 | `urchade/synthetic-pii-ner-mistral-v1` | No |
| [`nvidia/gliner-PII`](https://huggingface.co/nvidia/gliner-PII) | NVIDIA Open Model License | `nvidia/nemotron-pii`, about 100,000 records | **Yes.** The PoC's Nemotron records come from that dataset |

All three are GLiNER models, which take the list of entity types to look for at run time. The first two were asked for 26 types in plain words, including the weak ones (organization, record and employee numbers, race, religion, political view, sexual orientation). The NVIDIA model was asked with the Nemotron label names it was trained on. The PoC's other source is `gretelai/synthetic_pii_finance_multilingual`; none of the three cards names it.

Each model scanned every fifth scored record: 1,069 records and 8,618 truth spans. Its detections were then combined with the cached AWS results, as in step 1. These are replays on a 20 percent sample, not AWS runs. GLiNER 0.2.30, score threshold 0.3 unless stated.

### Results

| Strategy | Model | Span recall | Precision | F1 |
|---|---|---|---|---|
| PII scan only (first runs) | none | 0.800 | 0.944 | 0.844 |
| **PII scan and Comprehend entity scan (current)** | none | **0.943** | **0.860** | **0.888** |
| PII scan and model, no Comprehend entity scan, score 0.5 or more | knowledgator | 0.900 | 0.917 | 0.895 |
| PII scan and model, no Comprehend entity scan, score 0.7 or more | urchade | 0.913 | 0.807 | 0.850 |
| Keep a Comprehend entity only when the model also found something there | urchade | 0.896 | 0.926 | 0.900 |
| Same | knowledgator | 0.915 | 0.915 | 0.902 |
| Same, plus the model's own finds in the weak categories, score 0.5 or more | knowledgator | 0.929 | 0.907 | 0.905 |
| Same, score 0.7 or more | urchade | 0.919 | 0.875 | 0.889 |
| Everything current, plus the model's finds in the weak categories, score 0.5 or more | knowledgator | 0.957 | 0.854 | 0.891 |
| Same | urchade | 0.968 | 0.789 | 0.862 |

- **Precision can be won back.** Using the knowledgator model as a second opinion on Comprehend's entity detections, and letting it add its own finds in the weak categories, moves precision from 0.860 to 0.907 and F1 from 0.888 to 0.905. Recall falls from 0.943 to 0.929.
- **Recall can be raised instead.** Adding the model's weak-category finds on top of everything current moves recall from 0.943 to 0.957 at almost the same precision (0.854).
- **The paid second scan can be dropped.** The PII scan plus the knowledgator model alone reaches precision 0.917 and recall 0.900, with no second Comprehend charge.
- **No strategy improved recall and precision together.** Each is a trade.
- **The model that is confirmed clean is the weaker one.** `urchade/gliner_multi_pii-v1` helps most as a second opinion (precision 0.926) and makes many wrong replacements when its own finds are added.

### What the models add in the weak categories

Spans caught in the sample, with everything current, before and after adding the model's weak-category finds:

| Label | Truth | Current | With knowledgator | With urchade |
|---|---|---|---|---|
| `company` (Gretel) | 202 | 73 | 160 | 186 |
| `race_ethnicity` | 46 | 1 | 46 | 44 |
| `political_view` | 31 | 8 | 27 | 27 |
| `religious_belief` | 26 | 10 | 25 | 24 |
| `company_name` (Nemotron) | 286 | 268 | 281 | 285 |
| `sexuality` | 9 | 0 | 8 | 7 |
| `customer_id` | 284 | 266 | 272 | 271 |

The sensitive attributes, which no Comprehend call finds, go from almost none to almost all. The counts are small because this is a sample.

### Would a model trained on the PoC's data skew the numbers

Yes, and the test shows by how much. The NVIDIA model was trained on Nemotron-PII. Used in place of the Comprehend entity scan:

| Records | Span recall | Precision |
|---|---|---|
| Nemotron, from the dataset's train split | 0.994 | 0.949 |
| Nemotron, from the dataset's test split | 0.984 | 0.945 |
| Gretel, which it was not trained on | 0.830 | 0.844 |

- **The skew is fifteen recall points.** On the data it was built from it looks close to perfect; on the other source it is worse than the current pipeline (0.909 on the same Gretel records).
- **It is not memorized records.** Train-split and test-split records score within a point of each other. The current pipeline, which was trained on neither, shows a larger gap between the same two groups (0.977 against 0.943), so that gap comes from which records fell in each group.
- **It is the same generator.** The test split was made by the same process as the training data, so holding out the test split does not remove the advantage. A fair figure for such a model needs data from a different source.
- **For this reason the NVIDIA model's pooled figure (recall 0.927, precision 0.902) is not in the results table.** 61 percent of the sample's truth spans are in Nemotron records, and all of those would be scored in its favor.

The knowledgator card does not state its training data, so the same question is open for it. Its Gretel figures (recall 0.806 to 0.887 depending on strategy) are well below its Nemotron figures (0.93 to 0.99), the same direction as the NVIDIA model, though the current pipeline also scores Gretel lower. Its publisher should be asked before its Nemotron figures are trusted.

### Cost and what it would take to use one

- **No per-character fee.** On a laptop CPU the knowledgator model took about 0.4 seconds per record, so roughly 55 minutes for the pool's 7,882 records; the NVIDIA model about 0.6 seconds.
- **It does not fit the current functions.** Like Presidio, the model and its libraries exceed a zip package, so it needs a container-image function or a batch step. That work was not done and none of these strategies ran on AWS.
- **Dropping the Comprehend entity scan for the model** would save about USD 8.73 on this pool.

### Limits of this test

- A 20 percent sample of the scored records; small labels have few examples.
- One threshold grid and one label list; neither was tuned on held-out data, so the best rows are somewhat optimistic.
- Precision is a lower bound, as elsewhere in this report.
- `openai/privacy-filter` and other models found in the search were not tested.

## The open-model step on AWS

The second-opinion strategy from the local test was then built into the pipeline (issue #27) and all three files were cleaned again on AWS with `ner = comprehend+entities+gliner`. The cleaning function ran from a container image carrying `knowledgator/gliner-pii-base-v1.0` at a pinned revision.

| Measure, three runs pooled, 5,345 scored records | First runs | Two Comprehend scans | With the open-model second opinion |
|---|---|---|---|
| Span recall | 0.798 | 0.944 | 0.938 |
| Precision (lower bound) | 0.948 | 0.864 | 0.898 |
| Token recall | 0.764 | 0.913 | 0.908 |
| F1 | 0.846 | 0.888 | 0.903 |
| Accuracy | 0.978 | 0.982 | 0.984 |
| Missed tokens | 14,877 | 5,461 | 5,812 |
| Wrong replacements | 2,658 | 9,062 | 6,508 |

| File | Span recall, two scans | Span recall, with the model | Precision, two scans | Precision, with the model | Result |
|---|---|---|---|---|---|
| `recall-set.jsonl` | 0.954 | 0.967 | 0.894 | 0.928 | held |
| `supplier-a.jsonl` | 0.935 | 0.920 | 0.841 | 0.876 | held |
| `supplier-b.jsonl` | 0.941 | 0.926 | 0.859 | 0.891 | held |

Runs: `run_01M81V74SG9B4YK09BQDP8PKYX`, `run_01M81XBCCGFTJ7D0P7X9YV7ZHB`, `run_01M81YJM80HFHCS1BNTWRT4J45`. Every Step Functions execution succeeded.

- **The model took back 28 percent of the wrong replacements** (9,062 to 6,508) for 0.6 points of span recall. F1 is the highest of the three versions.
- **On business documents both measures rose.** On support tickets precision rose and recall fell by about 1.5 points.
- **The AWS result matches the local replay** (F1 0.903 against 0.905 on the sample), as it did for the second scan.
- **Sensitive attributes are now caught:** race and ethnicity misses fell from 202 to 18 of 208, religious belief from 112 to 25 of 165, sexuality from 81 to 25, political view from 130 to 71 of 152.
- **Gretel `date` misses rose from 711 to 1,266.** The model does not agree that phrases such as "today" are dates, so the cross-check drops them. That lowers the recall figure and is the correct behavior.
- **The canary is still replaced** in 1,557 of 1,662 and 1,657 of 1,678 scored records (issue #24).

What it took to run on AWS:

- **A container image.** The model and its libraries are 3.5 GB; the default torch wheel made it 11.4 GB, over Lambda's 10 GB limit, until the CPU build was used.
- **Small shards and low concurrency.** The model takes about 3 seconds a record on Lambda. Shards were cut to about 100 records (150,000 bytes) and the pipeline's concurrency set to 6, because this account allows 10 concurrent executions and the first attempt was throttled until its retries ran out.
- **Memory at the ceiling.** A new account caps a function at 3,008 MB. The first support-ticket run was killed for memory; after the model's input pieces were bounded by characters, shards finished at 2.8 to 3.0 GB. A higher account limit would remove the risk.
- **Time.** About 20 minutes for the 2,000-record file and about 12 to 15 minutes for each ticket file at that concurrency.
- **Cost.** Both Comprehend charges still apply (about USD 17.45 for the pool). The model adds Lambda compute and no per-character fee; the Lambda cost was not measured from a bill.

## Who uses Comprehend for this

These are organizations named in public AWS pages as Comprehend users, read on 2026-11-22. They show that the service is used for redaction in production elsewhere. They say nothing about its accuracy, and none of them publishes recall or precision.

**PII detection or redaction**

| Organization | Use | Source |
|---|---|---|
| Reveal's Logikcull (legal e-discovery) | Detects and redacts PII in legal documents, screening with `ContainsPiiEntities` and then calling `DetectPiiEntities` | [AWS Machine Learning Blog, 1 Nov 2023](https://aws.amazon.com/blogs/machine-learning/how-reveals-logikcull-used-amazon-comprehend-to-detect-and-redact-pii-from-legal-documents-at-scale/), written by three Logikcull engineers |
| The Very Group (UK retailer) | Redacts PII from application logs before they are indexed | [AWS Machine Learning Blog, 12 Jan 2023](https://aws.amazon.com/blogs/machine-learning/redacting-pii-data-at-the-very-group-with-amazon-comprehend/), a guest post by its principal platform engineer |
| TeraDact Solutions (information-sharing software) | PII redaction added to its tokenization system | [AWS launch post, 17 Sep 2020](https://aws.amazon.com/blogs/machine-learning/detecting-and-redacting-pii-using-amazon-comprehend/), a quote from its CEO in AWS marketing copy |
| Siemens | Names anonymized in survey responses before analysis | [AWS Comprehend customers page](https://aws.amazon.com/comprehend/customers/), undated marketing copy |

**Entity detection, the feature the second scan uses**

| Organization | Use | Source |
|---|---|---|
| FINRA (US financial regulator) | Extracts people and organizations from documents and matches them to its records | AWS Comprehend customers page, undated marketing copy |
| LexisNexis | Custom entity recognition for judges and attorneys across more than 200 million documents | Same page |

- **Logikcull uses the same screen-then-detect pattern tested above,** on legal documents. Their post does not report what the screen misses.
- **No named customer was found using Comprehend PII detection in finance, healthcare or insurance,** and none for Comprehend Medical.
- **Two of the four PII examples are engineering write-ups** by the customer's own staff; the other two are AWS marketing copy.

## Recommendation

1. **Use the Comprehend second scan for the PoC.** It is one setting, it is measured on AWS, and at PoC volumes the extra cost is a few dollars.
2. **Keep it off by default.** The cost doubles at every volume, and the precision loss means more real text is replaced; a supplier with little organization or identifier content gains little.
3. **Fix the check set and decide on sensitive attributes next.** Those two account for most of what is still missed and cost nothing to run.
4. **For precision, use the open-model second opinion.** It is built (issue #27) and on AWS it raised precision from 0.864 to 0.898 and F1 from 0.888 to 0.903. Before relying on it, confirm the model's training data with its publisher, measure it on data from a source it has not seen, and get the account's Lambda memory limit raised.
5. **Settle the canary (issue #24) first** if the clean-zone canary check matters for the PoC report.

## Limits

- Synthetic public data, one day, default settings for both tools.
- Precision is a lower bound and is recovered from text comparison, not logged.
- The entity-detection price is assumed, not read; costs are list-price estimates, not billed amounts.
- Presidio was measured offline only and never ran in the pipeline.
