# 0026. Economics of de-identification and labeling: build de-identification, automate labeling, buy human hours, do not sell de-identification as a service yet

**Status:** proposed · **Date:** 2026-11-22 · **Issue:** [#32: No measured answer to whether de-identification and labeling should be done in-house, bought, or sold as a service](https://github.com/espin086/refinery/issues/32)
**Amends:** [ADR 0016](0016-outsourcing-redaction-and-labeling.md) (the public tier no longer exists)
and [ADR 0006](0006-labeling-on-aws-services.md) (how much human work a dataset gets).

## Why this decision is needed now

A supplier archive sells for about USD 10 thousand to 100 thousand
([market reference](../2026-11-19-market-reference-operating-data-broker.md); one owner estimate,
no closed deal). That price does not grow with the size of the archive, but every cost of cleaning
and labeling it does. Before the platform cleans and labels real data for training, we need to know
which stages to run ourselves, which to buy, and whether de-identification is a business of its own.

**Answer.** Run de-identification ourselves: it costs 34 to 157 times less (1 GB to 100 GB archives) than the one vendor
with a published realistic-surrogate price, and the liability stays with us either way. Label with
models, and buy a fixed number of human hours per dataset instead of human review of a share of
records. Do not sell de-identification as a service until the method has an outside review and three
suppliers have gone through it; then sell the clean room as software run in the customer's own
account, not as a service that receives their data.

## Supporting points, most consequential first

### 1. Human review of a share of records would bankrupt every large archive

ADR 0006 sends low-confidence records (about 17 percent here: 15 percent low confidence plus a 2
percent audit, class A) to two people each. For a 10 GB archive that is 3.46 million judgments,
about USD 926 thousand at USD 15 an hour, against a sale of 10 to 100 thousand. Human cost must not
grow with records.

A fixed audit sample does what the review is for, which is measuring label quality: 2,401 records
estimate agreement within 2 points at 95 percent confidence (`n = 1.96² × 0.25 / 0.02²`), so two
people each on that sample is 4,802 judgments, about **USD 920 per dataset at any size** (USD 900 of labeler time plus about USD 17 of Fargate time for the self-hosted labeling tool in [ADR 0027](0027-human-labeling-after-the-clouds-left.md); Ground Truth is closed to new customers, so its USD 0.08 per object no longer applies). Records
below the confidence threshold are dropped from the labeled product or published at the
model-labeled tier, not sent to people.

### 2. Archive size decides the margin, and two cost choices decide it most

Gross margin before the supplier's revenue share, per archive:

| Archive | Today's stack, Flash-class LLM pre-labels | Today's stack, Claude Haiku 5.5 pre-labels | Lean stack: open model only, small classifier pre-labels |
|---|---|---|---|
| 1 GB (1.0 million records) | cost USD 3.1 thousand; margin 69% at 10k, 97% at 100k | cost USD 2.7 thousand; 73% at 10k, 97% at 100k | cost USD 1.6 thousand; 84% at 10k, 98% at 100k |
| 10 GB (10 million records) | cost USD 11.6 thousand; **minus 16% at 10k**, 88% at 100k | cost USD 7.4 thousand; 26% at 10k, 93% at 100k | cost USD 2.3 thousand; 77% at 10k, 98% at 100k |
| 100 GB (100 million records) | cost USD 88.6 thousand; **minus 77% at 50k**, 11% at 100k | cost USD 45.8 thousand; 8% at 50k, 54% at 100k | cost USD 9.2 thousand; 8% at 10k, 91% at 100k |

Every column includes de-identification on Comprehend plus the open model (the lean column: open model
only), the fixed audit at USD 920 and the owner's 6 hours. The Flash-class column prices pre-labels at
about USD 493 per GB. The Haiku column uses ADR 0025's list price (USD 0.10 in and 0.50 out per million
tokens, read 2026-11-22) at 546 input and 20 output tokens a record: about USD 65 per GB on demand, half
that by batch. These figures adjust the first draft's totals for the two changes; they are not a full
rerun of the cost model.

The two choices:

- **Pre-labels.** The Bedrock model in `prices.toml` (USD 3 and 15 per million tokens) costs
  USD 20 thousand for a 10 GB archive, more than all of de-identification. A Flash-class model costs a
  quarter of that, Claude Haiku 5.5 about a thirtieth (USD 646 on demand), and a small classifier ([ADR 0021](0021-pre-labels-classifier-models-vs-llms.md))
  costs Lambda time only.
- **Detection.** Comprehend is 80 to 90 percent of de-identification cost. Its volume tiers bring
  it from about USD 1,060 per GB at 1 GB to about 300 per GB at 100 GB. The open model alone costs
  about USD 75 per GB. Its recall without Comprehend has not been measured; that measurement decides
  whether the lean column is real.

### 3. Buying de-identification costs far more and moves no liability

| Option | Cost for 10 GB | Realistic, consistent surrogates | Raw text leaves our AWS account |
|---|---|---|---|
| **In-house, today's stack** | **USD 5.9 thousand** (USD 593 per GB) | Yes, after the planned consistent-surrogates change | No |
| In-house, open model only | USD 1.4 thousand (137 per GB), recall unmeasured | Yes, after the planned consistent-surrogates change | No |
| [Private AI](https://private-ai.com/en/pricing/), hosted, list | USD 600 thousand at USD 0.00006 a character; one reported enterprise contract was USD 46 thousand a year ([Vendr](https://vendr.com/buyer-guides/private-ai), one deal) | Yes | Yes, unless self-hosted |
| [Tonic Textual](https://www.tonic.ai/pricing) | Rate per 1,000 words not published; each USD 0.01 per 1,000 words is about USD 17 thousand | Yes | Yes, unless self-hosted |
| [Google Sensitive Data Protection](https://cloud.google.com/sensitive-data-protection/pricing) | About USD 46 at USD 3 per GB inspected and 2 per GB transformed (localized pages disagree) | No: tokens such as `PERSON(10):x9f…`, not names | Yes |

We license the data and sign the buyer contract, so a re-identification claim reaches us whoever ran
the scrub; a hosted vendor also becomes a sub-processor every supplier contract has to name. The only
cheap option does not produce the product. The build cost (the planned consistent-surrogates change, not yet written; estimated at eleven tasks, about 30
hours) is repaid by the first archive against any vendor that does.

### 4. The public crowd is gone

Amazon closed Mechanical Turk on 2026-09-30 and removed its worker type from SageMaker Ground Truth
([TechRepublic](https://techrepublic.com/article/news-amazon-mechanical-turk-shutdown/),
[Carnegie Mellon closure notice](https://www.cmu.edu/research-compliance/human-subjects-research/documents/amazon-mturk-closure-information-website-1.pdf)).
Tier 3 of ADR 0016 and `mturk_per_judgment` in `prices.toml` no longer describe anything we can buy.
Human hours come from a vendor workforce under contract (tier 2) or from the owner (tier 1).

### 5. Buy the human hours; the owner's time is the scarcer input

The fixed audit is 60 labeler-hours per dataset at 80 records an hour. Done by the owner that is
USD 6,000 at an opportunity cost of USD 100 an hour, and a week of work per supplier. Bought from a
vendor at USD 15 an hour (US general annotation is quoted at USD 15 to 25,
[Upwork](https://www.upwork.com/resources/data-annotation-outsourcing); managed offshore vendors
lower) it is about USD 920. The owner keeps a small slice of the audit to check the vendor's agreement.

### 6. De-identification as a service: attractive on paper, not yet

Our cost per GB falls from about USD 593 at 10 GB a month to 361 at 1,000 GB as Comprehend's tiers
apply, so at a price of USD 2,000 per GB the gross margin would be 70 to 82 percent, and at 5,000 per
GB 88 to 93 percent, with list competitors at USD 60,000 per GB. Three things stop it now:

- **Liability without a cap.** A service receives other companies' raw personal data. That needs a
  SOC 2 report, cyber and errors-and-omissions insurance and contracts we have not priced.
- **No proof yet.** Surrogate consistency is unmeasured (`ops/poc.py` reports it as "not
  measured") and the method has no outside review.
- **A different sales motion.** Enterprise security reviews, not data licensing.

The version with lower liability already exists in the design: the clean room is a separate stack that
can be deployed into another company's AWS account (ADR 0016 option A). Selling that, licensed and
run in the customer's account, means we never hold their raw data.

## Parameters

| Parameter | Value | Class | Source |
|---|---|---|---|
| Characters per record | 983 | M | PoC pool, 7,744,860 characters over 7,882 records |
| Comprehend units per million characters | 11,267 | M | PoC pool, 87,261 units with the 3-unit minimum |
| Comprehend price tiers | USD 0.0001, 0.00005, 0.000025 per unit above 0, 10 and 50 million units | M, unverified | [CloudZero](https://www.cloudzero.com/blog/amazon-comprehend-pricing/); the AWS table did not load |
| Open model time | 1.5 s a record on 3,008 MB Lambda | M | [methodology report](../../docs/reports/2026-11-22-pii-redaction-methodology.md) |
| Lambda price | USD 0.0000166667 per GB-second | M | `prices.toml` |
| Records per labeler-hour | 80 | A | ADR 0010 |
| Labeler rate | USD 15 an hour | R: 6 to 25 | Upwork guide and vendor pages, Tier C |
| Labeling tool time | about USD 0.10 an hour, one week open per audit (USD 17) | A | Fargate, 2 vCPU and 4 GB; rate not read this session ([ADR 0027](0027-human-labeling-after-the-clouds-left.md)) |
| Haiku 5.5 price | USD 0.10 in, 0.50 out per million tokens | M | Anthropic list price, read 2026-11-22 ([ADR 0025](0025-train-on-business-data-labeler-first.md)) |
| Share of records sent to people under ADR 0006 | 17% | A | ADR 0006 thresholds, not yet measured |
| Pre-label tokens per record | 546 in, 20 out | D | characters ÷ 4 plus a 300-token prompt |
| Owner hours per archive | 6, at USD 100 an hour | A | none |
| Sale price per archive | USD 10 to 100 thousand | A | owner's earlier research |
| Outside review of the method | not priced | A | no published prices found; the planned consistent-surrogates change gets quotes |

## What would change this decision

- The open model alone misses much more than Comprehend plus the model: the lean column is then
  not available, and 100 GB archives need a higher price or a volume discount from AWS.
- A buyer contract requires human review of every label: price that dataset per record, not per archive.
- A real sale lands well outside USD 10 to 100 thousand.
- Three suppliers through the consistent-surrogates change with an outside review passed: reopen point 6.

## Follow-ups

- Measure recall of the open model without Comprehend on the PoC check set (no new spend; the spans
  are cached).
- Replace the 17 percent human share in ADR 0006 with the fixed audit sample, in its own change.
- Remove Mechanical Turk from ADR 0016's tiers and from `prices.toml`.
- Ask counsel what a de-identification service would need in contracts and insurance before point 6
  is reopened.
