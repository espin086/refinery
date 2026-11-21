# 0007. Dataset types as plugins, canonical record, immutable JSONL versions

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

A broker's catalog grows by kind of data: support tickets first, then chat threads,
documents, code review, call transcripts. If each kind needs its own pipeline, cost and
maintenance grow with the catalog. Buyers, for their part, publish no supplier schema; what
they can all read is JSON Lines.

## Decision

1. **A dataset type is a plugin** under `src/refinery/dataset_types/<type>/` that registers a
   parser, a de-identification policy, a labeling template and an exporter.
2. **One canonical record envelope** for every type: record id, dataset type, schema
   version, supplier id, run id, source reference, content, de-identification summary,
   labels, rights. The pipeline reads the envelope only.
3. **Published versions are immutable.** `datasets/<type>/<version>/` holds zstd-compressed
   JSONL shards, a manifest with a SHA-256 per shard, a datasheet, and a lineage file.
   Calendar versioning (`2026.12.0`). A correction is a new version.
4. **The exporter sets the line layout.** Conversation data exports as a `messages` array of
   role and content, the layout fine-tuning tools already accept.
5. **Manifest fields follow [Croissant](https://github.com/mlcommons/croissant)** so a
   catalog entry can be generated for a buyer or a marketplace without rework.

6. **Every version ships four documents** beside the shards: a dataset card, a quality
   scorecard (measured de-identification recall, label tier, human and model agreement,
   duplicate rate), a source manifest and the audit trail extract for its runs.
7. **Roadmap of types by source family**, each a plugin when a supplier brings it:
   support and operations (first), internal communications, software development, revenue
   operations, finance and accounting, knowledge repositories. Structured sources (invoices,
   CRM rows) put typed fields in `content`; the de-identification policy names which fields
   are identifiers and which are free text.

## Options considered

| Option | Why not |
|---|---|
| A pipeline per dataset type | Infrastructure and cost grow with every type |
| Parquet as the delivery format | Better for analytics and kept as an optional exporter; training tools and buyers ask for JSONL first |
| Hugging Face `datasets` layout as the store | A fine export target, not a system of record with lineage and rights |
| Mutable "latest" datasets | A buyer cannot audit or reproduce training on data that changes |

## Consequences

- **Cost:** shared infrastructure across types; compressed JSONL keeps storage and transfer low.
- **Scale:** shards of a few hundred megabytes parallelize publishing and downloading.
- **Extensibility:** a new type is a folder and its tests. Non-text types fit the envelope by
  putting an object reference in `content`, though each will need its own detector ADR.
- **Trade-off:** the envelope must stay small and stable. Type-specific fields belong in
  `content`, and a change to the envelope is a breaking change needing its own proposal.

## Revisit when

A buyer contract specifies another format, or a dataset type cannot express its record in
the envelope.
