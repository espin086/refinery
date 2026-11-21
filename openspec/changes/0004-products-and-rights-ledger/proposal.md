# Four products and a rights ledger: sell clean data, labeled data, model weights and hosted models

Issue: [#10](https://github.com/espin086/refinery/issues/10). This is a planning-only change;
it must merge before any implementation. It builds on
[change 0001](../0001-platform-foundation/proposal.md) and
[change 0003](../0003-athena-analytics/proposal.md).

## Why

The platform was planned around one sentence, "the brokerage sells data, not models"
([ADR 0008](../../../context-lake/decisions/0008-ephemeral-training-sagemaker-spot.md)).
The owner has widened the business to four products, each sold to several buyers:
de-identified data, labeled data, the weights of a trained model, and paid access to a model
we host. Today a grant is a flat list of uses, one use (`training`) is checked for
everything, a license names only a dataset type, and nothing can say whether a given model
may be sold or what stops when a supplier leaves.

The user-visible outcome, as commands:

```bash
# what a supplier allows, per channel, with what happens when it ends
refinery grant add --supplier acme --agreement grant.pdf \
  --channel data:share=0.30 \
  --channel labeled-data:tiers=model-labeled,human-verified,share=0.20 \
  --channel train \
  --channel model-hosted:on-end=wind-down:30,share=0.20

# what may we sell, and what blocks it
refinery rights check support-tickets@2026.12.1
refinery rights check model:support-tickets-gemma@2026.12.1
refinery rights impact --grant grt_...             # what a revocation would stop

# models become releasable, sellable assets
refinery model release trn_... --version 2026.12.1
refinery license add --buyer B --asset model:support-tickets-gemma@2026.12.1 \
  --channel model-weights --agreement license.pdf
refinery model share support-tickets-gemma@2026.12.1 --buyer B

# hosted access, by the hour or by use
refinery license add --buyer C --asset model:support-tickets-gemma@2026.12.1 \
  --channel model-hosted --mode dedicated --price-per-hour 14
refinery host deploy support-tickets-gemma@2026.12.1 --license lic_...
refinery host key create --license lic_...
refinery host usage --month 2026-12

# what we earned and what each supplier is owed
refinery ledger statement --month 2026-12
```

## What Changes

- **Scope.** Four products over one rights chain; models are first-class assets. Each
  product has its own buyer persona, set out in `design.md`.
  [ADR 0022](../../../context-lake/decisions/0022-four-products-one-rights-chain.md).
- **Grants carry a right per channel** (`data`, `labeled-data`, `train`, `model-weights`, `model-hosted`),
  each with dates, tiers, exclusivity, denied buyers, an end-of-right rule and a revenue
  share. [ADR 0023](../../../context-lake/decisions/0023-rights-ledger.md).
- **Effective rights are computed from lineage** for any dataset version or model, and
  checked at publish, training start, model release, license creation, delivery, deployment
  and hosted key issue.
- **Licenses name an asset and a channel**, replacing the license keyed by dataset type.
- **A rights ledger**: grants, assets, licenses, deliveries and hosted usage as append-only
  records, with a statement of revenue and supplier share, and tables in the analytics
  database.
- **Model release gate** with a memorization test, and **weights delivery** by signed links.
  [ADR 0024](../../../context-lake/decisions/0024-selling-and-hosting-models.md).
- **Hosting for buyers**: `dedicated` and `shared` modes behind a `HostingBackend` port,
  on Fireworks (the cheapest option found), behind our own metering gateway in our AWS
  account so that buyers see only Refinery. Bedrock Custom Model Import is the fallback for
  a buyer that requires AWS.
- **A supplier can be a buyer.** A model trained on a supplier's data can be sold back to
  that supplier as hosted access or weights, as well as to other businesses when its grant
  allows.
- **What each buyer persona was missing** (`design.md`, "Closing the persona gaps"): a
  sample before paying, a fixed held-back test set, delivery into the buyer's own S3
  bucket, licenses that include later versions, counsel-approved terms for model sales,
  merged full weights, a measured service level for dedicated hosting, and a usage page for
  buyers.
- **Zero idle cost gains one exception**: an hourly-billed deployment may exist only while a
  license covers it, with a reaper and an alert.
- **BREAKING for the foundation's plan**: the training-jobs requirement "No inference
  infrastructure is created" is replaced by the hosting requirements here, and the
  governance requirement that a grant records "permitted uses" becomes channel rights.

## Non-goals

- Invoicing, payment collection and tax. The ledger produces the figures; a billing system
  (Stripe or another) is a later change.
- Legal conclusions. What a grant must say, whether weights are a derivative of the data,
  and data broker registration are counsel's.
- Multi-region hosting, and a response-time promise for `shared` hosting.
- A public catalogue or self-service checkout. Sales stay operator-driven; buyers get a
  usage page and a sample by link, not an account portal.
- Delivery into clouds other than Amazon S3. Signed links work from anywhere.
- Writing the warranty and liability terms. Counsel writes them; the platform refuses model
  sales until an approved template is on record.
- Interpreting `field_of_use` and `territory` text automatically.
- Any change to ingestion, de-identification or labeling.

## Cost

| New resource | Idle cost | Unit cost driver |
|---|---|---|
| Rights, asset, license, delivery and usage items in the control table | Storage | DynamoDB on-demand requests (USD 0.625 per million writes, [ADR 0003](../../../context-lake/decisions/0003-s3-zones-and-dynamodb-control-plane.md)) |
| Model gateway (Lambda function URL) | None | Requests and duration |
| Hosting reaper (Lambda on a schedule) | None | One short run every 15 minutes while any deployment exists |
| Fireworks deployment | None when deleted or scaled to zero | USD 8.00 per H100 hour, billed per minute ([research note](../../../context-lake/2026-11-20-fireworks-gemini-evaluation-research.md), read 2026-11-20) |
| Bedrock imported model | Model storage (an AWS example shows USD 3.90 a month, may be dated) | Per active model copy in 5-minute windows; an AWS example gives USD 0.157 a minute for an 8B model, may be dated ([Bedrock cost guide](https://docs.aws.amazon.com/bedrock/latest/userguide/import-model-calculate-cost.html), read 2026-11-21) |
| Three alarms | Inside the cap of 20 ([ADR 0012](../../../context-lake/decisions/0012-observability-and-alerting.md)); six exist today | None |
| Delivery copy (Lambda per object) | None | Requests and duration; S3 transfer out of region when the buyer's bucket is elsewhere (rate unverified), priced into the license |
| Availability probe (Lambda on a schedule) | None; scheduled only while a dedicated deployment exists | One short call every five minutes per dedicated deployment |
| Merge job (SageMaker training job) | None; exists for the merge | Instance-seconds, once per merged release |
| Buyer usage page (link broker) | None | Requests |

A `dedicated` deployment is the one thing here that bills by the hour. It exists only while
a license with an hourly price covers it.

## Throughput

- **Rights check:** one read of the asset's lineage and one read per grant in it. A version
  has one supplier, or a handful when pooled. No quota is near.
- **Gateway:** one Lambda invocation per buyer request, streaming the provider's response.
  It fans out by Lambda concurrency, which is the first quota; the deployment's own tokens
  per second is the second, measured per model by the PoC cost report.
- **Usage records:** one per deployment-hour and one per key per five minutes of activity,
  not one per request.
- **Delivery copy:** one Lambda per object, 20 at a time by default. Shards are a few
  megabytes, so a 100 GB version of 25,000 shards is 25,000 server-side copies. The first
  limit is Lambda concurrency; merged weights above 5 GB use multipart copy.

## Observability

| Stage | Logs and measures | Alert |
|---|---|---|
| Rights check | Asset, channel, result, blocking grant id | None; a refusal is an answer |
| Grant ends or is revoked | Affected asset, license, deployment and key ids | Urgent: `rights-ended-with-live-products`, runbook of the same name |
| Gateway | Key id, license id, model, status, duration, token counts | Notice: `gateway-error-rate`, runbook `hosted-model-errors` |
| Deployments | Deployment id, license id, hourly cost, deadline, state | Urgent: `unlicensed-deployment`, runbook of the same name |
| Model release | Model id, test name, rates and counts | None; a failed release is an answer |
| Delivery copy | License, destination bucket and prefix, object and byte counts, checksum result | Notice: a failed or mismatched copy, on the existing run-failed topic |
| Service level | Per license: requests, failures, probe results, month-to-date availability | Notice: `hosted-availability-below-target`, runbook of the same name |

No prompt, completion or record text reaches logs, metrics or traces. The memorization test
logs rates and record ids only.

## Risks

- **A wrong "yes".** The check is only as good as the grant terms entered. Every grant keeps
  the SHA-256 of the signed agreement, and free-text limits are shown for a person to
  confirm at each sale.
- **Copies cannot be recalled.** Delivered data and weights stay with the buyer. The grant's
  `on_end` and the license say what the buyer must then do; the platform lists who holds
  what.
- **A model repeats training text.** The release gate tests for it. The threshold is a task
  to measure on the PoC model, not a number assumed here.
- **A deployment outlives its license.** Reaper, deadline and an urgent alert.
- **Unverified facts.** Bedrock's support for Gemma and its current rates; the Fireworks
  paths already listed as unverified in ADR 0017; whether Fireworks' terms allow reselling
  its service under our name.
- **Not naming the host.** The gateway hides it technically. Whether a buyer contract or a
  privacy law requires naming subprocessors is for counsel before the first hosted sale.
- **Rollback.** The plan is documents. In implementation, channel rights are additive on the
  grant item and the old `uses` field is kept until migration is proven.
