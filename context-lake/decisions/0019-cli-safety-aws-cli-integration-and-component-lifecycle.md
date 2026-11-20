# 0019. The CLI manages each component's lifecycle, guards destructive actions, and uses the AWS CLI's credentials

**Status:** proposed · **Date:** 2026-11-20 · **Amends:** [ADR 0002](0002-infrastructure-as-code-terraform.md)

## Decision

1. **Five components, each up and down on its own** through `refinery infra up|down|plan|status`:
   core (data), observability, ingestion, labeling, training; plus `refinery env create|delete`
   for throwaway test stages. Only core holds data.
2. **Destructive actions are classified and guarded** (`docs/dev/CONTRACTS.md` section 13):
   y/N for recoverable actions; typing the stage name for data loss; protected stages refuse
   data loss; wrong-account and running-work guards; dry run; plan first; backup of the control
   table; soft delete of supplier keys (disabled now, deleted after 30 days); deletion
   protection on the control table; an audit line for every destructive action.
3. **AWS CLI integration:** Refinery uses the AWS CLI's profiles and SSO cache, `refinery login`
   wraps `aws sso login`, and `refinery aws -- <args>` runs the AWS CLI against the stage's
   account and region.

## Consequences

Testing can bring the whole platform up and tear it down repeatedly at no idle cost, while a
mistyped command cannot delete data in the wrong account or on a protected stage.
