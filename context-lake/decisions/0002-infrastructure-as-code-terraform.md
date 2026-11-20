# 0002. Infrastructure as code with Terraform

**Status:** proposed · **Date:** 2026-11-19 · **Change:** [0001-platform-foundation](../../openspec/changes/0001-platform-foundation/proposal.md)
**Replaces** the earlier draft of this record, which proposed AWS CDK. The owner chose Terraform.

## Context

The platform must be created and destroyed by one command, training infrastructure must come
and go per run, and rules such as "only the de-identify role reads quarantine" must be
testable before anything is deployed. The clean room may move to a second AWS account, and a
buyer may one day want delivery in another cloud.

## Decision

1. **Terraform** (version 1.10 or later, AWS provider pinned) under `infra/`.
2. **Layout.** Reusable modules in `infra/modules/` (`zone_bucket`, `stage_function`,
   `supplier_key`, `alarm`). One root module per stack in `infra/stacks/`: `cleanroom`,
   `data`, `pipeline`, `labeling`, `observability`, `training`. In these documents a
   "stack" means a root module with its own state file.
3. **State** in an S3 bucket with versioning, encryption and S3-native state locking
   (`use_lockfile`), one state key per stack and one per training run. No DynamoDB lock table.
4. **The CLI wraps Terraform:** `refinery deploy`, `refinery destroy`, `refinery train run`
   call `terraform apply` and `terraform destroy` on the right stacks in dependency order.
5. **Policy tests read the plan.** CI runs `terraform plan -out` and
   `terraform show -json`; pytest asserts on the plan JSON (idle-cost policy, who may read
   quarantine, tags). `terraform validate`, `terraform fmt -check` and `tflint` run first.
6. **A Terraform runner inside AWS** (a CodeBuild project, billed per build minute, nothing
   while idle) applies and destroys the per-run `training` stack, so the launcher and the
   reaper can remove training infrastructure without the operator's machine.
7. **Function code is built outside Terraform.** Container images are built and pushed to
   ECR by `make images`; Terraform references image digests.
8. **Bootstrap** is one small stack (`infra/bootstrap`) that creates the state bucket and the
   CI deploy role with OIDC, applied once with local state and then migrated.

## Options considered

| Option | Why not |
|---|---|
| AWS CDK in Python | One language with the application and strong constructs, but AWS-only, CloudFormation underneath, and not the owner's choice |
| OpenTofu | Compatible with this layout and openly licensed. A drop-in alternative if Terraform's license becomes a concern; nothing here depends on Terraform-only features except to confirm state locking support |
| AWS SAM or Serverless Framework | Thin outside Lambda; weak for SageMaker, Fargate and cross-account work |
| Terragrunt on top | Helps with many environments; one account and six stacks do not need it yet |
| Console and scripts | Not reproducible, not testable, no clean destroy |

## Consequences

- **Cost:** Terraform itself is free. State is a few kilobytes in S3. CodeBuild bills only
  for the minutes a training stack is applied or destroyed.
- **Scale:** separate state per stack keeps plans fast and limits the blast radius of a bad
  apply. The clean room stack takes an account id variable, so moving it is a variable change.
- **Extensibility:** a new stage is one `stage_function` module call. A second cloud for
  delivery can be added with another provider in its own stack.
- **Trade-offs:** two languages (HCL and Python); state must be protected because it can
  hold resource identifiers; ordering between stacks is handled by the CLI, not by the tool.
  Step Functions definitions are JSON templates in the repo, less pleasant to write than
  code, but reviewable.

## Revisit when

The number of environments grows past three (consider Terragrunt or workspaces per
environment), or the team prefers OpenTofu.
