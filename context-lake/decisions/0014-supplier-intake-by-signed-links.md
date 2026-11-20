# 0014. Supplier intake by signed upload links, issued by one small link broker

**Status:** proposed · **Date:** 2026-11-20 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

Until now only the operator uploaded, with `refinery ingest`. A real supplier will not be given
AWS credentials, and will want to send an archive from their own machine without installing
anything heavy. The owner asked whether upload can also be done through a link. The same
problem exists for delivery: a link signed with temporary credentials can stop working when
those credentials expire (to be confirmed against the current AWS documentation in task 3.4),
so a link made today may not last the days a buyer needs.

## Decision

1. **Yes: suppliers upload with signed links.** The operator runs
   `refinery intake create --supplier <id> --type <type>`. It checks the supplier's rights
   grant, creates a run, and prints an intake message: a one-time token, an expiry, the
   maximum size and short instructions.
2. **A link broker issues links on demand.** One small Lambda function behind a function URL
   (no idle cost) accepts the token, checks it against the control table and returns signed
   S3 requests for that intake only. Because links are made at the moment they are used, they
   are valid for minutes and never need to outlive a credential. The same broker issues
   delivery download links (ADR 0009 and the delivery section of the design).
3. **Multipart upload in parts.** For a large archive the broker starts a multipart upload and
   returns signed URLs for each part as the uploader asks for them (S3 allows up to 10,000
   parts of 5 MiB to 5 GiB, and objects up to 5 TiB). A 100 GB archive in 64 MiB parts is
   about 1,600 parts. Parts can be retried and resumed.
4. **What the supplier does: open a link and choose files.** Owner decision, 2026-11-20:
   data always lands in our own S3 bucket and the supplier installs and configures nothing.
   The intake link opens an upload page served by the link broker itself (HTML from the same
   function URL, so no web server and no idle cost). The supplier drags in or picks files; the
   page uploads them straight into our quarantine bucket in parallel parts, shows progress,
   and resumes from the last finished part if the connection drops and the link is reopened.
   No AWS account, no software, no script. The quarantine bucket carries a CORS rule that
   allows uploads only from the broker's own address. A stdlib-only script remains an
   optional path for archives too large to keep a browser tab open for.
5. **Links can only write.** An upload link cannot list or read. The broker builds the object
   key from the token's supplier and run through one function that rejects anything else, and
   requires the supplier's KMS key on the write, so the object lands encrypted under the
   right tenant's key ([ADR 0015](0015-tenant-isolation.md)).
6. **Token properties.** Stored hashed; scoped to one supplier, one run and the upload
   direction; expires (default 7 days); limited number of use; revocable with
   `refinery intake revoke`; every issue and use is an audit event.
7. **Untrusted content.** Everything uploaded is hostile until parsed. The parse stage runs
   with limits on size, entry count, nesting and compression ratio, rejects executables, and
   fails the run rather than the platform. Optional adapter: Amazon GuardDuty Malware
   Protection for S3 on the quarantine bucket.
8. **Integrity without supplier effort.** The page computes a SHA-256 for each part in the
   browser and sends it with the part, so S3 rejects a part that arrives damaged (exact
   checksum behaviour with signed part links to be confirmed in task 3.4). The page writes
   the file manifest itself; the intake stage checks it before the run starts, and a
   mismatch stops the run with status `integrity-failed`.

## Options considered

| Option | Why not |
|---|---|
| Plain presigned PUT URLs created by the operator ahead of time | Fine for small single files. Large archives need multipart with many links, and links minted ahead of time carry the credential expiry problem |
| Presigned POST with a policy | Good controls (key prefix, size range, required headers) but single-request only, so not for multi-gigabyte files. Used for small manifests |
| AWS Transfer Family (SFTP) | Familiar to suppliers, but an endpoint bills by the hour whether or not anyone uploads (about USD 0.30 per hour, unverified), against ADR 0001 |
| IAM users or roles for suppliers | Supplier credentials in our account; the opposite of tenant isolation |
| Supplier pull from their bucket (DataSync or S3 replication) | Best for very large archives and avoids upload time. Needs the supplier to grant us access. Kept as a later intake path behind the same `refinery intake` command |
| Physical transfer devices | Only above tens of terabytes |

## Consequences

- **Cost:** the broker bills per request; S3 receives data free of charge. Nothing is
  provisioned.
- **Throughput:** upload speed is the supplier's network. The pipeline starts when the last
  part completes. Parts upload in parallel, so a 100 GB archive on a fast link takes tens of
  minutes, on a slow link a day. This time is outside the 4 hour target in
  [ADR 0010](0010-throughput-targets-and-scaling.md), which starts at upload complete.
- **Security:** the function URL is public, so the token is the only credential. The broker
  rate limits, uses reserved concurrency to cap cost from abuse, and answers every failure
  with the same response so tokens cannot be probed.
- **Extensibility:** a new intake path (supplier bucket pull, API push) is another way to
  fill the same quarantine prefix; the pipeline sees only an object-created event.
- **Trade-off:** one more component to secure. It is a few hundred lines with no data access
  beyond issuing links, and it is covered by the isolation tests in ADR 0015.

## Revisit when

A supplier's archive is too large for one browser session (offer the script or a pull from
the supplier's bucket), or a supplier needs an SFTP endpoint contractually.
