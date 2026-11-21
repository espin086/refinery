# Design: Athena analytics

## Where each table reads

| Table | Zone | Location | Filled by |
|---|---|---|---|
| `ledger` | labeled | one partition per `<supplier>/<run>/prelabel/` and per `<supplier>/<run>/judgments/<job>/` | pipeline and `label consolidate` write the files; `sync` registers the partition |
| `dataset_records` | datasets | one partition per `<type>/<version>/shards/` | `dataset publish` writes; `sync` registers |
| `suppliers`, `grants`, `runs`, `audit_events`, `labeling_jobs`, `approvals`, `training_runs`, `dataset_versions` | artifacts | `analytics/control/<table>/snapshot.jsonl.gz` | `sync` rewrites |

No component here reads the quarantine zone or the clean zone. Analytics sits after
de-identification and after publishing: the ledger holds record ids and labels, not text, and
`dataset_records` holds text that was already published to buyers. The labeled zone's
`final/` shards carry record text before supplier approval, so they are neither a partition
nor granted to the analyst policy.

## Why partitions are registered and not projected

The ledger's layout is `<supplier>/<run>/judgments/<job>/`, which is not `key=value` and
shares its run prefix with `gt/` task files and `final/` records. Pointing a table at the
bucket root would read those too. Partition projection cannot skip a fixed path segment
without making the caller name the supplier and run in every query. Registering each
partition with its exact location keeps the existing layout
([CONTRACTS section 3](../../../docs/dev/CONTRACTS.md)), reads only ledger files, and costs
one free catalog object per batch.

## Why a snapshot and not the table

DynamoDB cannot be read by Athena without a connector Lambda or an export. A point-in-time
export is asynchronous and lands under a new random prefix each time. The control table is
tens of thousands of items
([ADR 0003](../../../context-lake/decisions/0003-s3-zones-and-dynamodb-control-plane.md)),
so `sync` scans it once and writes one flat file per record kind. Maps become one JSON string
column (`stats_json`, `detail_json`) read with `json_extract_scalar`. Left out on purpose:
`secret_ct`, `kms_key_arn`, the supplier profile, the agreement hash, and every token,
pointer, buyer, license and share item.

## Tenant isolation

Layers from
[ADR 0015](../../../context-lake/decisions/0015-tenant-isolation.md):

| Layer | Effect |
|---|---|
| Addressing | Unchanged. Supplier keys still come from `core.keys`. The snapshot and results use two fixed platform prefixes in the artifacts zone, like `access-logs/` and `evals/`. |
| Keys | Unchanged. No supplier key is used; the analyst may decrypt with the platform key only through S3. |
| Data role | Not used. The analyst policy is a second, read-only identity that spans suppliers by design, limited to ledger batches, published datasets and the snapshot. It cannot assume the data role. |
| Process | Unchanged. No job, version or model is created. A query can join suppliers; that is an operator view and is never delivered to a supplier or buyer. |

`refinery analytics sync` runs with the operator's own credentials, as `refinery report`
does.

## Cost guard

The workgroup enforces its configuration, so a client cannot override the result location or
the scan limit. A query that would scan more than `scan_limit_mb` (default 1,024) is
cancelled by Athena. Prices and sources are in `proposal.md`.

## Diagram

`context-lake/architecture/c4.md` gains the `refinery-analytics` stack in the container view
and a row in the idle-cost table.

## Not verified here

- The stack has not been applied to an AWS account from this change's session.
- The Athena rate for `us-west-2` and the BI tool prices are unverified.
- Saved queries were checked for table and column names against `tables.json`, not run.
