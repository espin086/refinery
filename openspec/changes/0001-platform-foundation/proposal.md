# Platform foundation: ingest, de-identify, label, export, train

## Why

A data brokerage has nothing to sell until it can show a supplier that personal information
was removed and show a buyer where every record came from. Today `refinery` is an empty
repository. This change defines the first working platform so that one supplier's text can
go in and one licensed, labeled JSONL dataset version can come out, at a cost that stays near
zero while no data is moving.

The user-visible outcome, as commands:

```bash
refinery deploy                                     # create the platform stacks in one AWS account
refinery grant add --supplier acme --use training   # record the supplier's rights grant
refinery ingest ./export.zip --supplier acme --type support-tickets
refinery status <run-id>                            # ingest -> de-identify -> label -> ready
refinery dataset publish support-tickets --version 2026.12.0
refinery model import google/gemma-4-E4B-it@<revision>            # once per base model
refinery train run --dataset support-tickets@2026.12.0 --base google/gemma-4-E4B-it@<revision>   # ephemeral, removed after
make poc                                            # the whole path on a public synthetic dataset
refinery destroy                                    # remove everything except retained data buckets
```

## What Changes

- **Scaffold.** `refinery` is generated from
  [espin086/template-python-cli](https://github.com/espin086/template-python-cli)
  (`python scripts/rename.py refinery`), keeping its layering test, PR gates and release flow.
- **Infrastructure as code.** Terraform under `infra/`, with reusable modules and one root
  module per long-lived stack (`cleanroom`, `data`, `pipeline`, `labeling`, `observability`)
  plus a `training` stack applied per run, and policy tests over the plan.
  [ADR 0002](../../../context-lake/decisions/0002-infrastructure-as-code-terraform.md).
- **Data zones.** S3 zones `quarantine`, `clean`, `labeled`, `datasets` and `artifacts`, with
  a KMS key per supplier on the quarantine zone, and a DynamoDB on-demand control table.
  Quarantine, keys and the de-identifier form a clean room stack that can sit in its own account.
  [ADR 0003](../../../context-lake/decisions/0003-s3-zones-and-dynamodb-control-plane.md).
- **Pipeline.** S3 events through EventBridge and SQS into one Step Functions state machine
  whose stages are Lambda functions, with Fargate tasks for work that outgrows Lambda.
  [ADR 0004](../../../context-lake/decisions/0004-event-driven-orchestration.md).
- **PII removal.** Open-source detectors (rules, secrets scan, named-entity models) running
  in our own compute behind a `Detector` port, realistic surrogates that stay consistent
  across a supplier's sources, and a measured recall gate.
  [ADR 0005](../../../context-lake/decisions/0005-pii-removal-open-source-detectors.md).
- **Labeling on AWS services.** Amazon Bedrock batch inference pre-labels every clean record;
  a SageMaker Ground Truth private workforce verifies low-confidence records and an audit
  sample, behind a `LabelingBackend` port. Labelers see clean text only and can flag residual PII.
  [ADR 0006](../../../context-lake/decisions/0006-labeling-on-aws-services.md).
- **Datasets.** A canonical record envelope, dataset type plugins, and immutable JSONL dataset
  versions with checksums, a manifest and a datasheet. First type: `support-tickets`.
  [ADR 0007](../../../context-lake/decisions/0007-dataset-type-plugins-and-jsonl.md).
- **Training.** SageMaker training jobs on managed Spot, launched by a state machine, with a
  hard runtime limit and a reaper that deletes the run's stack.
  [ADR 0008](../../../context-lake/decisions/0008-ephemeral-training-sagemaker-spot.md).
- **Throughput.** Sharded fan-out sized by a formula, targets of 15 minutes for 1 GB and
  4 hours for 100 GB, a quotable sample within an hour, and per-stage rate metrics.
  [ADR 0010](../../../context-lake/decisions/0010-throughput-targets-and-scaling.md).
- **Supplier intake by link.** `refinery intake create` issues a one-time token; the supplier
  uploads large files in parallel parts through short-lived signed links from a link broker,
  with no AWS credentials.
  [ADR 0014](../../../context-lake/decisions/0014-supplier-intake-by-signed-links.md).
- **Tenant isolation.** The supplier is the boundary, enforced by addressing, per-supplier
  keys, per-shard data roles with session tags and process rules, and proven by policy tests,
  negative tests and a canary leak test.
  [ADR 0015](../../../context-lake/decisions/0015-tenant-isolation.md).
- **Outsourcing.** Redaction can be run by an independent party in its own AWS account;
  labeling can go to private, vendor or public (Mechanical Turk) workforces, chosen per task
  by expertise and per supplier by grant.
  [ADR 0016](../../../context-lake/decisions/0016-outsourcing-redaction-and-labeling.md).
- **Delivery.** `refinery dataset share` issues per-buyer signed download links and a delivery
  manifest with checksums, after a license check; the same link broker issues each download link on demand.
- **Governance.** A rights gate before every run, supplier approval before publish, an
  append-only audit trail and supplier-level deletion.
  [ADR 0009](../../../context-lake/decisions/0009-rights-gate-keys-and-audit.md).
- **Label store.** An append-only label ledger in S3, queryable through Athena; DynamoDB
  keeps per-job pointers only.
  [ADR 0011](../../../context-lake/decisions/0011-label-store-s3-ledger.md).
- **Observability and alerting.** Structured logs that never contain record text, fixed
  cardinality stage metrics, traces, one dashboard, and urgent and notice alerts with runbooks.
  [ADR 0012](../../../context-lake/decisions/0012-observability-and-alerting.md).
- **Gemma training.** QLoRA fine-tuning of Gemma 4 models from weights imported once into S3,
  with a base against tuned evaluation in every run.
  [ADR 0013](../../../context-lake/decisions/0013-gemma-fine-tuning-on-aws.md).
- **Proof of concept.** An end-to-end run on the public synthetic dataset
  `nvidia/Nemotron-PII`, scored against its ground truth, required before real data.
  [Dataset candidates](../../../context-lake/2026-11-19-poc-dataset-candidates.md).
- **Cost controls.** A policy test that fails a Terraform plan containing an hourly-billed
  resource, cost allocation tags, and an AWS Budgets alarm.
  [ADR 0001](../../../context-lake/decisions/0001-aws-serverless-zero-idle-cost.md).

## Capabilities

New capabilities, one spec each under `specs/`:

| Capability | What it promises |
|---|---|
| `ingestion` | A supplier file lands encrypted in quarantine and starts a run |
| `pii-removal` | No record leaves quarantine before detectors ran and the recall gate passed |
| `human-labeling` | A model pre-labels every record, people verify a slice, labels come back joined to records |
| `throughput` | A 100 GB archive is clean in hours, a quotable sample in one, and people never gate publishing |
| `dataset-types` | A new kind of data is a plugin, not a new pipeline |
| `dataset-export` | A published dataset version is immutable, checksummed JSONL with lineage |
| `training-jobs` | A training run creates its infrastructure and leaves none behind |
| `governance` | Nothing runs without a rights grant, and everything that ran is on record |
| `tenant-isolation` | Suppliers' data never mixes, and the platform proves it on every deploy |
| `sourcing` | In-house or outsourced redaction and labeling are settings, capped by each supplier's grant |
| `observability` | The operator is told when a human is needed, and telemetry never contains record text |
| `poc-validation` | The whole path is proven and scored on a public synthetic dataset before real data |
| `cost-controls` | The platform bills close to nothing while idle, and a test keeps it that way |

## Idle cost and cost drivers

| Resource | Bills while idle | Unit cost driver |
|---|---|---|
| S3 zones | Storage only | GB-month, requests |
| KMS key per supplier | A flat monthly fee per key | Number of suppliers |
| DynamoDB on-demand | Storage only | Read and write requests |
| EventBridge, SQS, Step Functions, Lambda | Nothing | Events, state transitions, GB-seconds |
| Fargate de-identification tasks | Nothing (tasks exit) | vCPU-seconds, on Fargate Spot |
| Bedrock batch pre-labels | Nothing | Tokens processed |
| Ground Truth verification | Nothing | Objects reviewed, labeler time |
| SageMaker training | Nothing (job ends, instances stop) | Instance-seconds, on managed Spot |
| ECR images | Storage only | GB-month |
| CloudWatch Logs | Storage only | GB ingested, retention set to 30 days |
| CloudWatch alarms and custom metrics | A flat monthly fee, capped at 20 alarms and 30 metrics (about USD 11, unverified). Recorded exception in ADR 0012 | Fixed |
| Athena over the label ledger | Nothing | Data scanned per query |
| CodeBuild Terraform runner | Nothing | Build minutes per training run |
| Terraform state bucket | Storage only, kilobytes | Fixed |

Rates are not quoted here. Task 1.4 fetches each rate from its AWS pricing page into
`context-lake/architecture/cost-model.md` with the URL and fetch date, and computes the cost of a
reference 1 GB and 100 GB run.

## Market reference

[context-lake/2026-11-19-market-reference-operating-data-broker.md](../../../context-lake/2026-11-19-market-reference-operating-data-broker.md)
summarizes what a firm already in this business promises suppliers. Consistent surrogates,
the clean room stack, supplier approval, the four delivery documents and the throughput
targets in this change come from it.

## Non-goals

- A supplier or buyer web portal. Version 1 is operated through the CLI with IAM credentials.
- Connectors that pull from a supplier's SaaS tools. Suppliers upload exports they ran themselves.
- Billing, payouts and marketplace listings.
- Delivery into a buyer's own bucket or another cloud. Version 1 delivers by time-limited signed download links from the `datasets` zone.
- Non-text data (audio, images, video). The envelope leaves room; no plugin ships for them.
- Model hosting. Training jobs produce artifacts and an evaluation report. No endpoint is created.
- Multi-region and multi-account. One account, one region, with stack names that allow a second stage later.
- Legal conclusions. The platform records grants and measurements; counsel decides what they permit.

## Impact

- New: `src/refinery/`, `infra/`, `tests/`, CI workflows from the template.
- New external dependencies: Terraform 1.10 or later; the Hugging Face Hub for the one-time
  import of Gemma weights and the PoC dataset; Amazon Bedrock model access for pre-labels.
- An AWS account with the Terraform bootstrap stack applied, and a Service Quotas request
  for Spot GPU training instances (new accounts often start at zero; check before task 6.1).
- The client tech stack names Fly.io, Vercel and Supabase. AWS is new for this project and
  was chosen by the owner for this platform. ADR 0001 records it.
- Supersedes the Google Cloud layout in the owner's earlier brokerage design notes. The
  rights-gated pipeline, parser per source and JSONL delivery carry over unchanged.
