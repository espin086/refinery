# Second PII scan: Comprehend entity detection against Presidio, and the full rerun

**Date:** 2026-11-22. **Stage:** `poc`, us-west-2. **Issue:** #25. **Earlier report:** `2026-11-21-poc-cleaning-quality.md` (PR #23).

## Why this report exists

The first PoC cleaning runs were held at a recall of 0.77 to 0.81 against a gate of 0.99. Most misses were company names and identifier formats that Amazon Comprehend's PII detection does not return. This report measures two ways to add a second scan, picks one, reruns the whole cleaning process on AWS with it, and states what it costs.

## Summary

- **A second scan with Comprehend entity detection lifts recall from 0.798 to 0.944** across the three PoC files, measured on AWS. Precision falls from 0.948 to 0.864 and F1 rises from 0.846 to 0.888.
- **It doubles the detection cost.** The second call is billed per character like the first: about USD 7.74 more for the 7.74 million characters of the PoC pool, if entity detection is priced like PII detection (see Cost).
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

| Item | Characters | Cost at USD 0.0001 per unit |
|---|---|---|
| PII detection alone, full pool (the first runs) | 7,744,860 | about USD 7.74 |
| Second scan, full pool (added by the rerun) | 7,744,860 | about USD 7.74 |
| PII detection plus second scan, full pool | | about USD 15.49 |
| Step 1 offline entity scan, scored records only (61,840 units) | 5,911,341 | about USD 6.18 |

- **Per million characters:** about USD 1.00 for PII detection alone, about USD 2.00 with the second scan.
- **What the extra dollar buys:** 14.6 points of span recall and 9,416 fewer missed tokens on this pool, for 6,404 more wrong replacements.
- **Presidio:** no per-character fee. The offline pass took 95 seconds of laptop CPU for 5.9 million characters. Running it in the pipeline needs a container-image function, because the model (about 400 MB) does not fit a zip package; that packaging work is the real cost and was not done.

## Recommendation

1. **Use the Comprehend second scan for the PoC.** It is one setting, it is measured on AWS, and at PoC volumes the extra cost is a few dollars.
2. **Keep it off by default.** The cost doubles at every volume, and the precision loss means more real text is replaced; a supplier with little organization or identifier content gains little.
3. **Fix the check set and decide on sensitive attributes next.** Those two account for most of what is still missed and cost nothing to run.
4. **Revisit Presidio only if Comprehend's per-character cost becomes the constraint** at production volume, and tune it before comparing again.
5. **Settle the canary (issue #24) first** if the clean-zone canary check matters for the PoC report.

## Limits

- Synthetic public data, one day, default settings for both tools.
- Precision is a lower bound and is recovered from text comparison, not logged.
- The entity-detection price is assumed, not read; costs are list-price estimates, not billed amounts.
- Presidio was measured offline only and never ran in the pipeline.
