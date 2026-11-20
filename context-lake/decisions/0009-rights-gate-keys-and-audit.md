# 0009. Rights gate, per-supplier keys and an append-only audit trail

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

A broker is trusted on two claims: "we had the right to sell this" and "we can prove what
happened to it". Platform terms at many software vendors restrict resale and model training,
so the only safe intake is data a supplier exports itself under a signed grant. If a supplier
withdraws, its raw data must become unreadable quickly and provably.

## Decision

1. **Rights grants are records.** Supplier, permitted uses, start and end dates, and the
   SHA-256 of the signed agreement, in the control table.
2. **The gate is the first state of every run** and the first step of ingest and publish.
   A missing, expired or revoked grant stops the run before data is read.
3. **One KMS key per supplier on the quarantine zone** (the full isolation design is
   [ADR 0015](0015-tenant-isolation.md)). Key policy: the ingest role may
   encrypt, the de-identify role may decrypt, nobody else. Scheduling the key for deletion
   makes that supplier's raw data unreadable.
4. **Supplier approval before publish.** The supplier reviews a sample of the clean output
   and the quality scorecard. The approval is a record carrying the SHA-256 of what was
   reviewed, and publish refuses to run without it.
5. **Supplier profile.** Employees, years in business, industry, systems in use, volume,
   languages and geography are stored with the supplier; languages select detectors.
6. **Lineage on every record** (supplier, run, source reference, grant) so derived data can
   be found and removed, and every published shard lists the grants behind it.
7. **Append-only audit events** in the control table. Pipeline roles may put new events and
   may not update or delete them. Events are exported daily to an S3 prefix with Object Lock.
8. **CloudTrail management events on**; S3 data events only on the quarantine bucket.

## Options considered

| Option | Why not |
|---|---|
| One platform key for all suppliers | Cheaper, but deletion means finding and removing every object, and one policy mistake exposes every supplier |
| Checking rights only at ingest | A grant can expire or be revoked while a run waits days on labeling |
| Amazon QLDB for the audit ledger | AWS announced end of support for QLDB; DynamoDB with deny-update policies plus Object Lock exports gives a comparable guarantee |
| Full CloudTrail data events on every bucket | Bills per event on high-volume buckets; the application audit trail covers stage-level actions |

## Consequences

- **Cost:** a flat monthly fee per supplier key, small request charges, CloudTrail data
  events on one bucket.
- **Scale:** grants and audit events are small items; the gate is one read.
- **Extensibility:** a new permitted use (evaluation only, resale, a named buyer) is a value
  on the grant that the gate and the publisher both read.
- **Limit:** deleting a supplier removes raw and derived data in the platform. Versions
  already delivered to a buyer are governed by the license, and the removal command lists
  them so the contract clause can be invoked.
- **Not decided here:** what a grant legally permits, and data broker registration. Counsel
  decides; the platform records.

## Revisit when

Counsel's ruling on the rights chain adds required fields or checks, a buyer asks for an
external attestation of the audit trail, or supplier count makes per-supplier keys costly.
