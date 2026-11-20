# 0011. Labels live in an S3 label ledger; DynamoDB holds only pointers

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

Every record gets a model label, some get human judgments, and all of it must be kept:
which model, which prompt version, which annotator, what confidence, when. The owner asked
where labels are held and whether DynamoDB is too expensive for it.

## Is DynamoDB expensive?

Not at this size. Measured rates for `us-west-2`, from the AWS price list published
2026-11-11 and fetched 2026-11-19
(`https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonDynamoDB/current/us-west-2/index.json`):

| On-demand item | Rate |
|---|---|
| Write request units | USD 0.625 per million |
| Read request units | USD 0.125 per million |
| Storage | USD 0.25 per GB-month beyond 25 free GB |

Two million judgments of up to 1 KB each cost `2 x 0.625 = USD 1.25` to write. The cost
shows up at scale and in the wrong shape of access:

| At one billion judgments of 1 KB | DynamoDB on-demand | S3 |
|---|---|---|
| Writing | USD 625 | Request charges on a few thousand shard files |
| Storing 1 TB | About USD 250 per month | About USD 23 per month at standard rates (unverified), less when compressed |
| Reading all of it to build a dataset | A full table scan | Parallel reads of shard files |
| Item size | 1 KB per write unit, 400 KB hard limit | No limit |

So price is not the main reason. Labels are written in bulk, read in bulk, never updated,
and shipped to buyers as files. That is an object store's workload, not a key-value store's.

## Decision

1. **The label ledger.** Labels are append-only compressed JSONL in the labeled zone:
   `labeled/<type>/<run>/judgments/part-*.jsonl.zst`, one line per judgment:
   record id, task, value, source (`model` or `human`), model id and prompt version or a
   pseudonymous annotator id, confidence, job id, timestamp.
2. **Never updated in place.** A correction is a new judgment. The consolidated label on a
   record is computed from its judgments at consolidation, and both are kept.
3. **Queryable without a database.** A Glue Data Catalog table over the ledger makes it
   readable from Athena, billed per query by data scanned. A Parquet copy is written at
   consolidation for cheaper scans.
4. **Ground Truth output manifests and Bedrock batch outputs stay in S3** as the raw
   evidence; the ledger is the normalized form of both.
5. **DynamoDB holds pointers only:** one item per labeling job and per run (status, counts,
   S3 locations, agreement). Written per job, never per record.
6. **Annotator identity is pseudonymous in the ledger.** The mapping to a person stays in
   the workforce directory.

## Options considered

| Option | Why not |
|---|---|
| A DynamoDB item per judgment | Affordable at pilot size, but storage costs about ten times S3 at scale, bulk reads are scans, and labels would still have to be exported to files for every dataset version |
| Aurora Serverless PostgreSQL | Rich queries, but a cluster to operate and a VPC or Data API in every function, for data that is append-only |
| Apache Iceberg tables (S3 Tables) | Good when labels need row-level updates or time travel queries at tens of terabytes. The ledger's layout converts cleanly later |
| Ground Truth manifests alone | Human labels only, in a per-job layout; model pre-labels and cross-job history need a common form |
| SageMaker Feature Store | Built for model features with online lookups; billed for both stores |

## Consequences

- **Cost:** storage at S3 rates, Athena only when queried, nothing while idle.
- **Throughput:** label writes are shard files, in line with [ADR 0010](0010-throughput-targets-and-scaling.md).
- **Extensibility:** a new label task is a new `task` value, not a schema change. Several
  tasks on the same records coexist in the ledger.
- **Audit:** every published label traces to its judgments, the model and prompt or the
  annotator, and the job.
- **Trade-off:** no millisecond lookup of one record's label. Nothing in the pipeline needs
  one; if a review tool does later, it can index the ledger.

## Revisit when

A tool needs single-record label lookups, or the ledger passes tens of terabytes and
compaction or row-level deletes become frequent (move to Iceberg).
