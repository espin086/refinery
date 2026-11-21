# 0016. Outsourcing PII redaction and labeling to outside parties, by tier

**Status:** proposed · **Date:** 2026-11-20 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)
**Amends:** [ADR 0006](0006-labeling-on-aws-services.md), which ruled out a public crowd.

## Context

People are the one stage that cannot be sped up by adding computers. Some labeling needs
judgment (is this support reply correct?), but much of it does not (which of five topics is
this ticket about?). The owner asked how work can be sent to outside parties: an independent
specialist for PII redaction, and outside workforces for labeling, including Amazon
Mechanical Turk for tasks that need little expertise. Every outside party who sees data is a
new place a supplier's information can leak, so the rule has to be clear about who may see
what.

## Decision

### 1. Who may see what: one rule

Raw text is seen only inside the clean room. Outside people see only cleaned text, and the
less a party is bound by contract, the less of it they see.

### 2. Outsourcing PII redaction

| Option | What leaves our control | When to use |
|---|---|---|
| **A. An independent party operates the clean room** (recommended) | Nothing leaves AWS. The `refinery-cleanroom` stack is deployed into the party's own AWS account; raw data arrives there, cleaned data comes back to our clean zone through a write-only role | A supplier or buyer wants a party other than us to do and attest the scrub |
| **B. A vendor team reviews held batches** | Raw records that failed the recall gate, shown in a labeling job to named people under contract | Hard cases detectors miss; only when the supplier's grant allows outside review of raw data, under a data processing agreement |
| **C. Export to a vendor's own platform** | Raw data leaves AWS for the vendor's systems | Not recommended. Only with explicit supplier consent, a contract with deletion and attestation, and its own ADR |

Option A is possible because the clean room was already designed as a separate stack that
can move to another account ([ADR 0015](0015-tenant-isolation.md), layer 2 and 3 keys and
roles go with it).

### 3. Outsourcing labeling: three workforce tiers

SageMaker Ground Truth offers three kinds of workforce for the same labeling job: private,
vendor and public. Refinery maps them to tiers:

| Tier | Workforce | Who | May see | Suited to |
|---|---|---|---|---|
| 1 | Private | The owner and contractors under NDA | Cleaned text, whole records | Judgment tasks, audit samples, anything a supplier restricts |
| 2 | Vendor | A labeling company under contract, through Ground Truth's vendor workforce or Ground Truth Plus | Cleaned text, whole records | Large volumes of judgment tasks |
| 3 | Public | Amazon Mechanical Turk workers | Cleaned short excerpts only, no supplier name, no record ids | Low-expertise tasks: topic, intent, sentiment, yes or no checks |

### 4. When a job may go to Mechanical Turk (tier 3)

All of these must hold, and the router checks them before a job is created:

1. The supplier's grant lists `outsourced-labeling: public`. Without it, tier 3 does not exist for that supplier.
2. The records passed the recall gate, and a second automated scan at a stricter setting
   finds nothing.
3. The task template is marked `expertise: low` and shows excerpts, not whole records. The
   excerpt length is set per dataset type.
4. Nothing on the screen names the supplier, its customers or a record id.
5. Quality controls are on: several workers per item with consensus, gold questions with
   known answers, and a qualification test. The number of workers per item is a dataset
   type setting, with more for the public tier than for tier 1.

Ground Truth asks the requester to confirm that data sent to the public workforce contains
no personal or confidential information (to be confirmed against current AWS terms in task
5.8). Rules 1 to 4 are how Refinery can make that confirmation honestly.

### 5. Routing and records

- Every labeling task template declares `expertise` (low or high) and `exposure` (excerpt or
  whole record). The router picks the cheapest tier the grant and the template allow.
- Every job records its tier and workforce. The quality scorecard reports, per version,
  which tiers labeled it and the agreement in each, so a buyer can see who labeled what.
- One supplier per job still holds in every tier ([ADR 0015](0015-tenant-isolation.md)).
- A labeler's personal-information flag works in every tier and pauses that job's batch.

### 6. In-house or outsourced is a setting, not a code path (owner decision, 2026-11-20)

Every choice above is an option the operator sets, and the system enforces it:

| Setting | Values | Default | Where it is set |
|---|---|---|---|
| Redaction site | `internal` (our account), or a named independent site (an AWS account running the clean room stack, with its operator and attestation) | `internal` | Per supplier |
| Review of held batches | `internal`, or a named vendor team | `internal` | Per supplier |
| Labeling workforce | `auto`, `private`, `vendor`, `public` | `auto` | Per supplier, per dataset type, overridable per run |
| Selection rule for `auto` | `internal-first`, `cheapest`, `fastest` | `internal-first` | Per supplier |

- **The grant is the ceiling.** A setting can only choose among what the supplier's grant
  allows; the system refuses anything else, whatever the operator types.
- **Registries, not code.** Workforces and redaction sites are entries in a registry with
  their exposure rules, price per item, measured speed and agreement history. Adding a vendor
  or an independent site adds an entry, not code.
- **The router uses measured numbers.** With `auto`, it picks the tier by the selection rule
  using each workforce's measured price and speed from earlier jobs, and the task's
  `expertise` and `exposure` limits.
- **Commands.** `refinery sourcing show|set --supplier <id>` for the defaults, and
  `--redaction-site` and `--workforce` on `intake create` and `label run` for one run.
  A change is an audit event and takes effect at the next stage boundary.
- **Comparable results.** Every job reports cost, time and agreement by tier, so in-house
  and outsourced work can be compared on the same scorecard.
- **An independent site is a whole clean room.** Each site runs its own quarantine bucket,
  keys, de-identifier and upload link broker; choosing a site for a supplier makes its intake
  links point at that site's bucket.

## Options considered

| Option | Why not as the default |
|---|---|
| Mechanical Turk for everything | Cheapest and fastest human labor, but an anonymous crowd seeing whole business records breaks most supplier contracts |
| No outside parties at all | Safest, but human throughput is capped by a handful of people, which caps how many suppliers we can take |
| A labeling vendor's own platform instead of Ground Truth's vendor tier | Data leaves AWS, and each vendor brings its own access controls to review |
| Crowd work on raw text with a crowd-side redaction step | Puts personal information in front of the crowd before it is removed |

## Consequences

- **Speed and scale:** low-expertise labels no longer wait for a few people. Tier 3 can label
  in parallel at crowd scale; tiers 1 and 2 keep the judgment work. This lifts the main human
  ceiling in [ADR 0010](0010-throughput-targets-and-scaling.md).
- **Cost:** tier 3 is priced per task plus Mechanical Turk and Ground Truth fees (rates
  unverified, task 1.4). More workers per item raises the per-item cost; cheaper workers
  usually still win on low-expertise tasks.
- **Trust:** suppliers choose, in their grant, which tiers may see their cleaned data, and
  buyers see it in the scorecard. A supplier that says "private only" loses nothing but speed.
- **Risk:** re-identification from excerpts. Excerpts are short, cleaned twice, and stripped
  of names and ids, but a determined worker could still recognize a story. That residual risk
  is why tier 3 needs the supplier's explicit permission.
- **Extensibility:** another workforce (a different vendor, an internal team abroad) is a
  new tier entry with its own exposure rule, behind the same `LabelingBackend` port.

## Revisit when

A supplier asks for a named redaction specialist (deploy option A), crowd agreement on a
task type stays below target (move that task to tier 1 or 2), or a buyer's contract forbids
crowd labels.
