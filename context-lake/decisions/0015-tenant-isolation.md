# 0015. Tenant isolation: the supplier is the boundary, enforced in four independent layers

**Status:** proposed · **Date:** 2026-11-20 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

One mistake that mixes two suppliers' data ends the business: a supplier's records in another
supplier's dataset, a labeler seeing two clients' tickets, or a buyer receiving data nobody
licensed to them. The platform is multi-tenant by design (one set of functions serves every
supplier), so isolation has to be enforced by the platform and proven by tests, not left to
careful code. The owner asked how to make sure data is never mixed up.

## Decision

**The tenant is the supplier.** Every object, record, key, job, log line and table item
carries an opaque supplier id (a ULID, not the company name). Four layers each stop a
cross-tenant read on their own, so a bug in one layer does not expose data.

1. **Addressing.** Every S3 key is `<zone>/<supplier_id>/<run_id>/...`, built by one function
   in `core` that rejects ids that are not well-formed. No other code concatenates keys.
   Tests fuzz it with path traversal and look-alike ids.
2. **Encryption.** Each supplier has its own KMS key on the quarantine zone and its own
   derived key on later zones. The key policy allows use only to principals carrying that
   supplier's id as a session tag. A principal with S3 access to another tenant's objects
   still cannot decrypt them.
3. **Identity, per shard.** Functions have no direct data permissions. For each unit of work
   the function assumes a data role for that supplier with `sts:AssumeRole`, passing the
   supplier id as a session tag. The role's policy uses that tag in resource paths
   (`.../${aws:PrincipalTag/supplier_id}/*`) and in the DynamoDB leading-key condition, so
   the credentials in memory can only touch one tenant. A function working on supplier A
   cannot read supplier B even if its code asks to. Credentials are cached per supplier and
   never shared across runs.
4. **Process.** No batch, job, manifest or version mixes suppliers unless every contributing
   supplier's grant explicitly allows pooling:
   - **Labeling:** one supplier per Ground Truth job and per input manifest.
   - **Datasets:** a version is single-supplier by default; a pooled version needs a
     `pooling` use on each grant and is flagged in its manifest and scorecard.
   - **Training:** a run reads one dataset version; the model card lists every supplier that
     contributed, and supplier removal lists the models trained on that supplier's data.
   - **Surrogates:** each supplier has its own secret, so the same person gets unrelated
     surrogates in two suppliers' data and cross-tenant linkage is impossible. The secret is
     generated at onboarding, encrypted under that supplier's key and decrypted once per
     shard, which keeps KMS calls proportional to shards.
   - **Observability:** logs and traces carry the supplier id but never record text; metrics
     carry no supplier dimension.

**Proof, not trust.** Isolation is tested at three levels:

- **Policy tests** over the Terraform plan and the IAM policy simulator: for two test
  suppliers, every data role is denied every action on the other's prefix and key.
- **Negative functional tests:** with credentials for supplier A, every stage attempts to read
  and write supplier B's objects and items, and each attempt must fail.
- **Canary leak test in the PoC:** the public dataset is split into two synthetic suppliers,
  each record seeded with a unique canary string per supplier. After both run concurrently,
  a search of every zone, manifest, ledger, log and delivery manifest must find no canary in
  the other tenant's area. This runs on every deploy to a real account.

## Options considered

| Option | Why not |
|---|---|
| Convention only: prefix per supplier, trust the code | One bad join or loop sends data to the wrong place. No second layer catches it |
| A bucket per supplier | Strong and simple to delete. The account allows 10,000 buckets by default (unverified), bucket count grows with suppliers, and every stage needs a bucket list. Remains the choice for a supplier who demands it |
| S3 Access Points per supplier | Scales policy size past the 20 KB bucket policy limit. Useful later; the session-tag policy in layer 3 already keeps one policy for every tenant |
| One AWS account per supplier | The strongest isolation and the cleanest cost split, with a separate Terraform apply per supplier. Heavy before there is a second supplier. The clean room stack can already move to its own account |
| A separate deployment of the pipeline per supplier | Isolation by duplication; cost and maintenance grow with every supplier |
| Row-level security in a database | Fits relational data. The data here is objects, and the control table already uses leading-key conditions |

## Consequences

- **Cost:** a KMS key per supplier (about USD 1 per month each, unverified) and one STS call
  per supplier per container, which is free. No other resources scale with suppliers.
- **Throughput:** assuming a role adds a call per shard group, not per record, in line with
  [ADR 0010](0010-throughput-targets-and-scaling.md).
- **Extensibility:** a new dataset type or stage inherits all four layers because they live in
  shared modules. A new supplier is an onboarding command (`refinery supplier add`) that
  creates the key, the surrogate secret and the control items.
- **Limits:** quotas apply: customer managed keys per region and role session count. Both
  are far above a first hundred suppliers; check them in task 1.4.
- **Residual risk:** the operator's own role can reach everything the data roles can, by
  design. A compromised operator session defeats isolation. That is why the everyday role
  has no access to quarantine ([ADR 0009](0009-rights-gate-keys-and-audit.md)) and why every
  assumption of a supplier data role is an audit event.

## Revisit when

A supplier demands its own bucket or account, supplier count passes the key quota, or an
independent auditor asks for separation stronger than layers 1 to 4.
