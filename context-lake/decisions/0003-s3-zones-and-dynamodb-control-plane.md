# 0003. S3 data zones and a DynamoDB on-demand control plane

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

The platform stores two different things. Bulk text moves through stages and must be cheap
per gigabyte and strictly separated by sensitivity. Small records (grants, runs, audit
events) must be read and written by many short-lived functions, with no connection pool and
no server.

## Decision

1. **Five S3 zones**, one bucket each: `quarantine` (raw), `clean` (de-identified),
   `labeled`, `datasets` (published, versioned) and `artifacts` (checkpoints, models,
   reports). One bucket per zone makes the access rule a bucket policy, not a prefix
   convention.
   The quarantine bucket and supplier keys sit in the `refinery-cleanroom` stack with the
   de-identifier (ADR 0005); the other zones sit in `refinery-data`.
2. **Quarantine is encrypted with a KMS key per supplier**, with S3 Bucket Keys enabled to
   cut KMS request volume. Other zones use one platform key.
3. **Lifecycle rules:** quarantine objects expire a configurable period after their run is
   published; incomplete multipart uploads are aborted after seven days; old checkpoints
   expire; datasets never expire.
4. **One DynamoDB table, on-demand capacity**, single-table design for suppliers, grants,
   runs and audit events, with point-in-time recovery on.
5. **Analytics, when needed, is Athena over the zones.** No warehouse is provisioned.
6. **Labels are not stored in DynamoDB.** They live in an S3 label ledger in the labeled
   zone ([ADR 0011](0011-label-store-s3-ledger.md)); the table holds per-job pointers.

## Options considered

| Option | Why not |
|---|---|
| One bucket with prefixes | Access control by prefix is easier to get wrong than by bucket; one misplaced policy exposes raw text |
| Aurora Serverless v2 (PostgreSQL) for control data | Relational queries are attractive, and it can pause to zero capacity, but resuming takes seconds, functions need a VPC or the Data API, and it adds a cluster to operate. The control data is key-value shaped |
| Supabase Postgres, as in the owner's other projects | A second provider holding rights and audit data, outside the account's IAM boundary |
| Lakehouse table format (Iceberg) from day one | Useful past tens of terabytes or when buyers query in place. JSONL shards plus a manifest meet the first contracts |

## Consequences

- **Cost:** storage only while idle. DynamoDB on-demand bills per request (USD 0.625 per million
  writes and USD 0.125 per million reads in `us-west-2`, AWS price list of 2026-11-11);
  grants, runs and shards are tens of thousands of items, not millions. Each supplier key is a flat monthly fee (about one US
  dollar, unverified).
- **Scale:** S3 has no practical size limit. The table's partition keys are supplier and run,
  so load spreads with suppliers.
- **Extensibility:** a new dataset type adds prefixes, not buckets. A new record kind adds an
  item type, not a table.
- **Trade-off:** DynamoDB makes ad hoc queries awkward. Reports go through Athena on an
  export, which is acceptable at this size.

## Revisit when

Control data needs joins that single-table design makes painful, a buyer wants to query
datasets in place, or supplier count makes per-supplier key fees noticeable.
