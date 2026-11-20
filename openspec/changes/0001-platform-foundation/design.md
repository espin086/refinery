# Design: platform foundation

Diagrams for everything below are in
[docs/architecture/c4.md](../../../docs/architecture/c4.md). The decisions and their rejected
options are in [docs/decisions/](../../../docs/decisions/README.md). This file says how the
pieces fit and what is still open.

## Context

One operator, no revenue yet, and data that arrives in bursts: a supplier export lands, the
platform works for minutes or hours, then nothing happens for days. An architecture with
always-on servers would spend most of its money waiting. The design goal is a platform whose
bill follows the data: near zero while idle, linear in bytes and records while working, and
able to take a 100 GB export without a redesign.

## Goals

- Idle cost limited to storage and a per-supplier key fee.
- Raw text readable by exactly one stage.
- A second dataset type added without touching infrastructure.
- Every managed service replaceable behind a port when volume changes the math.
- A training run that cannot leave compute running, whatever fails.

## The flow

1. **Ingest.** `refinery ingest` checks the rights grant, then uploads with S3 multipart to
   `quarantine/<supplier>/<run>/`, encrypted with the supplier's KMS key. The CLI writes a run
   record to the control table. An S3 `Object Created` event reaches EventBridge, which puts a
   message on the intake queue. A small Lambda starts the pipeline state machine.
2. **Parse.** The dataset type plugin's parser turns the export into canonical records
   (one JSON object per line), still inside quarantine.
3. **De-identify.** A Step Functions Distributed Map fans out over record shards. Each shard
   goes to a container Lambda running the detector chain. Shards too large for Lambda's
   15 minute limit go to a Fargate Spot task with the same image. Output is written to
   `clean/`, with entity spans replaced by typed pseudonyms.
4. **Recall gate.** A sample of the batch is scored against a labeled check set for that
   dataset type. Below the configured recall, the batch stays in quarantine and the run stops
   with status `held`.
5. **Label.** The labeling adapter writes a Ground Truth input manifest from `clean/` and
   starts a labeling job using the plugin's template. Labelers work in the private workforce
   portal. The state machine waits on a task token and resumes when the job's completion
   event arrives, so the wait costs nothing.
6. **Consolidate.** Labels are joined to records in `labeled/`. A record a labeler flagged as
   containing PII is removed, sent back to quarantine review, and counted against the
   detector's measured recall.
7. **Publish.** `refinery dataset publish` writes an immutable version to
   `datasets/<type>/<version>/`: compressed JSONL shards, a SHA-256 per shard, a manifest,
   a datasheet and a lineage file listing supplier, grant and run for every shard.
8. **Train (optional).** `refinery train run` deploys a `training-<run>` stack, starts a
   SageMaker training job on managed Spot against a dataset version, writes model artifacts
   and an evaluation report to `artifacts/`, and deletes the stack.

## Canonical record

Every dataset type maps to one envelope. The pipeline reads only the envelope; `content` is
the plugin's business.

```json
{
  "record_id": "01JD...",
  "dataset_type": "support-tickets",
  "schema_version": 1,
  "supplier_id": "acme",
  "run_id": "01JC...",
  "source_ref": "sha256 of the source object and the offset within it",
  "content": {"messages": [{"role": "customer", "text": "..."}, {"role": "agent", "text": "..."}]},
  "deid": {"policy": "support-tickets/v1", "detectors": ["rules", "secrets", "ner"], "entities": 7},
  "labels": {"task": "resolution-quality", "value": "resolved", "annotators": 2, "agreement": 1.0},
  "rights": {"grant_id": "g-0001", "uses": ["training"]}
}
```

`supplier_id`, `run_id` and `source_ref` are lineage. They let a deletion request find every
derived record, and they let a buyer's auditor trace a training example to a grant.

## Dataset type plugin contract

A plugin is a folder `src/refinery/dataset_types/<type>/` that registers four things:

| Part | Signature (in `core`) | Used by |
|---|---|---|
| Parser | `parse(stream) -> Iterator[Record]` | Parse stage |
| De-identification policy | which fields hold text, which entity types to replace, which to drop | De-identify stage |
| Labeling template | task definition, instructions, answer schema | Labeling adapter |
| Exporter | `export(record) -> dict` in the delivery layout (for example chat `messages`) | Publish stage |

The stage name and dataset type travel in the state machine input. One state machine, one set
of Lambdas, many types.

## Stack layout

| Stack | Lifetime | Holds | Deleted by `refinery destroy` |
|---|---|---|---|
| `refinery-data` | Long | S3 zones, KMS keys, control table | No, buckets and keys are retained |
| `refinery-pipeline` | Long | Queue, state machine, Lambdas, Fargate task definition, reaper | Yes |
| `refinery-labeling` | Long | Workforce, work team, labeling roles, templates | Yes |
| `refinery-training-<run>` | One run | Job role, job-scoped policies, log group | Deleted by the run itself |

The training launcher and the reaper live in `refinery-pipeline`, not in the training stack,
so the thing that removes the training stack is never part of what it removes.

## Networking

No VPC in version 1. Lambda runs outside a VPC and reaches S3, DynamoDB and KMS over AWS
endpoints with IAM and bucket policies as the control. Fargate tasks use public subnets of a
VPC with no NAT gateway, assigned a public IP for image pulls, with a security group that
allows no inbound traffic. SageMaker training jobs run with network isolation enabled, so
the training container has no outbound network at all. This keeps the hourly-billed network
pieces (NAT gateways, interface endpoints) out of the bill. If a supplier contract requires
private networking, that is an ADR with its monthly cost.

## Risks and trade-offs

| Risk | Mitigation |
|---|---|
| Detector recall is lower on real business text than on public benchmarks | Recall is measured per dataset type on a labeled check set, the gate holds batches below threshold, and labeler PII flags feed the measurement |
| Ground Truth per-object fees dominate at volume | `LabelingBackend` port. ADR 0006 gives the break-even against a self-hosted tool on Fargate |
| Spot interruption during de-identification or training | Shards are idempotent and retried; training checkpoints to S3 and resumes |
| A per-supplier KMS key is a flat monthly fee | Accepted: it buys cryptographic deletion and per-supplier access policies. Revisit past a few hundred suppliers |
| A training stack survives a crashed CLI | The reaper is scheduled when the run starts and deletes the stack at the deadline regardless of the CLI |
| Public-subnet Fargate tasks | No inbound rules, no long-lived tasks, IAM-scoped task role. Reviewed in the security task before real data |
| Cost figures drift | Rates live in one file with URL and fetch date; a quarterly task refreshes them |

## Migration

None. The repository is empty.

## Open questions

1. **Region.** `us-west-2` is assumed for Spot GPU availability and proximity. Confirm.
2. **Base model for the proof-of-value training run.** Which open-weights model and which
   evaluation set. This fixes the instance type and the quota request.
3. **Recall threshold.** What recall a supplier and a buyer will both accept in contract.
   The gate is configurable; the default needs a number.
4. **First dataset type.** `support-tickets` is assumed. The owner's earlier notes rank
   source repositories, documents and ticketing systems first; pick one for the pilot.
5. **Workforce.** Who labels in the pilot: the owner, contractors under NDA, or a vendor team.
   A vendor workforce changes the PII boundary review.
6. **Delivery target.** Whether the first buyer takes delivery in S3 or another cloud. This
   scopes the next change.
