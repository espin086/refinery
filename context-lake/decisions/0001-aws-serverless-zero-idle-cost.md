# 0001. AWS, one account, serverless, zero idle cost as a tested rule

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)

## Context

The brokerage has no revenue yet and its workload is bursty: an export arrives, the platform
works for hours, then waits for days. Any server that runs while waiting is money spent on
nothing. The owner chose AWS for this platform. The owner's other projects use Fly.io, Vercel
and Supabase, and an earlier design for this business was drawn on Google Cloud.

## Decision

1. Refinery runs in one AWS account and one region (`us-west-2`, confirmed by the owner on 2026-11-20, configurable).
2. Every resource is pay-per-request or exits when its work is done.
3. Hourly-billed resources are forbidden in all stacks: NAT gateways, load balancers,
   provisioned database instances, OpenSearch domains, EKS clusters, SageMaker endpoints,
   notebook instances, interface VPC endpoints.
4. The rule is enforced by a test over the Terraform plan, not by review alone.
5. An exception requires a new ADR that states the monthly cost, and an entry in the test's
   exception list citing that ADR. The first is [ADR 0012](0012-observability-and-alerting.md):
   alarms and custom metrics, about USD 11 per month (unverified).

## Options considered

| Option | Why not |
|---|---|
| Containers on always-on hosts (Fly.io, ECS services, EKS) | Bills while idle; EKS adds a control plane fee before any work runs |
| Google Cloud, as in the earlier design | Workable, and comparable on cost. The owner chose AWS; training and labeling services sit in one account there |
| Multi-account from day one (AWS Organizations, separate dev and prod) | Right later. For one operator it adds setup with no isolation benefit yet. Stack names carry a stage so a second account can be added |

## Consequences

- **Cost:** the idle bill is S3 storage, a flat fee per supplier key, and log storage.
- **Scale:** each service scales per request with account quotas as the ceiling. Lambda
  concurrency and Step Functions Distributed Map concurrency are the first limits to raise.
- **Extensibility:** adding work means adding a function or a task definition, not capacity.
- **Cost of the rule itself:** no private networking in version 1, and cold starts on the
  de-identifier. Both are acceptable for batch work.

## Revisit when

A supplier contract requires private networking, steady volume makes reserved capacity
cheaper than per-request pricing, or a second operator needs account-level separation.
