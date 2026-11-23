# 0027. Human labeling after AWS, Google Cloud and Azure stopped selling it: a self-hosted open-source tool in our account, labelers under contract, and labeling treated as an investment

**Status:** proposed · **Date:** 2026-11-22 · **Issue:** [#34: Human labeling rests on Ground Truth, which is closed to new customers, and nothing records what a de-identification seller must prove](https://github.com/espin086/refinery/issues/34)
**Amends:** [ADR 0006](0006-labeling-on-aws-services.md) (Ground Truth as the labeling service) and
[ADR 0016](0016-outsourcing-redaction-and-labeling.md) (the three workforce tiers).

## Why this decision is needed now

Every labeled dataset Refinery sells needs people to check a sample of the labels, and ADR 0006
built that check on SageMaker Ground Truth. Between October 2024 and September 2026 all three large
clouds stopped offering human labeling to new customers:

| Cloud | Service | What happened | Source |
|---|---|---|---|
| AWS | SageMaker Ground Truth | Closed to new customers (AWS docs); the **2026-07-30** date is from the June 2026 AWS update and was not re-confirmed on 2026-11-23. Existing customers keep it, apparently without the Mechanical Turk workforce after 2026-09-30 (Carnegie Mellon notice) | [AWS docs](https://docs.aws.amazon.com/sagemaker/latest/dg/sms.html), [AWS service availability update, June 2026](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-service-availability/) |
| AWS | Ground Truth Plus (AWS-managed labelers) | End of support **2026-06-30** | Same AWS update |
| AWS | Mechanical Turk, and its worker type in Ground Truth | Closed **2026-09-30** | [TechRepublic](https://techrepublic.com/article/news-amazon-mechanical-turk-shutdown/), [Carnegie Mellon notice](https://www.cmu.edu/research-compliance/human-subjects-research/documents/amazon-mturk-closure-information-website-1.pdf) |
| Google Cloud | Vertex AI Data Labeling Service | Shut down **2024-10-03**; Google points to partners in its Marketplace | [Vertex AI deprecations](https://docs.cloud.google.com/vertex-ai/docs/deprecations) |
| Azure | Azure Machine Learning data labeling | Retirement scheduled for **2026-09-30**; Microsoft points to vendor companies in Azure Marketplace | [Microsoft Learn](https://learn.microsoft.com/en-us/azure/machine-learning/how-to-outsource-data-labeling) |

The refinery repository's first commit is 2026-11-19, so the AWS account very likely counts as a
new customer and cannot use Ground Truth. **Unverified:** the AWS session had expired when this was
written. The test is whether `aws sagemaker list-workteams` succeeds and a private workforce can be
created; if it can, the account is an existing customer.

**Answer.** Run an open-source labeling tool ourselves inside the clean-zone account, and contract
labelers from a labeling company to sign in to it. Cleaned text never leaves AWS, and no cloud's
product decision can switch our labeling off again. Spend on human labels as an investment. The
fixed audit from [ADR 0026](0026-economics-of-deidentification-and-labeling.md) pays back through
three returns, set out in point 3.

## Supporting points

### 1. A self-hosted tool keeps the data in AWS and the decision with us

| Option | Cleaned text leaves our AWS account | Cost model | Main risk |
|---|---|---|---|
| **Self-hosted [Label Studio](https://github.com/HumanSignal/label-studio) Community (Apache-2.0) on Fargate in the clean-zone account** (chosen) | No | Fargate time only while a labeling job is open; nothing billed while idle | We run it: upgrades, sign-in, backups of the task database |
| Self-hosted [Argilla](https://github.com/argilla-io/argilla) (Apache-2.0) | No | Same | Built around feedback on model outputs; needs a search database, heavier to run while idle-free |
| Ground Truth, if the account is an existing customer | No | Per object, about USD 0.08 (unverified) | Maintenance mode with no new features; vendor workforces in it are tied to its future |
| A vendor's own platform (Scale, Surge, Labelbox, Toloka and others) | Yes | Custom quotes | A sub-processor holding supplier text in its own systems; ADR 0016 option C |
| Azure or Google Marketplace labeling partners | Yes, to the partner or to another cloud | Contract | Same as the row above, plus a second cloud |

Label Studio is chosen over Argilla because text classification is its core case and its Community
edition needs only PostgreSQL, which can run in the same Fargate task with its data in encrypted EFS,
stopped between jobs. Both are actively maintained (last commits 2026-11-23 and 2026-11-16, read from
GitHub). [doccano](https://github.com/doccano/doccano) (MIT) is a lighter fallback whose last commit
was 2026-04-14.

### 2. The workforce tiers survive without Ground Truth

ADR 0016's tiers are about who sees what, not which AWS product they log in to:

| Tier | Before | Now |
|---|---|---|
| 1, private | Ground Truth private workforce | Owner and contractors under NDA sign in to our Label Studio |
| 2, vendor | Ground Truth vendor workforce | A labeling company's staff under a contract and data processing agreement sign in to our Label Studio; they never receive files |
| 3, public | Mechanical Turk | **Removed.** No public crowd remains on AWS; a crowd outside AWS would receive cleaned text in its own systems and needs its own ADR |

Vendor rates for general text annotation are quoted at about USD 15 to 25 an hour in the US and less
offshore ([Upwork guide](https://www.upwork.com/resources/data-annotation-outsourcing), Tier C;
quotes needed). At 80 records an hour (ADR 0010, class A) that is about USD 0.19 to 0.31 a judgment,
before the vendor's margin is known.

### 3. Is human labeling really a cost? It is spent like one and returns like an investment

The fixed audit in ADR 0026 is 4,802 judgments per dataset, about USD 920: USD 900 of labeler time at USD 15 an hour and about USD 17 of Fargate time. It
buys three things:

1. **The price of the labeled product.** Labeled data is a separate sales channel with its own revenue
   ([ADR 0023](0023-rights-ledger.md)), and a buyer pays for labels whose accuracy is measured. The
   audit is that measurement. It pays for itself if it lifts the archive's price by the share below:

   | Sale price of the archive | Price lift that repays the audit |
   |---|---|
   | USD 10 thousand | 9.2% |
   | USD 50 thousand | 1.8% |
   | USD 100 thousand | 0.9% |

   The premium a buyer pays for human-verified labels over model labels has no verified source (class
   A); the first priced offer for both tiers measures it.
2. **A cheaper labeler.** Human labels are the training and test set for the small classifier in
   [ADR 0021](0021-pre-labels-classifier-models-vs-llms.md). If the classifier passes that ADR's
   bake-off, it replaces an LLM pre-labeler. Against a Flash-class model (about USD 493 per GB) one
   10 GB archive saves about USD 4,928 against USD 920 spent: repaid within the first archive. Against
   Claude Haiku 5.5 (about USD 65 per GB on demand, ADR 0025's price) it saves about USD 646 per 10 GB
   archive, so the audit is repaid during the second archive of that dataset type, then saved again on
   every later one.
3. **A reusable gold set.** The audit set of one dataset type checks every later archive of that
   type, and checks the vendor's own accuracy, so its cost is spread over every archive sold. That is
   the economy of scale in labeling: the people cost is per dataset type, not per record.

What would make it a pure cost: a buyer who pays nothing extra for verified labels, and a classifier
that never passes the bake-off. Both are measured by work already planned.

## Consequences

- `aws/groundtruth.py` (157 lines) is replaced by a labeling backend port with a Label Studio adapter;
  its two callers (`labeling/verify.py`, `ops/labeling.py`) move to the port. Judgments keep going to
  the same label ledger ([ADR 0011](0011-label-store-s3-ledger.md)). This needs its own OpenSpec change.
- `prices.toml` loses `mturk_per_judgment` and `groundtruth_per_object` (unless the account turns out
  to be an existing customer) and gains a vendor hourly rate and Fargate per-hour prices.
- Runbook 04 (labeling) is rewritten for the new tool.
- A vendor contract and data processing agreement are needed before tier 2 is used.

## Options considered

| Option | Why not |
|---|---|
| Stay on Ground Truth | Not available to a new customer; maintenance mode even for an existing one |
| No people at all, model labels only | Cheapest, but nothing measures label quality, so the labeled tier cannot be sold as verified |
| A vendor platform end to end | Cleaned supplier text leaves AWS and every supplier contract has to name the vendor |

## Revisit when

The account turns out to be an existing Ground Truth customer, AWS announces a successor to Ground
Truth, or a supplier's grant forbids any outside labelers (then tier 1 only).
