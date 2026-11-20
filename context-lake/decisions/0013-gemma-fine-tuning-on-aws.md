# 0013. Fine-tuning Gemma on AWS: QLoRA on SageMaker training jobs, weights imported once

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)
**Builds on:** [ADR 0008](0008-ephemeral-training-sagemaker-spot.md) (ephemeral training on SageMaker with managed Spot)

## Context

The owner will train Gemma models. Training exists to prove a dataset version improves a
model: a fine-tune, a held-out evaluation, and a report a buyer can reproduce. Gemma is
Google's open-weights family and is not an AWS first-party model, so AWS offers no managed
"tune Gemma" button to rely on. ADR 0008 already fixes where training runs; this record
fixes how Gemma specifically is trained there.

Facts read from the Hugging Face API on 2026-11-19:

| Fact | Value |
|---|---|
| Current family | Gemma 4: `E2B`, `E4B`, `12B`, `26B-A4B`, `31B`, each with an `-it` instruction-tuned variant |
| `google/gemma-4-E4B-it` | Apache-2.0, not gated, 8.0 billion parameters in the weights file |
| `google/gemma-4-12B-it` | Apache-2.0, not gated, 12.0 billion parameters |
| License page named by the model cards | `https://ai.google.dev/gemma/docs/gemma_4_license` (not yet read; counsel or the owner confirms before a tuned model is shared) |

## Decision

1. **Method: QLoRA.** The base model is loaded in 4-bit and a LoRA adapter is trained with
   Hugging Face `transformers`, `peft` and `trl`. Full fine-tuning is not used.
2. **Default models.** `google/gemma-4-E4B-it` for the proof-of-value run, `gemma-4-E2B-it`
   for smoke tests, `gemma-4-12B-it` when a buyer wants a larger model. The model id and
   revision hash are parameters of `refinery train run`, recorded on the run.
3. **Our own training image.** A container in ECR built from the AWS PyTorch training image
   with pinned `transformers`, `peft`, `trl`, `bitsandbytes` and `datasets`. Gemma 4 needs
   recent library versions, and a pinned image makes a run reproducible.
4. **Weights are imported once, then training is offline.** `refinery model import
   <model-id>@<revision>` runs a short task with outbound network that copies the weights
   into `artifacts/base-models/<model-id>/<revision>/` and records their checksums and
   license. Training jobs read weights from S3 with network isolation on, so the training
   container never has internet access while it holds dataset records.
5. **Instance sizing** (author estimates, to be confirmed by task 7.6):

   | Model | Instance | GPU memory | Why |
   |---|---|---|---|
   | E2B, E4B | `ml.g5.xlarge` or `ml.g5.2xlarge` | 24 GB | 4-bit weights plus activations fit with room |
   | 12B | `ml.g6e.xlarge` | 48 GB | Fits 24 GB only with short sequences; 48 GB is the safe choice |
   | 26B-A4B, 31B | `ml.g6e.2xlarge` or larger | 48 GB and up | 4-bit weights alone are about 20 GB |

   Managed Spot by default, checkpoints every N steps to the artifacts zone.
6. **Input format.** The dataset type's exporter writes `messages` records. The training
   script applies the model's own chat template through the tokenizer, so role names and
   turn markers are never hard-coded.
7. **Defaults:** LoRA rank 16, alpha 32, learning rate 2e-4, 3 epochs, maximum sequence
   length 2,048 tokens. All overridable per run and recorded.
8. **Evaluation in the same run.** The job scores the base model and the tuned adapter on
   the dataset version's held-out split with the task's metric and writes
   `evaluation.json`: both scores, the difference, sample count and seed.
9. **Outputs** to `artifacts/runs/<run>/`: the adapter in safetensors, the evaluation
   report, training metrics, and a model card naming the dataset version, its lineage file
   and the base model revision. Merged full weights are produced only on request.
10. **No hosting.** Serving a tuned Gemma is out of scope; nothing here creates an endpoint.

## Options considered

| Option | Why not |
|---|---|
| SageMaker JumpStart fine-tuning for Gemma | Least code where the model is listed, but listings trail new releases and whether Gemma 4 is offered is unverified. Worth checking in task 7.6; the port allows a JumpStart adapter |
| Vertex AI, Google's own Gemma tuning | The most direct path for Gemma, but it moves dataset records to a second cloud, against the single-account boundary of ADR 0001 |
| Amazon Bedrock model customization | Does not offer Gemma as a tunable base model, as far as known (unverified). Bedrock custom model import concerns serving, which is out of scope |
| Full fine-tuning | Many times the GPU memory and cost for no benefit at proof-of-value size |
| EC2 Spot with our own scripts, or Batch | Lower instance price, but ADR 0008's reasons stand: we would own shutdown and interruption handling |
| Downloading weights inside each training job | Simple, but requires internet access from the container that reads supplier-derived data |

## Consequences

- **Cost:** GPU instance-seconds per run. An E4B adapter on tens of thousands of short
  records is expected to take under two hours on one GPU (author estimate, unverified);
  task 7.6 records the real time and cost. Base weights cost S3 storage only.
- **Scale:** larger models change the instance type, not the design. Multi-GPU jobs are a
  job parameter. The binding limit is the account's Spot quota per instance family, which
  is often zero in a new account.
- **Extensibility:** another open-weights family is another model id and, if needed,
  another pinned image. Another method (full tune, distillation) is another training script
  behind the same `TrainingBackend` port.
- **Reproducibility:** dataset version, base revision, image digest, hyperparameters and
  seed are all recorded, so a buyer can rerun the proof.
- **Risk:** sizing and timing are estimates; `ml.g6e` availability for training in the
  chosen region is unverified. The first smoke run on E2B settles both cheaply.

## Revisit when

Gemma publishes a new generation, a buyer asks for a model family this path cannot train, or
training becomes a paid service with steady volume (compare Batch on Spot and savings plans).
