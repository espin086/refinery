# 0024. Selling model weights and hosted model access

**Status:** proposed · **Date:** 2026-11-21 · **Change:** [0004-products-and-rights-ledger](../../openspec/changes/0004-products-and-rights-ledger/proposal.md) · **Issue:** [#10](https://github.com/espin086/refinery/issues/10)
**Amends:** [ADR 0001](0001-aws-serverless-zero-idle-cost.md) (one bounded exception to zero idle cost), [ADR 0017](0017-training-on-sagemaker-spot-hosting-on-fireworks.md) (hosting was for evaluation bursts only)

## Context

Two of the four products ([ADR 0022](0022-four-products-one-rights-chain.md)) are models:
weights a buyer downloads, and an API to a model we run for several buyers, billed by the
hour or by use. Today a model is an adapter in the artifacts zone with an evaluation file,
hosting exists only to evaluate it on Fireworks, and hourly-billed resources are forbidden.

## What was read

All read 2026-11-21 unless a different date is given.

| Fact | Source | Status |
|---|---|---|
| Fireworks on-demand H100: USD 8.00 an hour, billed per minute; idle deployments scale to zero after an hour by default; accepts uploaded Gemma LoRA adapters | [research note](../2026-11-20-fireworks-gemini-evaluation-research.md), read 2026-11-20 | verified there |
| Bedrock Custom Model Import: no import fee; billed per active model copy in 5-minute windows; scales to zero after 5 minutes without calls; cold start of tens of seconds | [Bedrock cost guide](https://docs.aws.amazon.com/bedrock/latest/userguide/import-model-calculate-cost.html), [Bedrock pricing](https://aws.amazon.com/bedrock/pricing/) | verified |
| Bedrock Custom Model Import rate: an AWS example gives USD 0.157 a minute for an 8B Llama-type model, about USD 9.42 an hour while active | [AWS blog](https://aws.amazon.com/blogs/machine-learning/deploy-deepseek-r1-distilled-llama-models-with-amazon-bedrock-custom-model-import/) | may be dated |
| Whether Bedrock Custom Model Import accepts Gemma 4 | not found | unverified |
| A SageMaker real-time endpoint can scale to zero only with inference components; starting from zero takes minutes and calls fail meanwhile | [SageMaker guide](https://docs.aws.amazon.com/sagemaker/latest/dg/endpoint-auto-scaling-zero-instances.html) | verified |
| Gemma 4 is Apache-2.0 | `src/refinery/hosting/models.toml` | as recorded in the repo |

## Decision

1. **A model is released through a gate before it is sold or hosted.** `refinery model
   release` passes only when:
   - every grant in the model's lineage allows the channel
     ([ADR 0023](0023-rights-ledger.md)), and the base model's license allows it;
   - a memorization test passes: the model is prompted with the openings of training
     records and its output is scanned by the detector chain and compared with the training
     text, and reproduction above a threshold fails the release;
   - the evaluation report and model card exist;
   - we approve it: an operator signs off the release, and the approval records who, when
     and the SHA-256 of the evaluation and test reports reviewed.
   The supplier does not approve models (owner decision, 2026-11-21). A supplier approves
   its cleaned data once, before publishing, as today. Whether a model may be made and sold
   from that data is settled by the rights in its grant, and the release decision is ours.
   A released model is immutable and has a version, like a dataset version.
2. **Weights are delivered like datasets.** Signed, short-lived links from the link broker,
   only against a `model-weights` license, each delivery in the ledger. The delivered files
   are the adapter, its checksums, the model card and the evaluation, in safetensors only
   (CONTRACTS section 20). Because a copy cannot be recalled, `model-weights` is never
   inferred from another channel.
3. **Hosting has two modes, both behind one `HostingBackend` port.**

   | Mode | The buyer pays for | Runs |
   |---|---|---|
   | `dedicated` | Hours a deployment is reserved for them | Only while a license with an hourly price covers it |
   | `shared` | Their own requests and tokens | On a deployment that scales to zero when nobody calls |
4. **Fireworks hosts the models, for both modes** (owner decision, 2026-11-21: it is the
   cheapest option found and is already built for evaluation). Bedrock Custom Model Import
   is the fallback for a buyer whose contract requires prompts to stay inside AWS, once
   Gemma support is confirmed. A SageMaker endpoint is used only if that buyer's model
   cannot run on Bedrock.
5. **Buyers call our gateway, never the provider.** A Lambda function URL with response
   streaming checks the buyer's key, checks the license and the rights behind the model,
   forwards the call, and counts requests and tokens. Keys are stored hashed, like upload
   tokens. The provider's key never leaves Parameter Store.
5a. **The host is not visible to buyers** (owner decision, 2026-11-21). The only address a
   buyer ever sees is ours, in our AWS account and under our own domain. The gateway:
   - maps our model names to the provider's and back, so no provider model id appears;
   - drops every response header and request id the provider adds, and sets our own;
   - replaces provider error bodies with our own error format;
   - never returns a provider URL, region name or account id.
   Model cards, API documentation, invoices and status messages given to buyers name
   Refinery only. A test sends each kind of response through the gateway and fails if the
   provider's name or any of its identifiers appears.
6. **Zero idle cost gets one exception: paid hosting.** An hourly-billed deployment may exist
   only while a license covers it. Every deployment records its license, its hourly cost
   and a deadline. A reaper removes any deployment with no active license, and an urgent
   alert fires if one runs unlicensed for more than 15 minutes. Deployments are created by
   the CLI at run time; the Terraform stacks still contain nothing that bills by the hour,
   and the plan test still enforces that.
7. **Prompts and outputs are the buyer's.** The gateway logs ids, counts and durations only.
   Nothing a buyer sends is stored or used for training.
7a. **A dedicated license can carry a measured service level.** Monthly availability and a
   response-time target, measured from the buyer's own calls and a five-minute probe through
   the gateway that runs only while the deployment exists. The statement shows the result
   and the credit the license sets. Shared mode makes no response-time promise, because a
   deployment that scales to zero starts cold.
7b. **Buyers see their own usage** through their key on the gateway and through a
   time-limited page from the link broker. There is no portal.
7c. **Model sales need counsel-approved terms.** A weights or hosted license is refused
   unless it names an approved terms template. Weights can also be delivered as one merged
   file when the base model's license permits redistributing derived weights, and into the
   buyer's own S3 bucket.
8. **Ending a right reaches the model.** When a grant behind a hosted model ends, keys stop
   being issued at once and the deployment is removed when each license's `on_end` says.

## Options considered

| Option | Why not, or when |
|---|---|
| Give buyers the Fireworks endpoint and key | No metering per buyer, no way to cut one buyer off, and our key in a buyer's hands |
| API Gateway in front of the model | Works, but a function URL already serves the link broker, streams responses and has no hourly or per-API fee to manage. Revisit if usage plans or a web firewall are needed |
| SageMaker real-time endpoint as the default | Hourly, and starting from zero takes minutes with failed calls. Kept for contracts that require it |
| SageMaker asynchronous inference | Scales to zero, but queued answers do not suit a chat API |
| Always-on shared deployment | Bills with no buyer calling; breaks ADR 0001 with no contract to cover it |
| Deliver merged full weights only | Larger files, and not every base license allows it. The adapter stays the default; a merged file is an option when the base model permits redistribution |
| A synthetic probe on every deployment | On a shared deployment it would wake the GPU and bill for it. Only dedicated deployments are probed; shared ones are measured from real calls |
| A buyer portal | An always-on web application breaks zero idle cost. A usage address on the gateway and a time-limited page give buyers their numbers without one |
| Skip the memorization test because the data is de-identified | Surrogates and missed entities can still be repeated. The test is cheap next to a leak |

## Consequences

- **Cost:** nothing while no buyer is served. A `dedicated` deployment costs about USD 8 an
  hour on Fireworks and must be priced above that. The gateway is Lambda, billed per request.
- **Throughput:** one gateway invocation per request; the first limit is Lambda concurrency,
  then the deployment's own throughput, which the PoC cost report already measures.
- **Risk:** Fireworks processes buyer prompts and holds the adapter, so supplier grants
  need `external-processing`.
- **Risk: hiding the host is a technical fact, not a legal position.** The gateway can keep
  the provider's name out of everything a buyer sees. It cannot settle what a contract or a
  privacy law requires us to tell a buyer who asks where its prompts are processed. Buyers
  that send personal data, and most enterprise security reviews, ask for a list of
  subprocessors, and some laws require one. Counsel decides the wording (for example
  "third-party GPU infrastructure providers") and whether a named list is given under a
  confidentiality agreement. Whether Fireworks' own terms allow reselling its service under
  another name was not read and is unverified.
- **Limit:** response speed and behaviour can still hint at the engine underneath. The
  design hides names and identifiers, not every technical trait.
- **Risk:** Bedrock's Gemma support and current rates are unverified. The first Bedrock
  import is a task, not an assumption.
- **Isolation:** buyers share a model but never each other's keys, usage or prompts. A model
  trained on one supplier is that supplier's unless every grant allows pooling
  ([ADR 0015](0015-tenant-isolation.md)).
- **Operations:** hosting for buyers is a service with an availability promise, which batch
  pipelines never had. The promise is per license, only for dedicated deployments, and
  measured. What number to promise is a business decision after the first measured month.

## Revisit when

A buyer's contract requires prompts to stay inside AWS (use Bedrock for that buyer),
counsel requires the host to be named, another GPU cloud undercuts Fireworks (the vLLM
container moves as it is), a buyer needs a latency
or uptime promise the gateway cannot meet, hosted revenue justifies reserved capacity, or
buyers ask for full weights.
