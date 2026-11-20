# 0006. Human labeling on SageMaker Ground Truth with a private workforce

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

Labels turn cleaned text into training data a buyer pays more for. Labeling is sporadic:
a batch arrives, people work through it, then the tool sits unused. Labelers are also the
last human check for personal information the detectors missed.

## Decision

1. **SageMaker Ground Truth labeling jobs with a private workforce** (people the operator
   invites, signed in through the workforce portal). No public crowd.
2. **Behind a `LabelingBackend` port.** The adapter builds the input manifest from the clean
   zone, starts the job with the dataset type's template, and reads the output manifest.
3. **Custom task templates per dataset type**, each with a mandatory "contains personal
   information" flag.
4. **Two annotators per record by default**, with agreement recorded. The number is a
   dataset type policy value.
5. **The pipeline waits on a task token** and resumes on the job's completion event.

## Options considered

| Option | Why not now |
|---|---|
| Self-hosted Label Studio or Argilla on Fargate | No per-object fee and richer interfaces, but needs a database and a web endpoint. Either it runs all the time (breaks ADR 0001) or it is started per batch with state restored, which is build work. The right move at volume |
| Amazon Mechanical Turk public workforce | Business text, even de-identified, should not go to an anonymous crowd under most supplier contracts |
| A labeling vendor's platform | Possible for scale later; adds a party to every supplier contract. A vendor team can also join the private workforce |
| Model-generated labels only | Cheap, and useful as pre-labels, but buyers pay for human judgment and the PII flag needs a person |

## Consequences

- **Cost:** nothing while no job is open. Ground Truth bills per object labeled (about
  USD 0.08 per object at the first tier, unverified), plus what the labelers are paid.
- **Break-even:** switch to a self-hosted tool when
  `objects per month x per-object fee` exceeds
  `Fargate hours x hourly rate + database cost + maintenance time`. Task 1.4 computes this.
- **Scale:** job size is bounded by people, not by the service.
- **Extensibility:** a new dataset type ships a template; the manifest format is JSON Lines,
  the same as the pipeline's records.
- **Trade-off:** the worker interface is limited to what custom HTML templates allow.

## Revisit when

Monthly labeled objects pass the break-even, labelers need an interface the templates
cannot provide, or a supplier contract restricts who may view even de-identified text.
