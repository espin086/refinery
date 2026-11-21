# Design: products and the rights ledger

## The chain

```
supplier grant (rights per channel)
   └─ run ─ dataset version (asset; lineage = grants)          ── data / labeled-data ► buyer license ─ deliveries
                └─ training run ─ model version (asset;         ── model-weights ─► buyer license ─ deliveries
                                   lineage = dataset + base)    ── model-hosted ──► buyer license ─ deployment, keys, usage
```

Every arrow to the right is refused unless every grant under the asset allows that channel
today. `train` is checked where the training run starts.

## Buyer personas

One buyer per product. The same company can be more than one, and a hosted-model buyer can
be the supplier itself. "Shown by" names what the platform gives that buyer as evidence;
gaps are things this change still does not deliver.

| Persona | Who they are | What matters most to them | Shown by | Gaps |
|---|---|---|---|---|
| Clean-data buyer (`data`) | An AI team with its own labeling or training process that needs real business text | Proof personal details are gone; the right to use it and where it came from; text that still reads naturally; volume, freshness and few duplicates; a sample before paying; a standard format | Measured removal rate and method on the scorecard; lineage to every supplier grant; consistent surrogates; record counts and duplicate rate; signed links, checksums and `dataset verify`; JSONL | Delivery into clouds other than Amazon S3 |
| Labeled-data buyer (`labeled-data`) | A team training or evaluating a model for a specific task that does not want to label | Everything above, plus: are the labels right, who made them, what each label means, and does training on them help | Label tier per version; human and model agreement on the audit sample; accuracy per workforce tier; label definitions in the dataset card; the Gemma before-and-after evaluation; per-label share and accuracy; a fixed held-back test set | None known |
| Model-weights buyer (`model-weights`) | A company that wants to run the model on its own machines and keep it | How much better it is than the base model and than a frontier model; what it was trained on and that we may sell it; what the license lets them do, forever; that it is safe to load and runs on their hardware; that it does not repeat personal data | Evaluation report and model card; lineage and the rights check; a license naming the asset and channel; safetensors with checksums, pinned base model and its Apache-2.0 license; the memorization test result; an optional merged file; later versions until a date on the license | The wording of warranty and liability terms (counsel) |
| Hosted-model buyer (`model-hosted`) | A business that wants the model's answers without running anything, including a supplier buying a model trained on its own data | A simple API; predictable cost; that its prompts stay private and separate from other buyers; that the service stays up and keeps running if a supplier leaves; clear usage records | One endpoint with its own key; hourly or per-use price on the license; a gateway that logs counts only and keeps buyers apart; the wind-down rule and notice; metered usage per license, a monthly statement, a measured service level and a usage page | Multi-region; a response-time promise in shared mode; whether the host must be named (counsel) |

The personas added requirements to the specs: per-label share and accuracy on a labeled
version's scorecard, a recorded notice to a hosted-model buyer when a wind-down starts, and
everything in the next section.

## Closing the persona gaps

Each gap in the table above that can be closed in software now has requirements and tasks.

| Gap | Design | Why this way |
|---|---|---|
| A sample before paying | A fixed sample chosen by record id (at most 100 records and 1 percent), sent by signed links with the card and scorecard, recorded as a `sample` delivery and checked against the same rights as a sale | A sample is real supplier text leaving, so it follows the rights rule. Fixed, so no buyer can collect a version by asking repeatedly |
| A held-back test set | Each line carries `metadata.split`, set by the hash of the record id that `dataset export` already uses; the manifest counts each split | No change to the shard layout or the analytics tables, and a record can never move from test to training between versions |
| Delivery into the buyer's cloud | Amazon S3 only. The buyer registers a bucket, prefix and account id and allows our delivery role to write. Each copy runs with credentials narrowed to that asset and that prefix, sets the expected bucket owner on every write, and verifies checksums | Server-side copies need no servers, and a copy within one region carries no transfer charge, only request fees (rates unverified). The expected-owner check stops a mistyped or hijacked bucket name. Other clouds keep using signed links |
| Later versions | A license can carry `updates_until`. A later version is deliverable under it until that date, after the usual rights check, and the notice is recorded | Buyers of data and models both ask "do I get the next one"; a date on the license answers it without a new contract each time |
| Warranty and liability terms | Terms templates are records with a SHA-256 and an approver. A model license must name an approved template and carries the warranty, liability limit and permitted uses | The platform cannot write legal terms, but it can refuse to sell a model until counsel's terms exist |
| One merged file | `model release --merged` builds merged safetensors in a job that exists only for the merge, allowed only when the base model is recorded as permitting redistribution of derived weights | Some buyers cannot load an adapter. The base license is the constraint, so it is checked, not assumed |
| Uptime and response time | Only `dedicated` licenses may carry targets. Availability is measured from the buyer's own calls plus a five-minute probe through the gateway that runs only while the deployment exists; the statement shows the result and the credit | A deployment that scales to zero cannot promise response time. Probing a shared deployment would wake the GPU and bill for it |
| A dashboard for buyers | A usage address on the gateway, read with the buyer's key, and a time-limited statement page served by the link broker | Buyers see their own numbers without an always-on portal, which would break zero idle cost |

Still not covered, on purpose: multi-region hosting, delivery into other clouds, and whether
the hosting provider must be named to a buyer, which is counsel's question.

## Records

All in the control table ([ADR 0003](../../../context-lake/decisions/0003-s3-zones-and-dynamodb-control-plane.md)).
Ids, terms and counts only.

| Record | Key | Holds |
|---|---|---|
| Grant, extended | `SUP#<sid>` / `GRANT#<gid>` | Existing fields plus `rights`: a map of channel to terms (ADR 0023) |
| Asset | `ASSET#<kind>:<name>@<version>` / `ASSET` | Kind (`dataset` or `model`), tier, lineage (grant ids, supplier ids, parent asset, base model and license), release state |
| License | `BUYER#<buyer>` / `LICENSE#<lic>` | Asset, channel, mode, term, exclusivity, price terms, agreement SHA-256, state (`active`, `suspended`, `ended`); optional `updates_until`, terms template id, model form (`adapter` or `merged`), availability and response-time targets, credit |
| Delivery | `LIC#<lic>` / `DELIVERY#<ts>#<id>` | What was delivered, link expiry, object count |
| Deployment | `ASSET#model:...` / `DEPLOY#<id>` | Backend, mode, license, hourly cost, deadline, state |
| Hosted key | `TOKEN#<sha256>` / `TOKEN` | License, model, revoked flag; the existing token pattern |
| Destination | `BUYER#<buyer>` / `DEST#<id>` | Bucket, prefix, the buyer's AWS account id, region |
| Terms template | `TERMS#<id>` / `TERMS` | Channel, SHA-256 of the text, approver, approved and withdrawn dates |
| Usage | `LIC#<lic>` / `USAGE#<period>#<id>` | Deployment-hours, requests, input and output tokens for the period |
| Rights event | `SUP#<sid>` / `AUDIT#...` and `ASSET#...` / `AUDIT#...` | Every change above, never updated or deleted |

The link broker and gateway execution roles may read `TOKEN#`, `BUYER#` and `SHARE#` items
today. `ASSET#` and `LIC#` are added for the gateway only.

## The check

`core.rights.effective(lineage, grants, base_license, today) -> {channel: Allowed | Refused}`
is pure and tested against known answers. `Allowed` carries the combined terms: earliest
end, strictest `on_end`, union of denied buyers, exclusivity, and the revenue share per
supplier weighted by that supplier's record count in the asset. `Refused` carries the
reason and the grant. `core.rights.may_license(effective, buyer, existing_licenses)` adds
the buyer-specific checks.

Existing checks are re-pointed, not duplicated: `dataset publish` and `dataset share` use
`data` for a `clean` version and `labeled-data` (with its tiers) for a labeled one; `train run`
uses `train`.

## Ending a right

1. A grant is revoked or reaches a channel's end date (a daily sweep catches dates).
2. The affected set is computed: assets whose lineage holds the grant, their licenses,
   deployments and keys.
3. New licenses, deliveries and keys for those assets are refused from that moment.
4. Each license follows the combined `on_end`: `stop-new` leaves it running to its term;
   `wind-down:<days>` sets its end date, after which keys are revoked and a dedicated
   deployment is removed.
5. An urgent alert lists the set. `refinery rights impact` shows the same list in advance.

A model trained before a `train` right ended stays a valid asset; its sale still needs the
model channels to be in force.

## Model release and the memorization test

A release reads the training run's dataset version, takes a sample of training records,
prompts the model with the opening of each, and measures how much of the rest it
reproduces. Output is also passed through the detector chain. The test, sample size and
threshold are fixed by a task that measures them on the PoC model. The last step of a
release is our own sign-off, recorded with the reviewer and the SHA-256 of the reports. No
supplier approval is asked for: the supplier approved its cleaned data before publishing,
and its grant decides whether models may be made and sold from it. The test runs inside the
training job's evaluation step, so it adds no service.

## Hosting

`HostingBackend` gains `deploy`, `undeploy`, `status` and `invoke` for both modes. Fireworks
is the host for both (owner decision, 2026-11-21) through the existing adapter, extended.
Bedrock Custom Model Import is a second adapter for buyers whose contract requires prompts
to stay inside AWS, built after a spike confirms it accepts the Gemma base and adapter.

The host is not visible to buyers. The gateway is the only buyer-facing address, in our AWS
account under our own domain. It maps model names both ways, drops provider headers and
request ids, rewrites provider errors into our own format, and never returns a provider
URL. Buyer-facing documents name Refinery only. What a contract or law requires us to
disclose about subprocessors is counsel's call (ADR 0024).

The gateway is one Lambda function URL with response streaming, in a new `hosting` stack.
It reads the key, the license and the asset's effective rights (cached for a minute),
forwards the call with the provider's credential from Parameter Store, streams the answer,
and writes counts. It holds no data-zone permission.

## Zones

| Component | Reads | Writes | Quarantine |
|---|---|---|---|
| Rights check | Control table | Audit events | Never; it handles ids only |
| Model release | Datasets (the model's version), artifacts | Artifacts (released model, test report) | Never; it sits after publishing |
| Weights delivery (link broker) | Artifacts, released models only | Delivery records | Never |
| Delivery copy | Datasets and released models, one asset per run | The buyer's bucket and prefix; delivery records | Never |
| Merge job | Artifacts (base model and adapter) | Artifacts (merged release) | Never |
| Gateway | Control table | Usage records | Never; it has no S3 permission |

## Tenant isolation

Layers from [ADR 0015](../../../context-lake/decisions/0015-tenant-isolation.md):

| Layer | Effect |
|---|---|
| Addressing | Released models get keys from a new `model_key(name, version, ...)` beside `dataset_key`, outside supplier prefixes, as published datasets are |
| Keys | Unchanged. Released models and datasets use the platform key |
| Data role | Unchanged. The gateway and rights check never assume it |
| Process | Extended: a model is single-supplier unless every grant in its lineage allows pooling; a buyer's key, usage and prompts are never visible to another buyer |

Buyers become a second kind of tenant on the hosted path. Their isolation is by key and
license, enforced in the gateway.

## What changes in the foundation's specs

Change 0001 is not archived, so its specs cannot be modified by delta here. This change adds
requirements that take precedence, and task 1.2 edits change 0001's text when both are
merged:

- `training-jobs`: "No inference infrastructure is created" is replaced by `model-hosting`.
- `governance`: "permitted uses" on a grant becomes channel rights (`rights-ledger`).
- `dataset-export`: a license "covers the version" becomes a `data` or `labeled-data` license on that asset
  whose tier is allowed (`products`).
- `cost-controls`: the hourly rule gains the licensed-deployment exception (`model-hosting`).

## Diagrams

`context-lake/architecture/c4.md` is updated in this change: the context view shows the
four products and the hosting provider; the container view gains the gateway and the hosted
model; the idle-cost table gains their rows.

## Open questions for the owner

1. Answered 2026-11-21: labeled data is its own channel, `labeled-data`, with its own
   revenue share, because labeling is value we add.
2. Default `on_end` for `model-hosted`: 30 days of wind-down, or stop at once?
3. Answered 2026-11-21: no. The supplier approves only its cleaned data. We approve a
   model's release, and the approval is recorded.
4. Answered 2026-11-21: host on Fireworks because it is cheapest, behind our own AWS
   endpoint, with the provider not visible to buyers. Still open, for counsel: how buyer
   contracts describe subprocessors without naming the host, and whether Fireworks' terms
   allow it.
5. A supplier may buy access to the model trained on its own data. Does it pay the same
   price as other buyers, and does its revenue share apply to its own purchases?
