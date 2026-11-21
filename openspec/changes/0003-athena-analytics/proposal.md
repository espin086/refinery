# Athena analytics: query datasets, the label ledger and run history together

Issue: [#8](https://github.com/espin086/refinery/issues/8). Builds on
[change 0001](../0001-platform-foundation/proposal.md) and delivers its task 5.7 item "Glue
table for Athena". The owner asked for the plan and the Terraform in one piece on
2026-11-21, so this change folder and its implementation travel in one pull request
(`.claude/rules/one-pr-per-spec.md`).

## Why

Nothing in the platform can be asked a question in SQL. "What is in each published version",
"how often do people overrule the model" and "which runs are held" each mean reading S3
objects or scanning the control table by hand.
[ADR 0003](../../../context-lake/decisions/0003-s3-zones-and-dynamodb-control-plane.md) says
analytics is "Athena over the zones, when needed" and
[ADR 0011](../../../context-lake/decisions/0011-label-store-s3-ledger.md) says the ledger is
"queryable without a database". Neither is built.

The user-visible outcome, as commands:

```bash
refinery infra up analytics                       # catalog, workgroup, saved queries, analyst policy
refinery analytics sync                           # make new ledger batches and versions queryable
refinery analytics queries                        # list the saved queries (the dashboard panels)
refinery analytics query --name dataset-lineage   # datasets + ledger + runs in one statement
refinery analytics query --sql "SELECT status, count(*) FROM runs GROUP BY status"
refinery infra down analytics                     # removes the catalog and workgroup, never data
```

The same database and saved queries are in the Athena console under the workgroup
`refinery-<stage>`.

## What Changes

- **A sixth stack, `analytics`.** `infra/stacks/analytics`: one Glue database
  `refinery_<stage>`, ten tables, one Athena workgroup with an enforced per-query scan limit,
  twelve saved queries, and a read-only analyst policy (with an optional role).
  [ADR 0020](../../../context-lake/decisions/0020-analytics-on-athena.md).
- **Three things in one database.**
  - `ledger`: every model and human judgment, partitioned by supplier, run and batch.
  - `dataset_records`: published records, partitioned by dataset type and version.
  - A control snapshot: `runs`, `audit_events`, `labeling_jobs`, `grants`, `approvals`,
    `suppliers`, `training_runs`, `dataset_versions`.
- **`refinery analytics sync`.** Registers a partition for each ledger batch and dataset
  version by pointing it at the exact prefix, and rewrites the control snapshot as gzip JSON
  lines under `analytics/control/` in the artifacts zone. Safe to run again.
- **`refinery analytics query` and `queries`.** Run a saved query or one statement from the
  CLI and print the rows, the bytes scanned and the estimated price.
- **Query results expire.** Results go to `athena-results/` in the artifacts zone and are
  deleted after 30 days (a new optional rule in `modules/zone_bucket`, set in `core`).
- **One schema file.** `infra/stacks/analytics/tables.json` is read by Terraform and compared
  by a test with the rows the package writes.

## Non-goals

- A BI tool. QuickSight and Amazon Managed Grafana charge per user per month (prices
  unverified), which breaks rule 1. The saved queries are the dashboard panels.
- Live operational alerting. That stays in CloudWatch
  ([ADR 0012](../../../context-lake/decisions/0012-observability-and-alerting.md)). Athena
  answers "what happened and what do we hold"; CloudWatch answers "is something wrong now".
- Buyer-facing queries, or any query access for suppliers.
- Querying the clean zone, labeled `final/` records, or the quarantine zone.
- A Parquet copy of the ledger. JSON lines are enough at pilot size; see "Revisit when" in
  ADR 0020.
- Copying tokens, buyers, licenses and shares into the snapshot.
- Automatic sync after each run. `sync` is a command for now.

## Cost

| Resource | Idle cost | Unit cost driver |
|---|---|---|
| Glue database, tables, partitions | None under one million objects | USD 1.00 per 100,000 objects above one million, per month ([AWS Glue pricing](https://aws.amazon.com/glue/pricing/), read 2026-11-21) |
| Athena workgroup and saved queries | None | USD 5 per TB scanned, 10 MB minimum per query (rate from AWS documentation read 2026-11-21; the `us-west-2` rate itself is unverified) |
| Analyst policy and role | None | None |
| Control snapshot and query results | S3 storage | Bytes stored; results expire after 30 days |

The default scan limit is 1 GB per query, which is about half a US cent at that rate. A
partition is one catalog object, so a million objects is far beyond tens of thousands of
shards per run.

## Throughput

`sync` is not a pipeline stage. It makes one S3 list request per 1,000 objects in the labeled
and datasets zones, one control-table scan, and one Glue call per 100 new partitions. A
100 GB run of 25,000 shards is about 50 list requests. The first limit it would meet is the
Glue API request rate, which is per account and not reached at this size (unverified).

## Observability

`sync` and `query` are operator commands, not stages, so they add no alarm and no runbook.
They print counts, ids, bytes scanned and query state only. Athena publishes its own query
metrics for the workgroup to CloudWatch. Query results can contain published record text;
they live only in `athena-results/`, expire after 30 days, and never reach logs or metrics.

## Risks

- **A stale answer.** The snapshot and partitions are as fresh as the last `sync`. Every
  snapshot row carries `snapshot_at` and the `catalog-freshness` query shows it.
- **Cross-supplier reads.** An analyst sees judgments and published records for every
  supplier. That is the purpose of the role; it is operator-only, read-only, and denied the
  quarantine zone. Layers touched are in `design.md`.
- **Not applied to a real account yet.** The stack passes `terraform validate` and the static
  policy tests. The first `refinery infra up analytics` is task 3.1.
- **Rollback.** `refinery infra down analytics` removes everything this change creates except
  the snapshot and result objects, which a later `core` teardown removes.
