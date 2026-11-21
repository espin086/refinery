# 0012. Observability and alerting on CloudWatch, with no always-on collector

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

One operator runs a pipeline that works unattended for hours, waits days on people, and
handles data where a single miss (personal information reaching a labeler, a training job
that never stops) is expensive. The operator needs to be told when something needs a human,
and to answer "where is this run and why is it slow" without reading raw logs. Telemetry
itself must not leak the data it describes or add servers that bill while idle.

## Decision

### Signals

1. **Logs:** structured JSON to CloudWatch Logs, 30 day retention, every line carrying
   `run_id`, `supplier_id`, `dataset_type`, `stage`, `shard`. **Record text is never
   logged**, in any zone. Logs carry ids, counts, durations and error classes only, and a
   test fails a handler that passes record content to the logger.
2. **Metrics:** CloudWatch Embedded Metric Format written from the same log lines, so no
   agent or collector runs. Per stage: records, characters, seconds, errors, retries.
   Dimensions are limited to `stage` and `dataset_type`; per-run and per-supplier detail is
   answered from logs with saved Logs Insights queries, which keeps the metric count fixed.
3. **Traces:** AWS X-Ray active tracing on the state machines and Lambda functions, sampled.
   Names follow OpenTelemetry semantic conventions so an OpenTelemetry exporter can be added
   later without renaming.
4. **Service events:** EventBridge rules on Step Functions execution status, SageMaker
   training job state, Ground Truth labeling job state, Bedrock batch job state, and
   CloudTrail events for the quarantine bucket and supplier keys.
5. **One dashboard**, defined in Terraform: runs by status, characters per second by stage
   against plan, queue depth and dead-letter count, labeling backlog, training jobs, spend.

### Alerts

Alarms and event rules publish to two SNS topics. `urgent` goes to email and SMS; `notice`
goes to email. A chat webhook can subscribe to either.

| Alert | Trigger | Topic |
|---|---|---|
| Labeler flagged personal information | PII flag recorded at consolidation | urgent |
| Unexpected access to quarantine or a supplier key | CloudTrail event from a principal other than the ingest or de-identify role | urgent |
| Supplier canary found in another tenant's area | Canary leak test failure on a deploy or scheduled check | urgent |
| Link broker sees many failed tokens | Failed-token count above a threshold for 5 minutes | notice |
| Supplier key scheduled for deletion | CloudTrail `ScheduleKeyDeletion` not started by `refinery supplier remove` | urgent |
| Training job past its deadline, or reaper acted | Reaper event | urgent |
| Budget threshold crossed | AWS Budgets, actual or forecast | urgent |
| Run held by the recall gate | Run status `held` | notice |
| Run failed or timed out | Step Functions execution status | notice |
| Dead-letter queue not empty | Queue depth above zero for 5 minutes | notice |
| Throughput below half of plan | Stage rate metric for 15 minutes | notice |
| Labeling job overdue | Past its configured deadline | notice |
| Audit agreement below target | Consolidation result | notice |
| Lambda concurrency above 80 percent of quota | Account metric | notice |

Every alert links to a runbook page under `context-lake/runbooks/` that says what it means
and what to do first.

### Cost

Alarms and custom metrics carry small flat monthly fees (about USD 0.10 per standard alarm
and USD 0.30 per custom metric, both unverified). The design is capped at 20 alarms and 30
custom metrics, about `20 x 0.10 + 30 x 0.30 = USD 11` per month at those rates. This is a
recorded exception to the zero idle cost rule of [ADR 0001](0001-aws-serverless-zero-idle-cost.md):
it is the price of being told when something is wrong.

## Options considered

| Option | Why not |
|---|---|
| Amazon Managed Grafana with Managed Prometheus | Better dashboards, but per-user monthly fees and more parts for one operator |
| A self-hosted OpenTelemetry collector with Grafana, Loki and Tempo | The owner runs this stack locally for other tooling, and it is the natural target if telemetry is unified later. In AWS it would be an always-on service |
| A third-party observability service | Ships logs describing supplier data to another company; a contract question for every supplier |
| Logs only | Cheapest, but nobody is told when a run stalls or a job overruns |
| High-cardinality metrics per run and supplier | Each new dimension value is a new billed metric; logs answer the same questions |

## Consequences

- **Cost:** a fixed fee of about USD 11 per month (unverified) plus log ingestion that
  scales with shards, not records.
- **Scale:** metric count does not grow with suppliers, runs or dataset types.
- **Extensibility:** a new stage gets logs, metrics and failure alerts from the shared
  `stage_function` module with no extra work. A new alert is one `alarm` module call and one
  runbook page.
- **Privacy:** the no-record-text rule makes logs safe to keep in the main account even when
  the clean room moves to its own.
- **Trade-off:** CloudWatch dashboards and query language are plainer than Grafana's.

## Revisit when

A second operator joins, an on-call rotation is needed (add an incident tool), or the owner
wants one telemetry view across projects (add an OpenTelemetry exporter).
