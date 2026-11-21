# Design: platform foundation

Diagrams for everything below are in
[context-lake/architecture/c4.md](../../../context-lake/architecture/c4.md). The decisions and their rejected
options are in [context-lake/decisions/](../../../context-lake/decisions/README.md). This file says how the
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
- A 100 GB archive clean within 4 hours and a quotable sample within 1 hour.
- People verify labels; they never set the pace of the pipeline.

## The flow

1. **Ingest.** `refinery ingest` checks the rights grant, then uploads with S3 multipart to
   `quarantine/<supplier>/<run>/`, encrypted with the supplier's KMS key. The CLI writes a run
   record to the control table. An S3 `Object Created` event reaches EventBridge, which puts a
   message on the intake queue. A small Lambda starts the pipeline state machine.
2. **Parse.** The dataset type plugin's parser turns the export into canonical records
   (one JSON object per line), still inside quarantine.
3. **De-identify.** A Step Functions Distributed Map fans out over record shards. Each shard
   goes to a container Lambda running the detector chain; when a run needs more workers
   than the account's Lambda concurrency, Fargate Spot tasks run the same image. A random
   sample of shards goes first, so a profile and a de-identified sample exist within the
   hour. Output is written to `clean/`, with entities replaced by surrogates that are
   consistent across everything from that supplier.
4. **Recall gate.** A sample of the batch is scored against a labeled check set for that
   dataset type. Below the configured recall, the batch stays in quarantine and the run stops
   with status `held`.
5. **Pre-label.** An Amazon Bedrock batch inference job runs the plugin's labeling prompt
   over `clean/` and writes a label and a confidence for every record.
6. **Verify.** The labeling adapter builds a Ground Truth manifest holding every record
   below the confidence threshold plus a random audit sample of the rest, and starts a
   verification job using the plugin's template. Labelers work in the private workforce
   portal. The state machine waits on a task token and resumes on the job's completion
   event, so the wait costs nothing.
7. **Consolidate.** Labels are joined to records in `labeled/` with human and model
   agreement on the audit sample. A record a labeler flagged as containing PII is removed,
   sent back to clean room review, and counted against the detector's measured recall.
8. **Supplier review.** `refinery review export` packages a sample and the quality
   scorecard for the supplier. `refinery review approve` records the approval.
9. **Publish.** `refinery dataset publish` writes an immutable version to
   `datasets/<type>/<version>/` at a label tier (`clean`, `model-labeled` or
   `human-verified`): compressed JSONL shards, a SHA-256 per shard, a manifest, a dataset
   card, a quality scorecard, a source manifest, an audit trail extract and a lineage file.
   The first two tiers do not wait for step 6.
10. **Train (optional).** `refinery train run` deploys a `training-<run>` stack, starts a
   SageMaker training job on managed Spot against a dataset version, writes model artifacts
   and an evaluation report to `artifacts/`, and deletes the stack.

## Where labels are held

Not in DynamoDB. Every model and human judgment is one line in an append-only label ledger
in the labeled zone (compressed JSONL, with a Parquet copy for queries), read through Athena
when needed. The control table keeps one item per labeling job and run.
[ADR 0011](../../../context-lake/decisions/0011-label-store-s3-ledger.md) has the measured
DynamoDB rates: writing two million judgments there would cost about USD 1.25, so price is
not the problem at pilot size. Labels are written in bulk, read in bulk, never updated and
shipped as files, which is object storage work, and at a billion judgments S3 storage is
about a tenth of the price.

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
  "deid": {"policy": "support-tickets/v1", "detectors": ["rules", "secrets", "ner"], "entities": 7, "mode": "surrogate"},
  "labels": {"task": "resolution-quality", "value": "resolved", "source": "model+human",
             "model": "<model id>", "prompt_version": 3, "confidence": 0.91, "annotators": 2, "agreement": 1.0},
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
| Labeling template | pre-label prompt, human task template, instructions, answer schema | Labeling adapter |
| Exporter | `export(record) -> dict` in the delivery layout (for example chat `messages`) | Publish stage |

The stage name and dataset type travel in the state machine input. One state machine, one set
of Lambdas, many types.

## Stack layout

| Stack | Lifetime | Holds | Deleted by `refinery destroy` |
|---|---|---|---|
| `refinery-cleanroom` | Long | Quarantine zone, supplier KMS keys, de-identifier, its Fargate task definition | No, bucket and keys are retained |
| `refinery-data` | Long | Clean, labeled, datasets and artifacts zones, control table | No, buckets are retained |
| `refinery-pipeline` | Long | Queue, state machine, stage Lambdas, link broker, reaper, Terraform runner | Yes |
| `refinery-observability` | Long | SNS topics, alarms, event rules, dashboard, saved queries | Yes |
| `refinery-labeling` | Long | Workforce, work team, labeling roles, templates | Yes |
| `refinery-training-<run>` | One run | Job role, job-scoped policies, log group | Destroyed by the run itself |

Each stack is a Terraform root module under `infra/stacks/` with its own state key
([ADR 0002](../../../context-lake/decisions/0002-infrastructure-as-code-terraform.md)).
A CodeBuild project in the pipeline stack runs `terraform apply` and `terraform destroy`
for the per-run training stack, so teardown does not depend on the operator's machine.

`refinery-cleanroom` is written so it can be deployed to a second AWS account with a
cross-account event rule and a write-only role into the clean zone. Version 1 deploys it in
the same account; moving it is a configuration change, and is what lets an independent party
operate or audit de-identification.

The training launcher and the reaper live in `refinery-pipeline`, not in the training stack,
so the thing that removes the training stack is never part of what it removes.

## Throughput

Sizing, targets and quotas are in
[ADR 0010](../../../context-lake/decisions/0010-throughput-targets-and-scaling.md). In short:

| Workload | Text | Target to clean zone | Workers at the assumed rate |
|---|---|---|---|
| Pilot | 1 GB | 15 minutes | 60 |
| Supplier archive | 100 GB | 4 hours | 350 |
| Multi-supplier burst | 1 TB | 24 hours | 580 |

Wall-clock time is characters divided by (rate per worker times workers). The rate per
worker is an assumption of 20,000 characters per second until task 4.8 measures it. Shard
size is derived from the measured rate (default 4 MB) so a shard finishes in minutes.
Control-plane writes are per shard, so a 100 GB run makes about 25,000 of them. Concurrency
is capped per run and per supplier, and extra runs wait in the intake queue. Total compute
is the same at any concurrency, so finishing faster does not cost more; the limits are
account quotas for Lambda concurrency and Fargate Spot vCPUs.

People are the one stage that cannot fan out. A model pre-labels everything and people
verify low-confidence records plus an audit sample, which at the assumed rates is about
1,750 labeler-hours per million records instead of 25,000.

## Observability and alerting

[ADR 0012](../../../context-lake/decisions/0012-observability-and-alerting.md). Logs are
structured JSON with run, supplier, type, stage and shard on every line, and never contain
record text. Metrics come from the same lines in Embedded Metric Format, so no collector
runs. X-Ray traces the state machines and functions. EventBridge rules watch execution,
training, labeling and batch job states and CloudTrail events on the clean room.

Two SNS topics carry alerts. `urgent`: a labeler's PII flag, unexpected access to
quarantine or a supplier key, a training job past its deadline, a budget threshold.
`notice`: run failed, run held by the recall gate, dead-letter queue not empty, throughput
below half of plan, labeling overdue, audit agreement below target. Each alert links a
runbook page. Cost is capped at 20 alarms and 30 custom metrics.

## Gemma training

[ADR 0013](../../../context-lake/decisions/0013-gemma-fine-tuning-on-aws.md). Base weights
(`google/gemma-4-E4B-it` by default, Apache-2.0 per its model card) are imported once into
the artifacts zone by `refinery model import`. A training run is a SageMaker job on managed
Spot using our pinned image, network isolated, that trains a QLoRA adapter on a published
dataset version, scores base and tuned models on the held-out split, and writes the adapter,
`evaluation.json` and a model card. Instance sizes are estimates until the first smoke run.

## Proof of concept

[Dataset candidates](../../../context-lake/2026-11-19-poc-dataset-candidates.md). The PoC
runs the whole path on `nvidia/Nemotron-PII`: 100,000 synthetic business documents across
50+ industries with character-level PII spans, CC BY 4.0. The spans give exact
de-identification recall, the `document_type` field gives exact label accuracy, and the
50,000-record test split is the held-out set for the Gemma comparison. `make poc` produces
a report with every measure, and real supplier ingest is refused until a passing report exists.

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
| Model pre-labels are consistently wrong | Random audit sample on confident records, agreement published in the scorecard, `human-verified` tier blocked below the agreement level |
| Throughput assumptions are off | Task 4.8 benchmarks the de-identifier before any target is promised; concurrency is a setting, not a redesign |
| Account quotas are lower than the defaults assumed | Task 1.4 records actual quotas; requests are filed before the first real run |
| Realistic surrogates hide a missed name | Method and entity counts in the manifest, reserved example domains for emails, labeler PII flag, sampled managed audit |
| Spot interruption during de-identification or training | Shards are idempotent and retried; training checkpoints to S3 and resumes |
| A per-supplier KMS key is a flat monthly fee | Accepted: it buys cryptographic deletion and per-supplier access policies. Revisit past a few hundred suppliers |
| A training stack survives a crashed CLI | The reaper is scheduled when the run starts and deletes the stack at the deadline regardless of the CLI |
| Public-subnet Fargate tasks | No inbound rules, no long-lived tasks, IAM-scoped task role. Reviewed in the security task before real data |
| Cost figures drift | Rates live in one file with URL and fetch date; a quarterly task refreshes them |

## Migration

None. The repository is empty.

## Supplier intake

A supplier can send data without AWS credentials, through links
([ADR 0014](../../../context-lake/decisions/0014-supplier-intake-by-signed-links.md)).
`refinery intake create --supplier <id> --type <type>` checks the grant, creates the run and
prints an intake link with an expiry and a size cap. The supplier opens the link in a browser
and drags in files; nothing else is asked of them (owner decision, 2026-11-20). The page is
served by the link broker (one Lambda behind a function URL), asks it for signed upload links
part by part, and sends a large file straight into our quarantine bucket as parallel pieces,
each with its own SHA-256, resuming after a dropped connection. Links are made at the moment of use and are valid for minutes, can only
write, and can only write into that supplier's prefix under that supplier's key. The intake
stage recomputes checksums before the run starts. Everything uploaded is treated as hostile:
the parse stage limits size, entry count, nesting and compression ratio.

## Outsourcing redaction and labeling

[ADR 0016](../../../context-lake/decisions/0016-outsourcing-redaction-and-labeling.md). Raw
text is seen only inside the clean room; outside people see only cleaned text, and the less a
party is bound by contract the less they see. Redaction can be outsourced without data
leaving AWS by deploying the clean room stack into an independent party's account. Labeling
routes each job to the cheapest of three Ground Truth workforces the supplier's grant and the
task allow: private (owner and NDA contractors), vendor (a labeling company under contract),
or public (Mechanical Turk, only for low-expertise tasks on cleaned short excerpts with no
supplier name or record ids, with consensus, gold questions and a qualification test).

In-house or outsourced is a setting: the redaction site, held-batch reviewers and labeling
workforce are chosen per supplier and per run from registries, capped by the grant, with
cost, time and agreement reported per tier (`sourcing` spec).

## Delivery

Version 1 delivers a published dataset version to a buyer by signed download links from the
`datasets` zone (owner decision, 2026-11-20). `refinery dataset share <type>@<version>
--buyer <id>` checks that the buyer's license covers the version, records the share and
writes a delivery manifest listing every shard with its size and SHA-256. The same link
broker used for intake issues each shard's download link at the moment the buyer's download
tool asks for it, so a link only needs to last for one download and never outlives a
credential. Buyers download with the small script or any HTTP client, and verify checksums.

- We pay data transfer out to the internet. The earlier planning notes used about USD 0.09
  per GB (unverified): about USD 9 for 100 GB and USD 90 for 1 TB. Task 1.4 records the
  current rate, and the price quoted to the buyer should cover it.
- Requester Pays does not work with signed links, and a link is a bearer credential: anyone
  holding it can download. Tokens are per buyer, links are per shard, each issue is an audit
  event, and S3 server access logs on the datasets bucket record downloads.

## Tenant isolation

The supplier is the tenant boundary, and nothing mixes suppliers by accident
([ADR 0015](../../../context-lake/decisions/0015-tenant-isolation.md)). Four independent
layers each stop a cross-tenant read:

1. **Addressing:** every key is `<zone>/<supplier_id>/<run_id>/...`, built by one function.
2. **Encryption:** one KMS key per supplier, usable only by principals tagged with that supplier.
3. **Identity:** functions hold no data permissions; for each shard they assume a data role
   for that supplier with the supplier id as a session tag, and the role's policy resolves
   paths and DynamoDB leading keys from that tag.
4. **Process:** one supplier per labeling job and manifest; dataset versions are single
   supplier unless every contributing grant allows pooling; model cards list contributing
   suppliers; surrogates use a per-supplier secret.

Isolation is proven by policy tests on the plan, negative functional tests with one
supplier's credentials against another's data, and a canary leak test in the PoC: the public
dataset is split into two synthetic suppliers with seeded canary strings, both run at once,
and no canary may appear in the other's zones, manifests, ledger, logs or delivery manifests.

## Decisions made by the owner (2026-11-20)

The full list of decisions, including the ADRs, is the [decision log](../../../context-lake/decision-log.md).

| # | Question | Decision |
|---|---|---|
| 1 | Region | `us-west-2` (Oregon) |
| 2 | Gemma size for the proof-of-value run | `gemma-4-E4B-it`, evaluated on the PoC dataset's test split |
| 3 | PII recall threshold | 99 percent as the working gate for the PoC. The figure for a supplier contract waits for a measurement on real data |
| 4 | First real dataset type | Support tickets. The PoC uses `business-documents` |
| 5 | Pre-label model | A mid-size Claude model on Bedrock batch, with the exact model confirmed by a cost and accuracy test in task 5.3. The owner accepts a model reading cleaned text |
| 6 | Clean room operator | Same AWS account for now; a separate account when a supplier asks for an independent party |
| 7 | Labelers | The PoC needs at least 5,000 human-labeled records (owner, 2026-11-20): the owner labels 500 as the audit set and Mechanical Turk the rest, which the synthetic public data allows. Then then 2 to 3 contractors under NDA before any real supplier data. A vendor team is not planned |
| 8 | Delivery | Signed download links from our bucket, issued by the link broker (Delivery section) |
| 9 | Kanban card | One card on the JJ board linked to issue #1 |
| 11 | Upload experience | The supplier opens a link and chooses files; data goes straight into our own S3 bucket and they install nothing |
| 10 | Counsel | Questions drafted as a brief for a privacy lawyer, saved in the vault, never sent by Claude |

## Still open

1. **The recall figure for a contract.** What a supplier and a buyer will both accept, to be
   set after measuring on real data, not on the synthetic PoC set.
2. **The exact pre-label model.** Settled by task 5.3.
3. **Link broker limits.** How long a broker-issued link needs to last for the slowest
   buyer download, and whether the function URL needs a web firewall in front of it.
   Settled by tasks 3.4 and 6.3.
4. **Counsel's answers** on the rights chain and data broker registration, before any real
   supplier data is ingested.
