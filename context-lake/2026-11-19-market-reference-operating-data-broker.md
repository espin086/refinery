# Market reference: an operating-data broker's supplier pitch

**Date read:** 2026-11-19 · **Source:** an 11-slide supplier-facing deck from a firm already
in this business, received by the owner by email and marked confidential. The firm, its
partner and its people are removed on purpose. Nothing here is quoted; it is a summary in our
own words. Numbers are the deck's own claims, labeled by it as illustrative, and are not
verified.

## Why this page exists

It shows what a supplier is being promised today by a competitor. Refinery has to be able to
keep each of those promises with evidence, and four of them changed this design.

## The offer in one paragraph

A consulting firm fronts the supplier relationship and a data partner does the processing.
The pitch to a company is: your systems already record how your business operates, AI
developers pay for that because public web text does not contain it, and you can license it
without a customer name or an employee record leaving your control. The supplier answers a
short questionnaire, gets a quote, signs, and is paid after delivery.

## What buyers are said to want

Records of how work gets done, not what people say in public: how a deal moved from first
call to signature, how an invoice was disputed and paid, how a bug was triaged and shipped,
with the reasoning left in.

## Who qualifies as a supplier

| Criterion | Deck's threshold |
|---|---|
| Size | About 30 employees or more |
| History | Years of operating records; longer is worth more |
| Systems | Accounting, email or chat, CRM, code, ticketing or shared drives in use |

Also in scope: bankruptcy and restructuring estates, dormant corporate archives and legacy
systems, and acquired or wound-down business units.

## Six source families

| Family | Typical systems | What the data shows |
|---|---|---|
| Finance and accounting | Accounting package, invoices, payables | How spend is categorized and reconciled |
| Internal communications | Chat, email, meeting notes | How teams raise problems and decide |
| Software development | Code host, tickets, code comments | How engineering builds, reviews and ships |
| Revenue operations | CRM, sales records, pipeline | How leads convert and why deals stall |
| Support and operations | Tickets, call logs, workflows | How customer issues are resolved |
| Knowledge repositories | Shared drives, wikis, design files, specs | How strategy and product knowledge are written down |

## Claimed deal sizes (illustrative, unverified)

| Band | Size | Described as |
|---|---|---|
| Targeted | About USD 100 thousand | Small, focused datasets with narrow uses |
| Scaled | About USD 1 million | Proprietary enterprise datasets with strong structure and rights |
| Strategic | USD 5 million and up | Scarce, differentiated data with broad use |

The deck says value depends on uniqueness, quality, scale, legal rights, usability and buyer
demand. Treat the bands as marketing until a signed deal says otherwise. The owner's earlier
research found reported prices of USD 10 thousand to 100 thousand for one small company's
archive, which fits only the lowest band.

## Their process

1. **Inventory.** The supplier lists its systems. Nothing is shared yet.
2. **Clean room.** Data is copied into one locked, access-controlled workspace and nowhere else.
3. **Anonymize.** An independent specialist, neither the broker nor the buyer, removes or
   replaces every name, email, phone number and account id inside the clean room.
4. **Structure.** What remains is organized, labeled, documented and quality-scored. The
   supplier reviews it before it goes anywhere.
5. **License.** A qualified buyer makes a priced offer. The supplier approves the scope and signs.

The buyer receives one approved, de-identified dataset and may use it only as the contract
states. Scope, permissions, exclusions and permitted uses are agreed in writing before delivery.

## How they de-identify

Replacement with realistic synthetic identities, not blanks. One real person becomes one
synthetic person in every file from that supplier, so a chat message, an invoice and a CRM
record still refer to the same (fictional) contact. Company names are replaced too. Amounts,
approvals, stages and the links between records are kept.

## Speed they promise

| Step | Promise |
|---|---|
| Indicative offer | 1 to 2 business days after a complete intake questionnaire |
| Contract | Targeted within 5 business days |
| Payment | Net 30 after delivery and acceptance |

## What ships with every delivery

A dataset card, a quality scorecard, a source manifest and an audit trail.

## Intake questionnaire

Company and contact, number of employees, years in business, industry, systems in use, and
data volume with languages and geography.

## What this changes in Refinery

| Observation | Design consequence | Where |
|---|---|---|
| Realistic surrogates, one identity across every source | Pseudonymizer emits realistic surrogate names, emails and organizations, keyed per supplier so they match across dataset types | [ADR 0005](decisions/0005-pii-removal-open-source-detectors.md), `pii-removal` spec |
| Independent scrub inside a clean room | Quarantine, supplier keys and the de-identifier form their own `refinery-cleanroom` stack that can run in a separate account and be operated or audited by a third party | [ADR 0005](decisions/0005-pii-removal-open-source-detectors.md), [ADR 0009](decisions/0009-rights-gate-keys-and-audit.md) |
| Supplier reviews the clean file before it moves | A recorded supplier approval is required before publish | `governance` spec |
| Dataset card, quality scorecard, source manifest, audit trail | All four are generated at publish | `dataset-export` spec |
| Six source families, structured and unstructured | Dataset type roadmap; the envelope carries structured fields as well as free text | [ADR 0007](decisions/0007-dataset-type-plugins-and-jsonl.md) |
| Offer in 1 to 2 business days | A profile and a de-identified sample must be ready within hours of upload, which sets the throughput targets | [ADR 0010](decisions/0010-throughput-targets-and-scaling.md), `throughput` spec |
| "Labeled" means organized and documented at dataset scale | Model pre-labels on every record, people verify a sample; publishing does not wait on full human labeling | [ADR 0006](decisions/0006-labeling-on-aws-services.md) |
| Questionnaire fields | Supplier profile fields in the control table | `governance` spec |

## What the deck does not answer

- Whether suppliers' contracts with their software vendors allow licensing exported data for
  training. The owner's earlier research found most vendor terms restrict it.
- Who the independent specialist is, what recall is measured, and who is liable for a miss.
- Whether any deal in the stated bands has closed.
- How consent of employees and customers named in the data is handled before replacement.
