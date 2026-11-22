# PoC cleaning quality: precision, recall, accuracy and how to improve them cheaply

**Date:** 2026-11-21. **Stage:** `poc`, us-west-2. **Detectors:** Amazon Comprehend PII detection plus the repo's own rules and secrets detectors. **Issue:** #22.

## Why this report exists

The proof of concept cleaned data on AWS for the first time on 2026-11-21. All three runs were held by the 0.99 recall gate, so no data would be released to labeling. The pipeline reports recall only. This report adds precision and accuracy, shows what is missed and why, and ranks the fixes by gain per dollar, so the next change is chosen on evidence.

## Summary

- **Recall is 0.77 to 0.81, against a gate of 0.99.** About one in five labeled items is left in the text.
- **Precision is 0.93 to 0.97.** When the pipeline replaces something, it is almost always right. This is a lower bound, because the truth files do not label everything that is personal.
- **Accuracy is 0.98, and it says little.** 92 percent of tokens are not personal data, so a cleaner that did nothing would score 0.92.
- **The direct identifiers are already near the gate.** Emails, phone numbers, SSNs and dates of birth are at 99.8 to 100 percent; names and street addresses at 97 to 98 percent.
- **Three gaps explain most of the misses:** company names (Comprehend's PII detection does not return organizations), identifier formats such as record and employee numbers, and phrases in one source's truth file that are not personal data at all.
- **The cheapest gains cost nothing to run:** correct the check set, add rules for identifier formats, and store the detected spans so rule changes can be scored without paying for detection again.
- **A separate finding:** the cleaning step replaces the tenant-isolation canary in 65 to 77 percent of records, which weakens the canary check in the clean zone.

## What was run

Each file was uploaded with `refinery ingest` through a one-time upload link. Every Step Functions execution succeeded and every run ended `held`.

| Run | File | Dataset type | Records | Characters | Recall (pipeline) | Result |
|---|---|---|---|---|---|---|
| `run_01M80NQD68Z2N02S0CVGCTM2XC` | `recall-set.jsonl` | business-documents | 2,000 | 1,945,423 | 0.774 | held |
| `run_01M80NSGJGQ47YHMR08GRY9DMD` | `supplier-a.jsonl` | support-tickets | 2,972 | 2,914,129 | 0.809 | held |
| `run_01M80Q4X80AWJRG8Z0T715NVEJ` | `supplier-b.jsonl` | support-tickets | 2,910 | 2,885,308 | 0.810 | held |

The data are the public synthetic sets from `refinery poc prepare`: Nemotron-PII and Gretel records carry ground-truth spans; the Bitext records carry none and are not scored.

**Detection cost:** about USD 8.73. The pool is 7,744,860 characters, billed as 87,261 units of 100 characters because each short text is charged a 3-unit minimum, at USD 0.0001 per unit. The price comes from `src/refinery/prices.toml`, where it is marked unverified, and no AWS bill has been checked.

## Method

The pipeline scores recall at span level: a truth span counts as caught when at least half of it is covered by a detection (`core/recall.py`). It keeps no record of what it replaced, so precision cannot be read from its output.

`scripts/poc_quality_report.py` recovers the replacements from the run's own files. It compares each original record in the quarantine zone with its cleaned copy in the clean zone, token by token, and marks every original token that did not survive. It then scores those tokens against the truth spans. Nothing is sent to a detector, so it can be run again at no cost.

- **Check on the method:** recall recomputed this way matches the pipeline's own figure within 0.2 points on all three runs (0.775 against 0.774, 0.809 against 0.809, 0.810 against 0.810).
- **Token level:** a token is a run of non-space characters. A replacement inside a token counts for the whole token, so punctuation attached to a value is counted with it.
- **Ignored labels:** the seven attribute labels the gate already ignores (occupation, gender, language and others) are left out of every figure.
- **Canary sentences** are counted separately and kept out of precision; see the finding below.
- **Precision is a lower bound.** A replaced token with no truth label counts as wrong. Many of these are real dates, places and order numbers the truth files did not label.

## Results

### By run, token level

| Run | Records scored | Precision | Recall | F1 | Accuracy | Wrong replacements | Missed tokens |
|---|---|---|---|---|---|---|---|
| Recall set | 2,000 | 0.971 | 0.716 | 0.824 | 0.976 | 425 | 5,742 |
| Supplier A | 1,665 | 0.933 | 0.781 | 0.850 | 0.978 | 1,156 | 4,551 |
| Supplier B | 1,680 | 0.942 | 0.792 | 0.861 | 0.979 | 1,077 | 4,584 |
| **All three** | 5,345 | **0.948** | **0.764** | **0.846** | **0.978** | 2,658 | 14,877 |

Counts for all three runs: 48,190 true positives, 2,658 false positives, 14,877 false negatives, 721,509 true negatives.

Span-level recall over all three runs is 34,726 of 43,538, or 0.798. Token-level recall is lower because long values that are missed, such as company names, hold several tokens each.

### By source

| Run | Source | Precision | Recall |
|---|---|---|---|
| Recall set | Nemotron | 0.971 | 0.716 |
| Supplier A | Nemotron | 0.979 | 0.847 |
| Supplier A | Gretel | 0.907 | 0.745 |
| Supplier B | Nemotron | 0.982 | 0.848 |
| Supplier B | Gretel | 0.922 | 0.765 |

The Gretel records score lower on both measures. Part of that is the truth file, not the cleaner; see gap 3.

### Direct identifiers, recall set

| Label | Truth | Caught | Recall |
|---|---|---|---|
| `email` | 801 | 799 | 99.8% |
| `phone_number` | 477 | 477 | 100% |
| `ssn` | 132 | 132 | 100% |
| `date_of_birth` | 242 | 242 | 100% |
| `credit_debit_card` | 228 | 225 | 98.7% |
| `last_name` | 1,098 | 1,078 | 98.2% |
| `street_address` | 391 | 384 | 98.2% |
| `first_name` | 1,493 | 1,450 | 97.1% |
| `password` | 174 | 168 | 96.6% |
| `account_number` | 319 | 291 | 91.2% |

### Largest gaps, recall set

| Label | Truth | Caught | Missed | Recall |
|---|---|---|---|---|
| `company_name` | 1,295 | 3 | 1,292 | 0.2% |
| `medical_record_number` | 239 | 10 | 229 | 4.2% |
| `employee_id` | 250 | 28 | 222 | 11.2% |
| `biometric_identifier` | 243 | 49 | 194 | 20.2% |
| `customer_id` | 355 | 201 | 154 | 56.6% |
| `health_plan_beneficiary_number` | 165 | 19 | 146 | 11.5% |
| `race_ethnicity` | 128 | 2 | 126 | 1.6% |
| `religious_belief` | 112 | 1 | 111 | 0.9% |
| `political_view` | 94 | 0 | 94 | 0% |
| `date` | 1,575 | 1,484 | 91 | 94.2% |
| `certificate_license_number` | 203 | 131 | 72 | 64.5% |
| `coordinate` | 186 | 120 | 66 | 64.5% |
| `http_cookie` | 111 | 51 | 60 | 45.9% |
| `device_identifier` | 75 | 16 | 59 | 21.3% |
| `sexuality` | 57 | 0 | 57 | 0% |
| `county` | 304 | 248 | 56 | 81.6% |

Across all three runs, 8,812 spans were missed. Four labels hold 59 percent of them: `company_name` (1,469), Gretel `date` (1,428), Gretel `name` (1,361) and Gretel `company` (944).

## Why the gaps exist

**Gap 1: organization names.** Comprehend's PII detection has no organization type, and the repo's rules do not look for one. Missed values are ordinary company names such as "Harper & Associates" and "Hartford Precision Manufacturing". The de-identification policy lists `ORGANIZATION` as a type to replace, so the policy asks for something no detector supplies.

**Gap 2: identifier formats.** Record numbers, employee and customer ids, plan numbers, device ids and cookies follow recognizable shapes: `MRN-3456789`, `LAC-00123456`, `MKT-8362`, `AET-7892-3456-12`, `BIO-5729836104`, `csrf_token=...`. Comprehend catches bank and government ids but not these.

**Gap 3: truth labels that are not personal data.** In the Gretel records the most common missed "dates" are `today` (183 times in supplier A), `a great day` (117), `daily`, `monthly` and `weekly`. The most common missed "companies" are `IT Support Team` (104) and `Marketing department`. Leaving these in the text is correct. As scored today they count as misses, so the support-ticket set cannot reach 0.99 whatever the detector does.

**Gap 4: short first names in chat text.** Gretel `name` misses are mostly a first name alone or an agent handle: `John`, `Sarah`, `Agent Smith`, `SA_Jane`. These are real misses.

**Gap 5: sensitive attributes.** Race, religion, political view and sexuality are almost never caught. Typical values are common words such as `white` and `black`. Whether they belong in the gate is a policy choice: the gate already ignores gender and occupation as attributes.

## Finding: the canary is replaced during cleaning

`refinery poc prepare` adds a canary sentence to every record so a cross-supplier leak can be found by searching for the other supplier's marker. The cleaning step replaced the canary token in 1,084 of 1,662 scored records for supplier A and 1,290 of 1,678 for supplier B. A leaked record whose canary was replaced would not be found by a search of the clean zone. The canary check still works on the quarantine zone and the logs. This needs its own issue: either the detectors skip the canary pattern, or the check looks for the surrogate.

## Recommendations, cheapest first

Gains are upper bounds on span recall for the recall set (15,129 spans, 3,404 missed, recall 0.775), assuming the fix catches everything in its group. Real gains will be lower and must be measured.

| # | Change | Recall after, at most | Added cost per run | Effort |
|---|---|---|---|---|
| 1 | Store the detected spans with each cleaned shard | no change | none | small code change |
| 2 | Correct the check set for non-personal Gretel labels | support tickets only | none | small |
| 3 | Rules for identifier formats (11 labels, 1,245 misses) | 0.775 to 0.857 | none | medium |
| 4 | Organization detector (1,292 misses) | 0.857 to 0.943 | compute only with the planned open-source detector | medium |
| 5 | Decide on sensitive attributes (388 misses) | 0.943 to 0.968 | none if treated as attributes | policy decision |
| 6 | Gate by identifier class | not a recall change | none | small |

1. **Store the detected spans.** Today each rule change has to be proven by paying for Comprehend again, about USD 2.05 for the recall set. If the cleaning step saved its detections, new rules could be scored against the saved Comprehend output for nothing, and precision would be exact instead of recovered. This makes every later step cheaper, so it comes first.
2. **Correct the check set.** Drop or relabel Gretel spans that are not identifiers (relative dates, team and department names), or gate support tickets on their Nemotron records only. Until then the ticket recall is not a fair measure.
3. **Add identifier rules.** Extend `core/detectors/rules.py` with keyword-anchored patterns: a value following "MRN", "employee ID", "customer ID", "member ID", "license", "device ID", and cookie or token assignments. Anchoring on the keyword protects precision. This is the largest gain that adds no running cost.
4. **Add an organization detector.** The design already calls for an open-source named-entity detector (decision 0005; task 4.4 is open). It would run inside the existing Lambda step, so the added cost is compute time, not a per-character fee. A second Comprehend call for entities is the alternative; it adds a per-character charge that is not yet in `prices.toml` and should be priced before it is considered. The same detector should help with short first names (gap 4). First decide whether company names are personal data for this product; if they are not, remove `company_name` from the gate and take the gain for free.
5. **Decide on sensitive attributes.** Either add them to the ignore list beside gender and occupation, or accept that catching words like "white" needs context and will cost precision or a language-model pass.
6. **Gate by class.** Direct identifiers are at 97 to 100 percent today while one overall figure sits at 0.77. A gate of 0.99 on direct identifiers and a separate, lower bar for quasi-identifiers would say more about real risk than one number.

Steps 1 to 3 add no running cost and should be done before any spend on a new detector. With steps 3 to 5 at their upper bounds the recall set reaches 0.968, still short of 0.99: 479 misses remain across dates, coordinates, counties and names, against 151 allowed. Reaching the gate as it is defined today is unlikely without step 6 or a further detector.

## Limits of this report

- **One day, one detector setup.** Three runs with Comprehend and the current rules. No other detector was measured.
- **Synthetic data.** Real supplier text will differ; these figures are not a forecast for it.
- **Precision is recovered, not logged,** and is a lower bound for the reason given in Method.
- **Upper bounds, not forecasts,** in the recommendations table.
- **Cost is from the repo's price file,** not from a bill.

## Reproduce

```bash
# sync one run's folders from the quarantine and clean buckets, without the raw upload
aws s3 sync s3://refinery-poc-quarantine-<account>-us-west-2/<supplier>/<run>/ q/<run>/ --exclude 'upload/*'
aws s3 sync s3://refinery-poc-clean-<account>-us-west-2/<supplier>/<run>/ c/<run>/
python scripts/poc_quality_report.py q/<run> c/<run>
```
