# 0022. Four products over one rights chain: clean data, labeled data, model weights, hosted models

**Status:** proposed · **Date:** 2026-11-21 · **Change:** [0004-products-and-rights-ledger](../../openspec/changes/0004-products-and-rights-ledger/proposal.md) · **Issue:** [#10](https://github.com/espin086/refinery/issues/10)
**Supersedes:** the scope statement in [ADR 0008](0008-ephemeral-training-sagemaker-spot.md) ("The brokerage sells data, not models"). ADR 0008's decisions about how training runs stand.

## Context

The platform was planned as a data brokerage. Training existed to prove a dataset was
useful, and the specs forbid inference infrastructure. The owner has widened the business:
the same supplier text can be sold as de-identified data, as labeled data, as the weights of
a model trained on it, or as paid access to that model while we host it. Each can be sold to
several buyers.

These are different promises. A supplier who agrees to its tickets being licensed as a
dataset has not agreed to a model trained on them being sold. A copy of model weights cannot
be taken back once delivered; hosted access can be switched off. The platform has to know
which of these each supplier allowed, for every dataset and model it could sell.

## Decision

1. **The platform sells four products.**

   | Product | What the buyer gets | Channel | Can it be withdrawn later? |
   |---|---|---|---|
   | Clean data | A dataset version at the `clean` tier, by signed download | `data` | No new deliveries; delivered copies are governed by the license |
   | Labeled data | A dataset version at the `model-labeled` or `human-verified` tier | `labeled-data` | Same |
   | Model weights | A trained adapter with its model card and evaluation, by signed download | `model-weights` | No. A delivered copy is permanent |
   | Hosted model | An API to a model we run, billed by the hour or by use | `model-hosted` | Yes. Access ends when the deployment or key is removed |

   Labeled data is its own channel (owner decision, 2026-11-21): labeling is value we add,
   so a supplier grants it, and is paid for it, separately from clean data.
   Training is a fifth, internal channel, `train`: the right to train a model on the records
   at all. It is needed before either model product.
2. **A product is always sold from an asset with a known lineage.** A dataset version or a
   trained model is an asset. Its lineage names every supplier grant behind it, and for a
   model also the base model and its license.
3. **What may be sold is derived, never typed in.** An asset may be sold through a channel
   only if every grant in its lineage allows that channel today
   ([ADR 0023](0023-rights-ledger.md)).
4. **Each product can be sold to many buyers** unless a grant or an earlier license makes it
   exclusive.
5. **Models become first-class.** A trained model is released through a gate before it can be
   sold or hosted, as a dataset version is published through one
   ([ADR 0024](0024-selling-and-hosting-models.md)).
6. **The six rules stay, with two amended.** Rule 3 (the rights gate) now covers every sale,
   delivery and deployment, not only runs. Rule 1 (zero idle cost) gains one bounded
   exception for hosting a buyer has paid for (ADR 0024).

## Options considered

| Option | Why not |
|---|---|
| Stay a data broker and treat models as a paid extra | Leaves model sales with no rights check, which is the largest legal exposure in the business |
| A separate platform for models | The rights question spans both: a model's rights come from the datasets under it. Two systems would each hold half the chain |
| One generic "commercial use" right on a grant | Cannot tell a supplier that allows datasets from one that allows models. Counsel and suppliers will want them separate |
| Sell hosted access only, never weights | Simplest to control, and still allowed per grant. But some buyers need weights, and a grant can permit it |

## Consequences

- **Scope:** the foundation's "no inference infrastructure" requirement is replaced. The
  pipeline up to a published dataset version does not change.
- **Suppliers:** the grant conversation gets longer: five channels, each with its own terms.
  Existing grants gain no model rights; they map to `data`, `labeled-data` and `train` only.
- **Risk:** a model can repeat text it was trained on. De-identification lowers that risk and
  does not remove it, so a model has its own release test.
- **Counsel:** the questions grow. Whether weights are a derivative of the data, what a
  supplier may revoke after weights are delivered, liability for a hosted model's output,
  and whether selling models changes data broker registration are for a lawyer. The platform
  records the answer as grant terms and enforces them.
- **Cost:** nothing here bills while idle. Hosting is covered in ADR 0024.

## Revisit when

Counsel's answers change the channels or their terms, a fifth product appears (for example
evaluation as a service), or buyers ask for full fine-tuned weights where an adapter is
delivered today.
