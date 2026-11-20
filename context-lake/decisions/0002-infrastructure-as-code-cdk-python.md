# 0002. Infrastructure as code with AWS CDK in Python

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

The platform must be created and destroyed by one command, the training stack must come and
go per run, and rules such as "only the de-identify role reads quarantine" must be testable
before anything is deployed. The repository is Python, built from a Python CLI template with
pytest gates.

## Decision

Infrastructure lives in `infra/` as an AWS CDK application written in Python. The CLI wraps
it: `refinery deploy`, `refinery destroy`, `refinery train run`. Policy tests run in pytest
against `cdk synth` output using CDK assertions.

## Options considered

| Option | Why not |
|---|---|
| Terraform or OpenTofu | Mature and cloud-neutral, but a second language and toolchain, and a state backend to host. Per-run stacks are less natural than CloudFormation stacks |
| AWS SAM | Good for Lambda, thin for SageMaker, Fargate and Step Functions Distributed Map |
| Serverless Framework | Licensing changed for larger organizations in version 4; narrower resource coverage |
| Console and scripts | Not reproducible, not testable, no clean destroy |

## Consequences

- **Cost:** CloudFormation is free for AWS resource types. CDK bootstrap creates one small
  bucket and roles.
- **Scale:** stacks are per concern, so a change to labeling does not redeploy data.
- **Extensibility:** shared constructs (a zone bucket, a stage function) keep new stages to a
  few lines, and the same pytest suite tests application code and infrastructure.
- **Trade-off:** CDK targets AWS only. Cloud portability lives in the ports of `core`, not in
  the infrastructure code. CDK needs Node.js at build time alongside Python.

## Revisit when

A buyer or supplier requires deployment into another cloud, or the team adopts Terraform
across projects.
