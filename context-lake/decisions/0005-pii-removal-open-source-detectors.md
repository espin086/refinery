# 0005. PII removal with open-source detectors in our own compute

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

PII removal is the product. A supplier signs only if personal information provably stays
behind, and a buyer pays only for data it can use without that liability. It is also the
stage that touches every character, so its unit price sets the platform's cost per gigabyte.

## Decision

1. **Detector chain behind a `Detector` port**, configured per dataset type:
   rules (email, phone, payment card, national id, URL, address patterns), a secrets scanner
   (API keys, tokens, credentials), then a named-entity model through
   [Microsoft Presidio](https://github.com/microsoft/presidio) with a spaCy model.
2. **Runs in our own compute** (container Lambda, Fargate Spot for large shards). Raw text is
   not sent to a per-character managed API by default.
3. **Replacement with consistent surrogates, not deletion.** A name, email, phone number,
   account id or organization becomes a realistic synthetic value chosen deterministically
   from an HMAC keyed per supplier. One real person is one synthetic person in every record
   and every dataset type from that supplier, so a chat message, an invoice and a CRM record
   still refer to the same fictional contact, and differ across suppliers. Amounts, stages
   and the links between records are kept. A dataset type's policy can choose typed
   placeholders (`<EMAIL_7f3a>`) instead. Secrets are removed outright. No lookup table from
   real to synthetic values is stored.
4. **Measured recall gate.** Each batch is scored on a labeled check set for its dataset
   type. Below threshold, nothing leaves quarantine. Labeler PII flags from ADR 0006 feed
   the same measurement.
5. **The clean room is its own stack.** Quarantine, supplier keys and the de-identifier
   live in `refinery-cleanroom`, which can be deployed to a separate AWS account. The
   operator's everyday role cannot read it. This lets an independent party operate or audit
   de-identification, which is what suppliers are promised elsewhere in this market
   ([market reference](../2026-11-19-market-reference-operating-data-broker.md)).
6. **Managed detectors are optional adapters** for a second opinion on a sample: Amazon
   Comprehend PII detection and Amazon Macie on the clean zone.

## Options considered

| Option | Why not as the default |
|---|---|
| Amazon Comprehend `DetectPiiEntities` on every record | Billed per 100 characters. At the first pricing tier (about USD 0.0001 per unit, unverified) 1 GB of text is about USD 1,000 and 100 GB about USD 100,000 before volume discounts. Kept as a sampled audit adapter |
| Amazon Macie on every object | Billed per GB inspected (about USD 1 per GB, unverified) and built for discovery in buckets, not for replacing spans inside records. Kept as an independent check on the clean zone |
| An LLM pass over every record (Amazon Bedrock) | Highest recall on unusual formats, but per-token cost on every character and a third party in the raw-text path. Candidate adapter for held batches only |
| Rules only | Cheap and exact for structured identifiers; misses names, organizations and locations |

## Consequences

- **Cost:** compute time only. The cost per gigabyte is set by model speed on CPU and is
  measured in task 1.4 on the reference run, not assumed.
- **Scale:** shards are independent and idempotent, so throughput is concurrency.
- **Extensibility:** a dataset type picks its detectors and entity types in its policy. A
  new detector (a language, a domain model, a customer-specific term list) is an adapter.
- **Risk:** open-source recall on business text is unknown until measured, and no detector
  reaches 100 percent. The gate, the labeler flag and the sampled managed audit are three
  separate checks for that reason. Contracts should state measured recall, not "PII-free".
- **Default gate:** 99 percent recall for the proof of concept, set by the owner on 2026-11-20.
  It is a working gate on synthetic data. The figure for a contract is set after a
  measurement on real data.
- **Risk of realistic surrogates:** a reader cannot tell a replaced name from a missed one,
  and a synthetic name can coincide with a real person. The manifest states the method and
  entity counts, surrogate emails use reserved example domains, and the audit sample is
  checked against the detectors' span log, which stays in the clean room.
- **Trade-off:** we own the model image, its updates and its evaluation.

## Revisit when

Measured recall misses the contract threshold (add a transformer model or the LLM adapter
for held batches), a supplier demands a named managed service, or non-English text arrives.
