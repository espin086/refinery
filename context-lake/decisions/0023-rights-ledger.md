# 0023. A rights ledger: channel rights in, licenses out, and a check derived from lineage

**Status:** proposed · **Date:** 2026-11-21 · **Change:** [0004-products-and-rights-ledger](../../openspec/changes/0004-products-and-rights-ledger/proposal.md) · **Issue:** [#10](https://github.com/espin086/refinery/issues/10)
**Extends:** [ADR 0009](0009-rights-gate-keys-and-audit.md) (grants are records, the gate, the audit trail)

## Context

Today a grant is a list of words (`uses`) and a buyer license names a dataset type and
versions. `refinery dataset publish` checks one use, `training`, for everything. That cannot
express four products ([ADR 0022](0022-four-products-one-rights-chain.md)), and nothing
answers "may we sell this model to this buyer" or "what stops if this supplier leaves".

## Decision

1. **A grant carries one right per channel.** Channels are `data` (clean data), `labeled-data`,
   `train`, `model-weights` and `model-hosted`. Each right has its own terms:

   | Term | Meaning |
   |---|---|
   | `starts`, `ends` | When the right is in force |
   | `tiers` (`labeled-data` only) | Which label tiers may be sold: `model-labeled`, `human-verified` |
   | `exclusive_to` | A buyer who holds the channel alone, or none |
   | `buyers_denied` | Buyers who may not receive it, for example the supplier's competitors |
   | `field_of_use`, `territory` | Free-text limits, recorded and shown at every sale; checked by a person |
   | `on_end` | What happens to things already sold when the right ends or is revoked: `stop-new` (no new sales, existing licenses run to their term) or `wind-down:<days>` (existing access also ends after that many days) |
   | `revenue_share` | The supplier's share, as a fraction, used to compute what is owed |

   `pooling` and `external-processing` stay as grant-wide flags. A channel a grant does not
   list is refused. `data` and `labeled-data` are independent: a labeled version is sold
   under `labeled-data` alone, with its own revenue share, and a grant that lists only
   `data` allows the `clean` tier and nothing labeled.
2. **Every sellable thing is an asset with a lineage.** A dataset version's lineage is the
   grants behind its shards (already in `lineage.json`). A model's lineage is its dataset
   version, so the same grants, plus the base model and its license.
3. **Effective rights are computed.** For an asset and a channel, the answer is the
   intersection of every grant in the lineage: allowed only if all allow it; the earliest
   end date; the strictest `on_end`; the union of denied buyers; exclusive if any grant says
   so. A refusal names the supplier and grant that caused it. The base model's license must
   also permit redistribution for `model-weights` and commercial serving for `model-hosted`.
4. **A license is the outbound record.** Buyer, asset, channel, term, exclusivity, price
   terms and the SHA-256 of the signed agreement. Creating one runs the check and also
   refuses a clash with an existing exclusive license.
5. **The check runs at every point where something leaves or starts.** Publish, training
   start, model release, license creation, dataset and weights delivery, deployment, and
   every hosted API key.
6. **Deliveries and usage are ledger entries.** Each dataset or weights download link, and
   each hour and request of hosted use, is an append-only record against a license. From
   them the ledger computes revenue per license and the share owed to each supplier.
7. **Ending a right is acted on.** When a grant ends or is revoked, the platform computes
   every affected asset, license, deployment and key, stops new sales at once, applies each
   license's `on_end`, and raises an urgent alert with the list. `refinery rights impact`
   shows the same list before anyone revokes.
8. **Where it lives.** Small records in the control table, as today: rights on the grant
   item, plus asset, license, delivery and usage items. Every change is an audit event that
   cannot be updated or deleted, exported daily under Object Lock as ADR 0009 already
   requires. The analytics snapshot ([ADR 0020](0020-analytics-on-athena.md)) gains tables
   for all of them, so "what can we sell" and "what do we owe" are saved queries.

## Options considered

| Option | Why not |
|---|---|
| Keep `uses` as words and add more words | No terms per channel, and no way to say what happens when a right ends |
| Store "sellable: yes" on each dataset and model | Goes stale the day a grant changes. A derived answer cannot disagree with the grants |
| A ledger database (Amazon QLDB) | AWS announced its end of support (ADR 0009). Deny-update items plus Object Lock exports give the same evidence |
| A blockchain or third-party rights registry | No party needs to verify the chain without trusting us yet. An attested export can be added when a buyer asks |
| Billing inside the platform | Invoicing, tax and payment are a billing system's job. The ledger produces the usage and share figures a billing system needs |

## Consequences

- **Cost:** small control-table items. Usage is written per deployment-hour and per request
  batch, not per token, so writes stay in the thousands per month per deployment.
- **Migration:** an existing grant's `training` use becomes `data`, `labeled-data` (both tiers, which is
  what it allows today) and `train` with
  `stop-new`. No existing grant gains a model channel.
- **Limit:** `field_of_use` and `territory` are text. The platform shows them and requires an
  operator's confirmation; it does not interpret them.
- **Limit:** a delivered copy cannot be recalled. `wind-down` on `data`, `labeled-data` or `model-weights`
  ends our deliveries and triggers the license's deletion clause; it does not delete the
  buyer's copy.
- **Tenants:** asset, license and usage items span suppliers when a version is pooled. They
  hold ids, terms and counts, never record text, and are operator-only like the audit trail.
- **Not decided here:** what a grant must say to be enforceable, and revenue share
  accounting rules. Counsel and an accountant decide; the ledger records.

## Revisit when

Counsel's ruling adds terms, a buyer or supplier asks for an independent attestation of the
ledger, or usage volume makes per-request-batch records too coarse or too many.
