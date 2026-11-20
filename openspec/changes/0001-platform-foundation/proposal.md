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
refinery train run --dataset support-tickets@2026.12.0 --base <model>   # ephemeral, removed after
refinery destroy                                    # remove everything except retained data buckets
```

## What Changes

- **Scaffold.** `refinery` is generated from
  [espin086/template-python-cli](https://github.com/espin086/template-python-cli)
  (`python scripts/rename.py refinery`), keeping its layering test, PR gates and release flow.
- **Infrastructure as code.** An `infra/` AWS CDK app in Python with three long-lived stacks
  (`data`, `pipeline`, `labeling`) and one stack per training run (`training-<run>`).
  [ADR 0002](../../../docs/decisions/0002-infrastructure-as-code-cdk-python.md).
- **Data zones.** S3 zones `quarantine`, `clean`, `labeled`, `datasets` and `artifacts`, with
  a KMS key per supplier on the quarantine zone, and a DynamoDB on-demand control table.
  [ADR 0003](../../../docs/decisions/0003-s3-zones-and-dynamodb-control-plane.md).
- **Pipeline.** S3 events through EventBridge and SQS into one Step Functions state machine
  whose stages are Lambda functions, with Fargate tasks for work that outgrows Lambda.
  [ADR 0004](../../../docs/decisions/0004-event-driven-orchestration.md).
- **PII removal.** Open-source detectors (rules, secrets scan, named-entity models) running
  in our own compute behind a `Detector` port, stable pseudonyms, and a measured recall gate.
  [ADR 0005](../../../docs/decisions/0005-pii-removal-open-source-detectors.md).
- **Human labeling.** SageMaker Ground Truth with a private workforce behind a
  `LabelingBackend` port. Labelers see clean text only and can flag residual PII.
  [ADR 0006](../../../docs/decisions/0006-human-labeling-ground-truth-private-workforce.md).
- **Datasets.** A canonical record envelope, dataset type plugins, and immutable JSONL dataset
  versions with checksums, a manifest and a datasheet. First type: `support-tickets`.
  [ADR 0007](../../../docs/decisions/0007-dataset-type-plugins-and-jsonl.md).
- **Training.** SageMaker training jobs on managed Spot, launched by a state machine, with a
  hard runtime limit and a reaper that deletes the run's stack.
  [ADR 0008](../../../docs/decisions/0008-ephemeral-training-sagemaker-spot.md).
- **Governance.** A rights gate before every run, an append-only audit trail and
  supplier-level deletion.
  [ADR 0009](../../../docs/decisions/0009-rights-gate-keys-and-audit.md).
- **Cost controls.** A policy test that fails `cdk synth` output containing an hourly-billed
  resource, cost allocation tags, and an AWS Budgets alarm.
  [ADR 0001](../../../docs/decisions/0001-aws-serverless-zero-idle-cost.md).

## Capabilities

New capabilities, one spec each under `specs/`:

| Capability | What it promises |
|---|---|
| `ingestion` | A supplier file lands encrypted in quarantine and starts a run |
| `pii-removal` | No record leaves quarantine before detectors ran and the recall gate passed |
| `human-labeling` | Clean records reach labelers and labels come back joined to records |
| `dataset-types` | A new kind of data is a plugin, not a new pipeline |
| `dataset-export` | A published dataset version is immutable, checksummed JSONL with lineage |
| `training-jobs` | A training run creates its infrastructure and leaves none behind |
| `governance` | Nothing runs without a rights grant, and everything that ran is on record |
| `cost-controls` | The platform bills close to nothing while idle, and a test keeps it that way |

## Idle cost and cost drivers

| Resource | Bills while idle | Unit cost driver |
|---|---|---|
| S3 zones | Storage only | GB-month, requests |
| KMS key per supplier | A flat monthly fee per key | Number of suppliers |
| DynamoDB on-demand | Storage only | Read and write requests |
| EventBridge, SQS, Step Functions, Lambda | Nothing | Events, state transitions, GB-seconds |
| Fargate de-identification tasks | Nothing (tasks exit) | vCPU-seconds, on Fargate Spot |
| Ground Truth labeling | Nothing | Objects labeled, labeler time |
| SageMaker training | Nothing (job ends, instances stop) | Instance-seconds, on managed Spot |
| ECR images | Storage only | GB-month |
| CloudWatch Logs | Storage only | GB ingested, retention set to 30 days |

Rates are not quoted here. Task 1.4 fetches each rate from its AWS pricing page into
`docs/architecture/cost-model.md` with the URL and fetch date, and computes the cost of a
reference 1 GB and 100 GB run.

## Non-goals

- A supplier or buyer web portal. Version 1 is operated through the CLI with IAM credentials.
- Connectors that pull from a supplier's SaaS tools. Suppliers upload exports they ran themselves.
- Billing, payouts and marketplace listings.
- Delivery into a buyer's bucket. Version 1 publishes to the `datasets` zone; delivery is the next change.
- Non-text data (audio, images, video). The envelope leaves room; no plugin ships for them.
- Model hosting. Training jobs produce artifacts and an evaluation report. No endpoint is created.
- Multi-region and multi-account. One account, one region, with stack names that allow a second stage later.
- Legal conclusions. The platform records grants and measurements; counsel decides what they permit.

## Impact

- New: `src/refinery/`, `infra/`, `tests/`, CI workflows from the template.
- New external dependency: an AWS account with CDK bootstrap, and a Service Quotas request
  for Spot GPU training instances (new accounts often start at zero; check before task 6.1).
- The client tech stack names Fly.io, Vercel and Supabase. AWS is new for this project and
  was chosen by the owner for this platform. ADR 0001 records it.
- Supersedes the Google Cloud layout in the owner's earlier brokerage design notes. The
  rights-gated pipeline, parser per source and JSONL delivery carry over unchanged.
