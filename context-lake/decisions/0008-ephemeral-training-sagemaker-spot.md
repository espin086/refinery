# 0008. Ephemeral training on SageMaker training jobs with managed Spot

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

The brokerage sells data, not models. Training exists to prove a dataset improves a model
(a fine-tune and an evaluation report a buyer can reproduce) and possibly as a paid extra.
Jobs are rare and GPU time is the most expensive thing the platform can leave running by
accident.

## Decision

1. **SageMaker training jobs.** Instances start for the job and stop when it ends, billed
   per second.
2. **Managed Spot by default**, with checkpoints to the artifacts zone so an interrupted job
   resumes. `--on-demand` is an explicit override recorded on the run.
3. **Hard limits on every job:** maximum runtime, maximum wait, and a run deadline.
4. **One stack per run** (`refinery-training-<run>`, the Terraform `training` stack with a
   state key per run) holding the job role and job-scoped policies. A launcher state machine
   in the pipeline stack has the Terraform runner apply it, runs the job, and has the
   runner destroy it ([ADR 0002](0002-infrastructure-as-code-terraform.md)).
5. **A reaper outside the training stack**, scheduled when the run starts, stops any job
   past its deadline and deletes the run's stack even if the launcher or the operator's
   machine died.
6. **Network isolation on**, input limited to one published dataset version, output to the
   artifacts zone. No endpoints, no notebooks.
7. **Training code in `TrainingBackend` adapters**; the first fine-tunes Gemma with QLoRA
   as set out in [ADR 0013](0013-gemma-fine-tuning-on-aws.md).

Honest note on "spun down": a finished SageMaker training job already leaves no compute
behind. The per-run stack and reaper add protection against the failure cases (a stuck job,
a forgotten role with broad access) and keep the same lifecycle if a later backend uses
resources that do bill while idle.

## Options considered

| Option | Why not |
|---|---|
| EC2 Spot GPU instances managed by our own scripts | Cheapest per hour, but we would own drivers, images, interruption handling and shutdown. One forgotten instance erases the saving |
| AWS Batch on EC2 Spot | A good second backend for long multi-node jobs; more setup (compute environments, launch templates) than a single API call |
| EKS with a training operator | Control plane bills by the hour; breaks ADR 0001 |
| Amazon Bedrock model customization | No infrastructure, but limited to its supported base models, and using a customized model can require purchased throughput. Worth an adapter when a buyer wants a Bedrock model |
| Always-on GPU workstation or notebook | Bills while idle |

## Consequences

- **Cost:** instance-seconds only. AWS states managed Spot can cut training cost by up to
  90 percent against on-demand; the real saving depends on instance type and region and is
  recorded per run.
- **Scale:** from one GPU to distributed jobs by changing the job request. The limit is the
  account's Service Quota for Spot training instances, which is often zero in a new account
  and takes a support request to raise. Check before the first run.
- **Extensibility:** a new base model or method is an adapter and a container, not new
  infrastructure.
- **Trade-off:** Spot capacity may be unavailable when wanted; the maximum wait bounds that,
  and `--on-demand` is the fallback. SageMaker instance prices carry a premium over the same
  EC2 instance.

## Revisit when

Training becomes a regular paid service (compare Batch on Spot and savings plans), or a
buyer requires a model family that this path cannot train.
