# 0025. Mechanical Turk and Ground Truth are retired: human verification needs a new home

**Status:** proposed · **Date:** 2026-11-24
**Supersedes in part:** [ADR 0006](0006-labeling-on-aws-services.md) (human verification on SageMaker Ground Truth) and [ADR 0016](0016-outsourcing-redaction-and-labeling.md) (the public tier on Amazon Mechanical Turk). The rest of both records stands: a model pre-labels every record, people verify a slice, and work goes to a private or vendor tier within what the supplier's grant allows.

## Context

The plan put human label checks on two Amazon services. Both are gone for us.

| Fact | Source | Status |
|---|---|---|
| Amazon Mechanical Turk closed permanently on 2026-09-30. Amazon stopped taking new customers on 2026-07-30 and announced the closure on 2026-08-25 | [CNBC, 2026-08-25](https://www.cnbc.com/2026/08/25/amazon-service-that-jeff-bezos-called-artificial-ai-is-shutting-down.html), [TechRepublic](https://www.techrepublic.com/article/news-amazon-mechanical-turk-shutdown/), [the service's own help page](https://www.mturk.com/help), read 2026-11-24 | verified in several sources |
| SageMaker Ground Truth moved to maintenance mode with a new-customer stop date of 2026-07-30. Existing customers keep access; no new features | [AWS service availability updates, June 2026](https://aws.amazon.com/about-aws/whats-new/2026/06/aws-service-availability/), as summarized by [Classmethod](https://dev.classmethod.jp/en/articles/aws-service-lifecycle-summary-20260630/), read 2026-11-24 | secondary reading of the AWS page; confirm in the console |
| Ground Truth Plus ended on 2026-06-30 | same | same |
| Some articles say Ground Truth itself closes on 2026-09-30; the AWS-based sources say it does not | [Encord](https://encord.com/blog/amazon-mturk-sagemaker-shutdown-alternative/) and others | conflicting |

Our AWS account has never been provisioned, so it is a new customer. Whichever reading of the
Ground Truth dates is right, we cannot start on it, and a service with no future is the wrong
place to build.

## Decision

1. **Ground Truth and Mechanical Turk are removed from the design.** Nothing new is built on
   either.
2. **The public crowd tier is withdrawn.** Workforce tiers are `private` (us and contractors
   under NDA) and `vendor` (a labeling company under contract). The grant field for a public
   tier stays readable and is refused.
3. **Human verification stays behind the `LabelingBackend` port.** What changes is the adapter,
   not the pipeline: the verification set, the consolidation, the label ledger and the
   scorecard are untouched.
4. **The replacement is chosen by a short spike between two options**, both with no idle cost:
   - a small labeling page served by the link broker, as the upload and download pages are
     today. It fits the first task, picking one category for a short text, and adds no service;
   - an open-source labeling tool (Label Studio or Argilla) started for a batch and stopped
     after it, the alternative ADR 0006 already named, for tasks that need a richer screen.
   Labeler sign-in keeps the Cognito pool the labeling stack already defines.
5. **Vendors work in our tool or receive cleaned excerpts by signed links.** Which is settled
   per vendor contract.
6. **The proof run's 5,000 human labels come from people we engage directly**: the owner's
   500-record audit set and two or three contractors under NDA
   ([decision 25](../decision-log.md)). Decision 33's plan to use Mechanical Turk for the
   rest, three workers a record, is void. One label a record is about 63 hours at the assumed
   80 records an hour; the owner decides whether to keep 5,000 or lower the bar.

## Options considered

| Option | Why not, or when |
|---|---|
| Stay on Ground Truth | Closed to new customers and in maintenance mode |
| Another public crowd marketplace | None was evaluated, and an anonymous crowd was already the tier with the most supplier risk. Reconsider only if simple-task volume outgrows private and vendor teams |
| A hosted labeling platform with per-seat fees | A monthly fee whether or not anyone labels, which breaks [ADR 0001](0001-aws-serverless-zero-idle-cost.md); and cleaned text leaves our account |
| Amazon Augmented AI | Built for live review loops, and it lost the same crowd workforce |
| People label nothing; sell model-labeled data only | Possible for early sales, but the `human-verified` tier and the audit that catches a model's consistent mistakes both need people |

## Consequences

- **What still works as built:** upload, cleaning, model pre-labels, publishing at the `clean`
  and `model-labeled` tiers, and training.
- **What must be rebuilt before a `human-verified` dataset or the proof run's human-label
  measure:** `src/refinery/aws/groundtruth.py`, the `gt_pre` and `gt_post` handlers,
  `infra/stacks/labeling/groundtruth.tf`, `refinery label verify`, runbook 04, and the
  `human-labeling`, `sourcing` and `poc-validation` specs of change 0001. That is a new
  OpenSpec change; this record does not make it.
- **Cost:** Ground Truth's per-object fee goes away. Labeler pay stays. Neither replacement
  bills while idle.
- **Scale:** without a crowd, human labeling grows only with contractors and vendors. That
  raises the value of the open question in [ADR 0021](0021-pre-labels-classifier-models-vs-llms.md):
  better-calibrated model labels mean fewer records need a person.
- **Suppliers:** one less thing to ask. No supplier has to decide whether anonymous workers
  may see excerpts.
- **Diagrams and plan text** that name the two services are corrected where they describe the
  target design. Earlier ADRs and the foundation change keep their text and are read with
  this record.

## Revisit when

The spike picks the replacement, a vendor is signed, Amazon reverses course, or human
labeling becomes the limit on how many suppliers can be served.
