# Architecture decision records

Each record states one decision about a major service, the options that were rejected, and
what it means for cost, scale and adding dataset types. A record is `proposed` until the
owner accepts it in review. To change a decision, add a new record that supersedes the old
one; do not edit an accepted record.

Prices in these records are from memory unless a source URL is given, and are marked
unverified. Task 1.4 of
[change 0001](../../openspec/changes/0001-platform-foundation/tasks.md) replaces them with
fetched rates in `context-lake/architecture/cost-model.md`.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-aws-serverless-zero-idle-cost.md) | AWS, one account, serverless, zero idle cost as a tested rule | proposed |
| [0002](0002-infrastructure-as-code-cdk-python.md) | Infrastructure as code with AWS CDK in Python | proposed |
| [0003](0003-s3-zones-and-dynamodb-control-plane.md) | S3 data zones and a DynamoDB on-demand control plane | proposed |
| [0004](0004-event-driven-orchestration.md) | EventBridge, SQS, Step Functions and Lambda, with Fargate for long work | proposed |
| [0005](0005-pii-removal-open-source-detectors.md) | PII removal with open-source detectors in our own compute | proposed |
| [0006](0006-labeling-on-aws-services.md) | Labeling on AWS services: Bedrock batch pre-labels, Ground Truth human verification | proposed |
| [0007](0007-dataset-type-plugins-and-jsonl.md) | Dataset types as plugins, canonical record, immutable JSONL versions | proposed |
| [0008](0008-ephemeral-training-sagemaker-spot.md) | Ephemeral training on SageMaker training jobs with managed Spot | proposed |
| [0009](0009-rights-gate-keys-and-audit.md) | Rights gate, per-supplier keys and an append-only audit trail | proposed |
| [0010](0010-throughput-targets-and-scaling.md) | Throughput targets, the sizing formula and the scaling levers | proposed |

Diagrams: [../architecture/c4.md](../architecture/c4.md).
