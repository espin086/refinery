# 0020. Analytics on Athena: a Glue catalog over the ledger, datasets and a control snapshot

**Status:** proposed · **Date:** 2026-11-21 · **Change:** [0003-athena-analytics](../../openspec/changes/0003-athena-analytics/proposal.md)
**Builds on:** [ADR 0003](0003-s3-zones-and-dynamodb-control-plane.md) (analytics is Athena over the zones), [ADR 0011](0011-label-store-s3-ledger.md) (the ledger is queryable without a database)

## Context

The owner wants to query the published datasets and the label ledger together, and to see
what is going on across the system, at no cost while nobody is looking. The data is already
in S3 as gzip JSON lines. Run, grant, audit and job records are in the DynamoDB control
table, which Athena cannot read directly.

## Decision

1. **Athena is the query engine and the Glue Data Catalog holds the tables.** One database
   per stage, `refinery_<stage>`, in its own `analytics` stack that holds no data.
2. **Tables read the files where they already are.** `ledger` and `dataset_records` are
   partitioned, and `refinery analytics sync` registers each partition with its exact
   prefix. The storage layout does not change and no second copy of the ledger is written.
3. **Control state is queried from a snapshot.** `sync` scans the control table and writes
   one flat JSON-lines file per record kind to `analytics/control/` in the artifacts zone.
   Key material, tokens, buyers, licenses and shares are not copied.
4. **One workgroup with an enforced scan limit** (1 GB per query by default). Results go to
   `athena-results/` in the artifacts zone and expire after 30 days.
5. **Dashboards are saved queries.** Twelve named queries ship with the stack and are also
   runnable from `refinery analytics query --name`. No BI tool is provisioned.
6. **A read-only analyst policy** covers the workgroup, the catalog, ledger batches,
   published datasets and the snapshot. It denies the quarantine zone and is not granted the
   clean zone or labeled records.

## Options considered

| Option | Why not |
|---|---|
| Table at the labeled bucket root, filtered by path | Reads `gt/` task files and `final/` records (which carry text) on every query; a path filter does not stop the scan |
| Partition projection | The layout is not `key=value` and has a fixed `judgments/` segment; projection would force every query to name the supplier and run |
| A Parquet copy of the ledger (ADR 0011, item 3) | A second writer and a `pyarrow` dependency in the Lambda package for a saving that is cents at pilot size. Deferred, not rejected |
| DynamoDB export to S3 for the control table | Asynchronous, lands under a new prefix each time, and exports key material; a scan of tens of thousands of items is simpler |
| Athena DynamoDB connector | A Lambda from the Serverless Application Repository to own and patch, and each query spends read capacity on the live table |
| A Glue crawler | Bills per run and guesses schemas from a layout it does not understand |
| QuickSight or Amazon Managed Grafana | A monthly fee per user whether or not anyone looks (prices unverified); breaks [ADR 0001](0001-aws-serverless-zero-idle-cost.md) |
| Redshift Serverless or OpenSearch | A warehouse or a domain for data that is megabytes |

## Consequences

- **Cost:** nothing while idle. The Glue Data Catalog stores the first million objects free
  and charges USD 1.00 per 100,000 objects a month after that
  ([AWS Glue pricing](https://aws.amazon.com/glue/pricing/), read 2026-11-21). Athena charges
  per data scanned with a 10 MB minimum per query; the rate, USD 5 per TB, is from AWS
  documentation read 2026-11-21 and is unverified for `us-west-2`. At that rate the default
  scan limit caps one query at about half a US cent.
- **Freshness:** answers are as fresh as the last `sync`. Each snapshot row carries
  `snapshot_at`. Live alerting stays in CloudWatch
  ([ADR 0012](0012-observability-and-alerting.md)).
- **Isolation:** the analyst identity reads across suppliers by design. It is operator-only
  and read-only. [ADR 0015](0015-tenant-isolation.md)'s four layers are unchanged for
  everything else.
- **Scale:** JSON lines are read in full, so a query over a whole version scans the whole
  version. Fine for megabytes and gigabytes.
- **Extensibility:** a new dataset type needs no table. Its records appear in
  `dataset_records` through the shared `metadata` struct; type-specific columns are added to
  `tables.json`.

## Revisit when

A single query regularly hits the scan limit, the ledger passes tens of gigabytes (write the
Parquet copy then), control state needs to be fresher than a manual `sync` (run it at the
end of the pipeline), or more than one person needs charts (reconsider a BI tool with its
monthly cost stated).
