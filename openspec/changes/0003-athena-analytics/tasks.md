# Tasks

One pull request for the whole change (`.claude/rules/one-pr-per-spec.md`). Tests named here
are the proof. Every task that creates AWS resources names how they are destroyed.

## 0. Plan

- [x] 0.1 Issue [#8](https://github.com/espin086/refinery/issues/8) and this change folder.

## 1. Catalog rules and commands

- [x] 1.1 `core/analytics.py`: partitions from object keys, snapshot rows, version row, query
      price. Proof: `tests/core/test_analytics.py`.
- [x] 1.2 `ops/analytics.py` and `cli/analytics.py`: `sync`, `queries`, `query`. Proof:
      `tests/ops/test_analytics.py`, `tests/cli/test_analytics_commands.py`.

## 2. Infrastructure

- [x] 2.1 `infra/stacks/analytics`: database, tables from `tables.json`, workgroup with the
      scan limit, saved queries, analyst policy and optional role. Wire the component into
      the CLI order. Proof: `tests/infra/test_analytics_stack.py`,
      `tests/infra/test_policies.py`, `terraform validate`. Destroy:
      `refinery infra down analytics`.
- [x] 2.2 Query results expire after 30 days: `expire_prefix_days` in `modules/zone_bucket`,
      set on the artifacts bucket in `core`. Proof:
      `tests/infra/test_analytics_stack.py::test_results_go_to_the_artifacts_zone_and_expire`.
      Destroy: the rule goes with the bucket (`refinery destroy --include-data`).
- [x] 2.3 ADR 0020, C4 container view, CONTRACTS section 22, `infra/README.md`, CHANGELOG.

## 3. First real use (owner, needs an AWS account)

- [ ] 3.1 `refinery infra up core` (adds the expiry rule), then `refinery infra up analytics`
      on the `poc` stage, then `refinery analytics sync` and
      `refinery analytics query --name dataset-lineage` on the PoC data. Proof: the query
      returns one row per published version and supplier run, and the PoC report records
      the bytes scanned. Destroy: `refinery infra down analytics`.
- [ ] 3.2 Replace the unverified Athena rate with the fetched `us-west-2` rate in
      `src/refinery/prices.toml` and ADR 0020.
