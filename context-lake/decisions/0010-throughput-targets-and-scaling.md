# 0010. Throughput targets and how the pipeline scales to meet them

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

A competitor promises suppliers an indicative offer one to two business days after intake
([market reference](../2026-11-19-market-reference-operating-data-broker.md)). To quote that
fast, a supplier's archive must be profiled and a de-identified sample ready within hours of
upload. Archives are large and arrive all at once: the owner's earlier sizing put 500 million
chat messages at about 100 GB. Serverless services scale, but each has a quota that becomes
the ceiling, and people cannot be scaled the same way.

## Decision

### 1. Three reference workloads with targets

Time is measured from upload complete to all records in the clean zone.

| Workload | Text size | Target | Workers needed at the assumed rate |
|---|---|---|---|
| Pilot | 1 GB | 15 minutes | 60 |
| Supplier archive | 100 GB | 4 hours | 350 |
| Multi-supplier burst | 1 TB | 24 hours | 580 |

A de-identified sample of at least 10,000 records and a profile (record counts, languages,
entity density) is ready within 1 hour for any workload, by processing a random sample of
shards first.

### 2. The sizing formula

```math
T = \frac{B}{r \cdot c} \qquad (1)
```

where `T` is wall-clock seconds, `B` is characters of text, `r` is characters per second per
worker, and `c` is concurrent workers.

| Parameter | Value | Class |
|---|---|---|
| `r`, de-identifier rate per worker | 20,000 characters per second | A: author assumption for a CPU named-entity model, to be replaced by the benchmark in task 4.8 |
| Characters per GB | 1,000,000,000 | D: one byte per character, a lower bound on work for multi-byte text |
| Records per labeler-hour | 80 | A: author assumption, replaced by the first labeling job's measured rate |

Worked example: 100 GB is `1e11` characters. At `r = 20,000` and `c = 500`, `T = 1e11 /
1e7 = 10,000` seconds, about 2.8 hours. If the benchmark shows `r` is half the assumption,
the same target needs twice the workers; the design does not change, only the concurrency
setting and the quota request.

### 3. Scaling levers, in the order they are pulled

1. **Shard size is derived from the measured rate** so one shard finishes in under 5 minutes
   on one worker. At the assumed rate that is 6 MB; the default is 4 MB. Small shards keep
   retries cheap and stay far from Lambda's 15 minute limit.
2. **Concurrency per run** is the Distributed Map `MaxConcurrency`, set from formula (1) and
   capped per supplier so one large archive cannot starve another supplier's run.
3. **Reserved concurrency for the de-identifier** keeps it from taking the whole account's
   Lambda quota away from intake and stage functions.
4. **Fargate Spot takes over** when a run would need more Lambda concurrency than the
   account has: the same image, many shards per task.
5. **Writes are per shard, never per record.** The control table gets one item per shard and
   run. Record lineage lives inside the records. This keeps DynamoDB, KMS and Step Functions
   request volume proportional to shards (25,000 for 100 GB), not to records (hundreds of
   millions).
6. **S3 key layout spreads load** across prefixes by run and shard, and Bucket Keys keep KMS
   calls off the per-object path.
7. **Backpressure at intake.** The SQS queue absorbs bursts; a global cap on running
   executions holds extra runs in the queue.

### 4. Quotas to check before the first real run

Values are from memory and unverified; task 1.4 records the account's actual quotas.

| Quota | Typical default | Why it matters |
|---|---|---|
| Lambda concurrent executions per region | 1,000; new accounts can start far lower | The first ceiling on `c` |
| Step Functions Distributed Map parallel children | 10,000 | Above any target here |
| S3 requests per prefix | 3,500 writes and 5,500 reads per second | Not a limit with per-run prefixes |
| DynamoDB on-demand table | Scales from prior peak; new tables start in the low thousands of writes per second | Not a limit with per-shard writes |
| Fargate Spot vCPUs | Account-specific | Second ceiling on `c` |
| Bedrock batch inference job size and concurrent jobs | Model-specific | Ceiling on pre-label throughput |

### 5. Labeling does not gate throughput

People are the one stage that cannot be fanned out. Under [ADR 0006](0006-labeling-on-aws-services.md)
a model pre-labels every record and people verify low-confidence records plus an audit
sample, and versions can publish at the `clean` or `model-labeled` tier without waiting.
Human hours per version:

```math
H = \frac{(N_{low} + N_{audit}) \cdot a}{p} \qquad (2)
```

where `N_low` is records below the confidence threshold, `N_audit` is the audit sample, `a`
is annotators per record and `p` is records per labeler-hour. For one million records with
5 percent low-confidence, a 2 percent audit and two annotators at 80 per hour,
`H = (50,000 + 20,000) x 2 / 80 = 1,750` hours, against 25,000 if every record went to
people. The confidence threshold is the dial between labeling cost and label quality.

### 6. Throughput is measured, per stage

Every stage emits records, characters and seconds per shard. `refinery status` shows the
rate and the estimated time to finish, and each run's totals are kept so the parameters
above move from class A to class M.

## Options considered

| Option | Why not |
|---|---|
| A Spark cluster (EMR or Glue) for de-identification | Scales well but bills by cluster-hour with start-up time, and per-record model inference gains little from Spark. Revisit above 10 TB per run |
| GPU inference for the named-entity model | Higher rate per worker, but GPU capacity is scarcer than CPU and not available on Lambda. A candidate if the benchmark shows CPU cost per GB is too high |
| One large Fargate task per run | Simple, but a failure restarts hours of work and wall-clock time is bounded by one machine |
| Human labeling of every record | 25,000 labeler-hours per million records; cannot meet any delivery promise |

## Consequences

- **Cost:** total compute is `B / r` worker-seconds whatever the concurrency, so finishing
  faster costs the same. Throughput is a quota question, not a budget question, until Spot
  capacity runs out.
- **Scale:** the first limits are Lambda concurrency and Fargate vCPUs, both raised by
  request. The design holds to about 10 TB per run before a different engine is worth it.
- **Extensibility:** a new dataset type inherits sharding and fan-out. A type with heavier
  per-record work (long documents, code) changes `r`, which changes the shard size
  automatically.
- **Risk:** every number in this record is an assumption until task 4.8 runs. The targets
  are a statement of intent to be confirmed or revised with data.

## Revisit when

The benchmark puts `r` more than four times off the assumption, a supplier archive exceeds
10 TB, or a contract sets a delivery time the targets cannot meet.
