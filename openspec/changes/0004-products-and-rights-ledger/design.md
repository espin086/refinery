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
gaps are things this change does not deliver.

| Persona | Who they are | What matters most to them | Shown by | Gaps |
|---|---|---|---|---|
| Clean-data buyer (`data`) | An AI team with its own labeling or training process that needs real business text | Proof personal details are gone; the right to use it and where it came from; text that still reads naturally; volume, freshness and few duplicates; a sample before paying; a standard format | Measured removal rate and method on the scorecard; lineage to every supplier grant; consistent surrogates; record counts and duplicate rate; signed links, checksums and `dataset verify`; JSONL | Delivery into the buyer's own cloud; a self-service sample |
| Labeled-data buyer (`labeled-data`) | A team training or evaluating a model for a specific task that does not want to label | Everything above, plus: are the labels right, who made them, what each label means, and does training on them help | Label tier per version; human and model agreement on the audit sample; accuracy per workforce tier; label definitions in the dataset card; the Gemma before-and-after evaluation | Per-label accuracy and class balance on the scorecard; a fixed held-out split in every version |
| Model-weights buyer (`model-weights`) | A company that wants to run the model on its own machines and keep it | How much better it is than the base model and than a frontier model; what it was trained on and that we may sell it; what the license lets them do, forever; that it is safe to load and runs on their hardware; that it does not repeat personal data | Evaluation report and model card; lineage and the rights check; a license naming the asset and channel; safetensors with checksums, pinned base model and its Apache-2.0 license; the memorization test result | Merged full weights; warranties and liability terms (counsel); a path to updated versions |
| Hosted-model buyer (`model-hosted`) | A business that wants the model's answers without running anything, including a supplier buying a model trained on its own data | A simple API; predictable cost; that its prompts stay private and separate from other buyers; that the service stays up and keeps running if a supplier leaves; clear usage records | One endpoint with its own key; hourly or per-use price on the license; a gateway that logs counts only and keeps buyers apart; the wind-down rule and notice; metered usage per license and a monthly statement | Uptime and response-time promises; multi-region; a buyer-facing dashboard; whether the host must be named (counsel) |

Two requirements follow from the personas and are added to the specs: the scorecard of a
labeled version reports accuracy per label and the share of each label, and a hosted-model
buyer is given notice when a wind-down starts.

## Records

All in the control table ([ADR 0003](../../../context-lake/decisions/0003-s3-zones-and-dynamodb-control-plane.md)).
Ids, terms and counts only.

| Record | Key | Holds |
|---|---|---|
| Grant, extended | `SUP#<sid>` / `GRANT#<gid>` | Existing fields plus `rights`: a map of channel to terms (ADR 0023) |
| Asset | `ASSET#<kind>:<name>@<version>` / `ASSET` | Kind (`dataset` or `model`), tier, lineage (grant ids, supplier ids, parent asset, base model and license), release state |
| License | `BUYER#<buyer>` / `LICENSE#<lic>` | Asset, channel, mode, term, exclusivity, price terms, agreement SHA-256, state (`active`, `suspended`, `ended`) |
| Delivery | `LIC#<lic>` / `DELIVERY#<ts>#<id>` | What was delivered, link expiry, object count |
| Deployment | `ASSET#model:...` / `DEPLOY#<id>` | Backend, mode, license, hourly cost, deadline, state |
| Hosted key | `TOKEN#<sha256>` / `TOKEN` | License, model, revoked flag; the existing token pattern |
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
