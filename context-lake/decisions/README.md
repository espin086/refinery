# Architecture decision records

Each record states one decision about a major service, the options that were rejected, and
what it means for cost, scale and adding dataset types. A record is `proposed` until the
owner accepts it in review. To change a decision, add a new record that supersedes the old
one; do not edit an accepted record.

Prices in these records are from memory unless a source URL is given, and are marked
unverified. DynamoDB rates in ADR 0011 and ADR 0003 are measured from the AWS price list. Task 1.4 of
[change 0001](../../openspec/changes/0001-platform-foundation/tasks.md) replaces them with
fetched rates in `context-lake/architecture/cost-model.md`.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-aws-serverless-zero-idle-cost.md) | AWS, one account, serverless, zero idle cost as a tested rule | proposed |
| [0002](0002-infrastructure-as-code-terraform.md) | Infrastructure as code with Terraform | proposed |
| [0003](0003-s3-zones-and-dynamodb-control-plane.md) | S3 data zones and a DynamoDB on-demand control plane | proposed |
| [0004](0004-event-driven-orchestration.md) | EventBridge, SQS, Step Functions and Lambda, with Fargate for long work | proposed |
| [0005](0005-pii-removal-open-source-detectors.md) | PII removal with open-source detectors in our own compute | proposed |
| [0006](0006-labeling-on-aws-services.md) | Labeling on AWS services: Bedrock batch pre-labels, Ground Truth human verification | proposed |
| [0007](0007-dataset-type-plugins-and-jsonl.md) | Dataset types as plugins, canonical record, immutable JSONL versions | proposed |
| [0008](0008-ephemeral-training-sagemaker-spot.md) | Ephemeral training on SageMaker training jobs with managed Spot | proposed |
| [0009](0009-rights-gate-keys-and-audit.md) | Rights gate, per-supplier keys and an append-only audit trail | proposed |
| [0010](0010-throughput-targets-and-scaling.md) | Throughput targets, the sizing formula and the scaling levers | proposed |
| [0011](0011-label-store-s3-ledger.md) | Labels in an S3 label ledger; DynamoDB holds only pointers | proposed |
| [0012](0012-observability-and-alerting.md) | Observability and alerting on CloudWatch with no always-on collector | proposed |
| [0013](0013-gemma-fine-tuning-on-aws.md) | Fine-tuning Gemma on AWS: QLoRA on SageMaker, weights imported once | proposed |
| [0014](0014-supplier-intake-by-signed-links.md) | Supplier intake by signed upload links, issued by one small link broker | proposed |
| [0015](0015-tenant-isolation.md) | Tenant isolation: the supplier is the boundary, enforced in four layers | proposed |
| [0016](0016-outsourcing-redaction-and-labeling.md) | Outsourcing PII redaction and labeling to outside parties, by tier (private, vendor, Mechanical Turk) | proposed |
| [0017](0017-training-on-sagemaker-spot-hosting-on-fireworks.md) | Data on AWS; train on SageMaker spot, host on Fireworks | proposed |
| [0018](0018-evaluation-frontier-comparison-and-cost-report.md) | Evaluation, Gemini comparison and the end-to-end cost report | proposed |
| [0019](0019-cli-safety-aws-cli-integration-and-component-lifecycle.md) | CLI component lifecycle, destructive-action safety, AWS CLI integration | proposed |
| [0020](0020-analytics-on-athena.md) | Analytics on Athena: a Glue catalog over the ledger, datasets and a control snapshot | proposed |
| [0021](0021-pre-labels-classifier-models-vs-llms.md) | Pre-labels for simple tasks: a small classifier model or an LLM, settled by a bake-off | proposed |
| [0022](0022-four-products-one-rights-chain.md) | Four products over one rights chain: clean data, labeled data, model weights, hosted models (supersedes the scope statement in 0008) | proposed |
| [0023](0023-rights-ledger.md) | A rights ledger: channel rights in, licenses out, and a check derived from lineage | proposed |
| [0024](0024-selling-and-hosting-models.md) | Selling model weights and hosted model access; paid hosting as the one exception to zero idle cost | proposed |
| [0025](0025-train-on-business-data-labeler-first.md) | Training on a business's own data: a tuned Gemma labeler first, scored against Claude Opus 5.5 and Haiku 5.5, batch and live hosting on SageMaker | proposed |
| [0026](0026-economics-of-deidentification-and-labeling.md) | Economics of de-identification and labeling: build de-identification, automate labeling, buy human hours, do not sell de-identification as a service yet | proposed |
| [0028](0028-human-labeling-after-the-clouds-left.md) | Human labeling after AWS, Google Cloud and Azure stopped selling it: self-hosted Label Studio in our account, labelers under contract, labeling as an investment | proposed |

Diagrams: [../architecture/c4.md](../architecture/c4.md).
