# 0004. EventBridge, SQS, Step Functions and Lambda, with Fargate for long work

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

A run has stages that take milliseconds (grant check), minutes (de-identifying a shard) and
days (people labeling). It must survive retries, show its state to the operator, and cost
nothing while waiting on people.

## Decision

1. **Intake:** S3 object-created events go to EventBridge, then to an SQS queue with a
   dead-letter queue, then to a starter Lambda that begins one execution per run id.
2. **One Step Functions Standard state machine** for all dataset types. The type and its
   plugin configuration travel in the execution input.
3. **Fan-out with Distributed Map** over record shards for parse and de-identify.
4. **Stages are Lambda functions.** A shard that would exceed Lambda's 15 minute limit or
   10 GB of memory is sent to a Fargate Spot task running the same container image.
5. **Waiting on labeling uses a task token.** The execution pauses and resumes on the
   labeling job's completion event.

## Options considered

| Option | Why not |
|---|---|
| Lambda chained by S3 events alone | No single view of a run, no clean retry or hold state, hard to pause for days |
| Managed Airflow (MWAA) | Bills by the hour for the environment; breaks ADR 0001 |
| AWS Glue jobs | Billed per DPU-hour with a minimum; heavier than needed for per-record text work, and Spark is not required at this size |
| AWS Batch for everything | Fits long jobs, but slower to start and more to configure than Lambda for the common small shard. Remains the option if Fargate limits are hit |
| Step Functions Express for the parent | Five minute maximum; cannot wait on labeling. Express is used only for Distributed Map children |

## Consequences

- **Cost:** Standard workflows bill per state transition, so the design keeps transitions per
  shard low by batching records into shards. Lambda bills per GB-second, Fargate Spot per
  vCPU-second. Nothing bills while a run waits on labelers.
- **Scale:** Distributed Map runs up to thousands of children in parallel; the practical
  limits are Lambda account concurrency and downstream write rates, both raisable.
- **Extensibility:** a new stage is one state and one function. A new dataset type changes
  neither.
- **Trade-off:** two compute paths (Lambda and Fargate) share one image to keep behaviour the
  same, at the price of a larger Lambda image and slower cold starts.

## Revisit when

Shards routinely need Fargate (move the de-identifier to Batch or Fargate only), or
per-transition cost shows up in the cost model at volume.
