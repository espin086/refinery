# refinery

## What this is

Refinery turns business text into licensed training data. A company (the supplier) hands over
text it has the right to license. Refinery removes personal information, sends the cleaned
records to human labelers, and publishes versioned JSONL datasets that an AI developer (the
buyer) can train on. It can also run a short training job on a dataset to prove the data is
useful, then remove the training infrastructure.

The business sells four products from the same supplier text: de-identified data, labeled
data, the weights of a model trained on it, and paid access to a model it hosts
([ADR 0022](../context-lake/decisions/0022-four-products-one-rights-chain.md)). The platform
therefore has two customers with opposite worries: a supplier who needs proof nothing
personal left the building and that its text was sold only in the ways it agreed to, and a
buyer who needs proof of where every record or model came from and that it may be used.
There are four kinds of buyer, one per product, and what each needs is in
[change 0004's design](changes/0004-products-and-rights-ledger/design.md).

It runs on AWS, costs close to nothing while idle, and is built from
[espin086/template-python-cli](https://github.com/espin086/template-python-cli).

## Where things live

| Thing | Path |
|---|---|
| Specs and changes | `openspec/` |
| Architecture diagrams (C4 levels 1 to 3, deployment, run sequence) | `context-lake/architecture/c4.md` |
| Architecture decision records | `context-lake/decisions/` |
| Market and research notes | `context-lake/` |
| Package (after the scaffold task lands) | `src/refinery/` (`core/` pure, `cli/`, `aws/`, `handlers/` adapters) |
| Dataset type plugins | `src/refinery/dataset_types/<type>/` |
| Infrastructure as code | `infra/` (Terraform: `modules/`, `stacks/`, `bootstrap/`) |
| Runbooks, one per alert | `context-lake/runbooks/` |
| Gates and release | `.github/workflows/`, inherited from the template |

## The six rules

Every proposal, design and review is checked against these. Each has an ADR with the options
that were rejected.

### 1. Zero idle cost

A resource that bills by the hour while no data is moving is not allowed in the platform
stacks. That rules out NAT gateways, load balancers, provisioned databases, OpenSearch
domains, EKS clusters, SageMaker endpoints and notebook instances. Pay-per-request services
(S3, Lambda, Step Functions, SQS, EventBridge, DynamoDB on-demand, Fargate tasks that exit,
SageMaker training jobs) are the default. An exception needs its own ADR with the monthly
cost. A test over the Terraform plan enforces the list. One exception is planned: a hosted
model deployment may bill by the hour only while a buyer's license covers it
([ADR 0024](../context-lake/decisions/0024-selling-and-hosting-models.md)).
See [ADR 0001](../context-lake/decisions/0001-aws-serverless-zero-idle-cost.md).

### 2. The PII boundary

Raw supplier text exists only in the quarantine zone, encrypted with that supplier's key.
It lives with the de-identifier in a clean room stack that can sit in its own account.
The de-identification stage is the only compute that reads it. Labelers, labeling models, exporters, training
jobs and operators' ad hoc queries read the clean zone only. A record crosses the boundary
only after the detectors ran and the batch passed its measured recall gate.
See [ADR 0005](../context-lake/decisions/0005-pii-removal-open-source-detectors.md).

### 3. The rights gate

Every pipeline run starts by checking that the supplier has an active rights grant covering
the requested use. No grant, expired grant or revoked grant means the run stops before it
reads data. Exports check again, against the buyer's license. A grant states a right for
each sales channel (clean data, labeled data, training, model weights, hosted model), and every sale, delivery
and deployment is checked against all the grants behind the dataset or model being sold
([ADR 0023](../context-lake/decisions/0023-rights-ledger.md); planned in change 0004).
See [ADR 0009](../context-lake/decisions/0009-rights-gate-keys-and-audit.md).

### 4. Dataset types are plugins

The pipeline knows stages, not formats. A dataset type (support tickets, chat threads,
documents, code review, call transcripts) is one plugin that supplies a parser, a
de-identification policy, a labeling template and an exporter. Adding a type adds a plugin
folder and its tests. It does not add a state machine, a bucket or a Lambda.
See [ADR 0007](../context-lake/decisions/0007-dataset-type-plugins-and-jsonl.md).

### 5. Ports and adapters

Logic in `core/` is pure and tested against known answers. It depends on ports the project
owns (`ObjectStore`, `Detector`, `LabelingBackend`, `TrainingBackend`, `GrantLedger`). AWS
services sit behind adapters. This is what lets a managed service be swapped for a cheaper
one when volume changes the math, and it is inherited from the template's layering test.

### 6. Tenants never mix

The supplier is the tenant boundary. Four independent layers (addressing, per-supplier keys,
per-shard data roles with session tags, and process rules such as one supplier per labeling
job and single-supplier dataset versions) each stop a cross-tenant read, and a canary leak
test proves it on every deploy. A proposal that touches storage, identity, jobs or exports
says which layers it affects.
See [ADR 0015](../context-lake/decisions/0015-tenant-isolation.md).

## Throughput

The platform is sized by a formula, not by guesswork: wall-clock time is characters divided
by (rate per worker times workers). Targets are 15 minutes for 1 GB and 4 hours for 100 GB
to the clean zone, with a quotable sample inside an hour. People verify labels on a slice and
never gate publishing. A proposal that adds a stage states its rate per worker and the first
quota that limits it.
See [ADR 0010](../context-lake/decisions/0010-throughput-targets-and-scaling.md).

## Observability

Telemetry never contains record text: logs, metrics and traces carry ids, counts and
durations only. Every stage reports its rate, every failure that needs a person raises an
alert, and every alert has a runbook. A proposal that adds a stage says what it logs, what
it measures and what should page the operator.
See [ADR 0012](../context-lake/decisions/0012-observability-and-alerting.md).

## Proof before real data

The whole path is proven on a public synthetic dataset with ground truth, and scored, before
a real supplier's data is ingested. See
[the PoC dataset note](../context-lake/2026-11-19-poc-dataset-candidates.md).

## Contribution sequence

GitHub issue, then an OpenSpec planning PR merged by the maintainer, then small implementation
PRs of one to three tasks each. A change that adds or replaces a major service also adds or
supersedes an ADR, and updates the C4 file in the same PR.

## Outside this repo

Two things decide whether the brokerage earns money and neither is code: a clean chain of
rights from each supplier to each buyer, and a signed buyer. Selling personal information of
people with no direct relationship to the seller can make a business a registered data broker
in California ([CPPA data broker registry](https://cppa.ca.gov/data_brokers)). Counsel rules
on the rights chain and on registration before any real supplier data is ingested. The
platform's job is to make the answer provable: grants, lineage and de-identification
measurements are records, not promises.
