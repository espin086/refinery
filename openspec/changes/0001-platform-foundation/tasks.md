# Tasks

Each numbered group is one small PR of one to three tasks. Every task that creates AWS
resources names how they are destroyed. Tests named here are the proof for the task.

## 0. Plan

- [ ] 0.1 Tracking issue and this planning PR merged by the maintainer.
- [x] 0.2 Owner answers the open questions in `design.md`. Answered 2026-11-20; see "Decisions
      made by the owner" there. Three items remain open by design (contract recall figure,
      exact pre-label model, link lifetime for delivery).

## 1. Scaffold and guardrails

- [ ] 1.1 Generate the repository from `template-python-cli` and run
      `python scripts/rename.py refinery`. Proof: `make test` passes, `refinery --version` prints.
- [ ] 1.2 Terraform layout: `infra/bootstrap` (state bucket with native locking, CI deploy
      role), `infra/modules/`, `infra/stacks/data` empty, `make plan` writing plan JSON, and
      `terraform fmt`, `validate` and `tflint` in CI. Proof: `tests/infra/test_plan.py`
      loads the plan JSON. Destroy: `terraform destroy` in `infra/bootstrap` last.
- [ ] 1.3 Idle-cost policy test. Proof: `tests/infra/test_idle_cost_policy.py` fails on a
      template containing a NAT gateway, a load balancer, an RDS instance, an OpenSearch
      domain, an EKS cluster, a SageMaker endpoint or a notebook instance, and passes on the app.
- [ ] 1.4 `context-lake/architecture/cost-model.md`: each rate with its AWS pricing URL and fetch
      date, the computed cost of a 1 GB and a 100 GB reference run, and the account's actual
      quotas for Lambda concurrency, Fargate Spot vCPUs and Bedrock batch. Proof: reviewer
      opens three of the URLs.

## 2. Data zones and governance

- [ ] 2.1 `refinery-cleanroom` stack (quarantine zone) and `refinery-data` stack (the other
      four zones, control table on-demand), all versioned, public access blocked, TLS only,
      with lifecycle rules. Proof: `tests/infra/test_data_stack.py`,
      `tests/infra/test_cleanroom_stack.py` (plans for a second account id).
      Destroy: `refinery destroy --include-data` after emptying buckets; default keeps them.
- [ ] 2.2 `GrantLedger` port, DynamoDB adapter and `refinery grant add|list|revoke`.
      Proof: `tests/core/test_grants.py`, `tests/aws/test_grant_ledger.py` (moto).
- [ ] 2.5 Tenant addressing: the one key-building function with fuzz tests (traversal,
      look-alikes, wrong length). Proof: `tests/core/test_tenant_keys.py`.
- [ ] 2.6 Data role per supplier with session tags: execution roles with no data access, the
      assumable data role, KMS key policies keyed on the tag, DynamoDB leading-key condition,
      audit event on every assumption. Proof: `tests/infra/test_tenant_policies.py` (plan) and
      the IAM policy simulator for two test suppliers.
- [ ] 2.7 Negative functional tests: each stage with supplier A credentials against supplier B
      objects and items must fail. Proof: `tests/aws/test_cross_tenant_denied.py` (marked,
      real account).
- [ ] 2.3 Supplier profile fields and per-supplier KMS key created by `refinery supplier add`, with a key policy that
      lets only the ingest role encrypt and only the de-identify role decrypt.
      Proof: `tests/infra/test_key_policy.py`. Destroy: `refinery supplier remove` schedules key deletion.
- [ ] 2.4 Append-only audit events. Proof: `tests/aws/test_audit.py` shows an update or delete
      of an existing event is denied by the table's IAM policy.

## 3. Ingestion and orchestration

- [ ] 3.1 `refinery ingest`: grant check, multipart upload to quarantine, run record.
      Proof: `tests/cli/test_ingest.py` covers success, no grant and expired grant.
- [ ] 3.2 `refinery-pipeline` stack: EventBridge rule, intake queue with a dead-letter queue,
      starter Lambda, state machine skeleton with the rights-gate state first.
      Proof: `tests/infra/test_pipeline_stack.py`. Destroy: `refinery destroy`.
- [ ] 3.3 `refinery status <run-id>` and run state transitions in the control table.
      Proof: `tests/core/test_run_state.py`.

- [ ] 3.4 Link broker: function URL, hashed one-time tokens, per-supplier scope, multipart part
      links, write-only and key-bound links, identical failure responses, reserved
      concurrency, audit events. Confirm how link lifetime behaves with temporary credentials.
      Proof: `tests/handlers/test_link_broker.py`, `tests/infra/test_broker_stack.py`.
- [ ] 3.5 `refinery intake create|revoke|status` and the browser upload page served by the
      broker: drag and drop, parallel parts, per-part SHA-256, progress, resume after reload,
      CORS rule on the quarantine bucket. Optional stdlib script for very large archives.
      Proof: `tests/cli/test_intake.py`, `tests/e2e/test_upload_page.py` (Playwright against
      the stubbed broker, including a reload mid-upload).
- [ ] 3.6 Hostile-archive limits and integrity check in the parse stage.
      Proof: `tests/core/test_archive_limits.py` (zip bomb, deep nesting, huge entry count).

## 4. Dataset types and PII removal

- [ ] 4.1 Canonical record model and plugin registry in `core`. Proof: `tests/core/test_record.py`,
      `tests/core/test_registry.py`.
- [ ] 4.2 `support-tickets` plugin: parser and exporter with known-answer fixtures.
      Proof: `tests/dataset_types/test_support_tickets.py`.
- [ ] 4.3 `Detector` port and the rules and secrets detectors (email, phone, card, national
      id, URL, API key patterns). Proof: `tests/core/test_detectors_rules.py`.
- [ ] 4.4 Named-entity detector adapter (Presidio with a spaCy model) in a container image.
      Proof: `tests/adapters/test_ner_detector.py` on a fixture set.
- [ ] 4.5 Pseudonymizer: keyed, stable within a supplier across dataset types, realistic
      surrogates by default and typed placeholders by policy, no stored lookup table.
      Proof: `tests/core/test_pseudonymize.py` (same input and key give the same surrogate
      in two dataset types; different supplier keys give different ones; amounts untouched).
- [ ] 4.6 De-identify stage: Distributed Map over shards, Lambda handler, Fargate Spot
      fallback for large shards. Proof: `tests/handlers/test_deid_handler.py`, plan assertion
      that only the de-identify role can read quarantine.
- [ ] 4.7 Recall gate with a seeded check set and the `held` run status.
      Proof: `tests/core/test_recall_gate.py`.

- [ ] 4.8 Throughput benchmark: measure characters per second per worker for the detector
      chain on Lambda and on Fargate with a 1 GB synthetic set, derive the shard size, and
      update ADR 0010's parameters from class A to class M. Proof: benchmark output in the PR.
- [ ] 4.9 Sample-first ordering, per-run and per-supplier concurrency caps, global run cap
      and per-shard metrics shown by `refinery status`. Proof: `tests/core/test_sizing.py`
      (formula and shard size), `tests/handlers/test_fairness.py`.

## 5. Labeling

- [ ] 5.1 `LabelingBackend` port and manifest builder. Proof: `tests/core/test_manifest.py`.
- [ ] 5.2 `refinery-labeling` stack: private workforce, work team, roles. Proof:
      `tests/infra/test_labeling_stack.py` asserts the labeling role has no access to
      quarantine. Destroy: `refinery destroy`.
- [ ] 5.3 Bedrock batch pre-label adapter: job input from the clean zone, label and
      confidence per record, model id and prompt version recorded.
      Proof: `tests/aws/test_bedrock_prelabel.py` (stubbed client).
- [ ] 5.4 Verification set builder: low-confidence records plus the random audit sample.
      Proof: `tests/core/test_verification_set.py`.
- [ ] 5.5 Ground Truth adapter, task-token wait and resume on the job completion event.
      Proof: `tests/aws/test_ground_truth_adapter.py` (stubbed client).
- [ ] 5.6 Consolidation: join labels to records, human and model agreement, PII-flag path
      back to clean room review. Proof: `tests/core/test_consolidate.py`.
- [ ] 5.7 Label ledger: judgment line schema, append-only writer, Parquet copy, Glue table
      for Athena, per-job pointer item. Proof: `tests/core/test_label_ledger.py` (a
      correction appends), `tests/infra/test_labeling_stack.py` (no per-record table writes).

- [ ] 5.8 Workforce tiers: grant fields, template `expertise` and `exposure`, router, vendor
      workforce setup, tier on job and scorecard. Confirm current Ground Truth terms for the
      public workforce. Proof: `tests/core/test_tier_router.py` (grant forbids, high
      expertise never public).
- [ ] 5.9 Mechanical Turk path: excerpt builder, stricter second scan, consensus, gold
      questions, qualification test, PII flag pauses the batch. Proof:
      `tests/core/test_excerpts.py` (no names, no ids), and the PoC's public-tier job of at
      least 4,500 records with agreement reported.
- [ ] 5.10 Independent clean room drill: deploy `refinery-cleanroom` into a second account
      and run the PoC through it. Proof: plan test that our roles cannot read it, and the run id.

- [ ] 5.11 Sourcing settings: workforce and redaction-site registries, `refinery sourcing
      show|set`, per-run `--workforce` and `--redaction-site`, grant ceiling, selection rules,
      per-tier cost and time on the scorecard. Proof: `tests/core/test_sourcing.py`
      (grant ceiling, override, fallback when a grant narrows), `tests/cli/test_sourcing.py`.

## 6. Dataset export

- [ ] 6.0 `refinery review export|approve`: sample package, scorecard, recorded approval.
      Proof: `tests/cli/test_review.py`.
- [ ] 6.3 `refinery dataset share`: license check, delivery manifest, per-shard links issued on
      demand by the link broker, audit events, access logging on the datasets bucket, and a
      buyer download script that verifies checksums. Pooling check in publish. Proof: `tests/cli/test_share.py` (no license, expiry,
      refresh), `tests/infra/test_datasets_logging.py`.
- [ ] 6.1 `refinery dataset publish`: label tiers, shards, checksums, manifest, dataset card,
      quality scorecard, source manifest, audit extract, lineage, refusal to overwrite a
      version or to publish unapproved records. Proof: `tests/core/test_publish.py`.
- [ ] 6.2 `refinery dataset verify <type>@<version>` recomputes checksums.
      Proof: `tests/cli/test_verify.py` detects a modified shard.

## 7. Training

- [ ] 7.1 Service Quotas check for the chosen Spot GPU training instance; request if zero.
      Proof: quota value recorded in the PR.
- [ ] 7.2 `TrainingBackend` port, SageMaker adapter (managed Spot, checkpoints, max runtime,
      network isolation). Proof: `tests/aws/test_sagemaker_adapter.py` asserts the job request.
- [ ] 7.2a Training image in ECR with pinned `transformers`, `peft`, `trl`, `bitsandbytes`;
      `refinery model import` copying Gemma weights at a revision into `artifacts/base-models/`
      with checksums and license. Proof: `tests/cli/test_model_import.py`.
- [ ] 7.2b QLoRA training script: chat template through the tokenizer, checkpoints, base
      against tuned evaluation, adapter and model card outputs.
      Proof: `tests/training/test_train_script.py` on a tiny random-weight model, CPU only.
- [ ] 7.3 Terraform runner (CodeBuild), training launcher state machine and per-run stack. Proof:
      `tests/infra/test_training_stack.py` passes the idle-cost policy. Destroy: the run.
- [ ] 7.4 Reaper: scheduled at run start, deletes the run's stack and stops any job past its
      deadline. Proof: `tests/handlers/test_reaper.py`.
- [ ] 7.5 `refinery train run|status|down` and the evaluation report in `artifacts/`.
      Proof: `tests/cli/test_train.py`.
- [ ] 7.6 Smoke run on `gemma-4-E2B-it` in a real account: confirm instance type, memory,
      time and cost, and whether `ml.g6e` and JumpStart Gemma are available in the region;
      update ADR 0013's sizing table. Proof: job metrics and cost in the PR.

## 8. Observability and alerting

- [ ] 8.1 Logging helper that rejects record content, and the structured fields on every
      line. Proof: `tests/core/test_logging.py`, `tests/handlers/test_no_content_logged.py`.
- [ ] 8.2 Embedded Metric Format stage metrics with fixed dimensions; X-Ray tracing on
      functions and state machines. Proof: `tests/core/test_metrics.py`.
- [ ] 8.3 `refinery-observability` stack: SNS `urgent` and `notice` topics, alarms, event
      rules, dashboard, saved Logs Insights queries. Proof: `tests/infra/test_observability_stack.py`
      asserts every alert in ADR 0012 exists, each has a runbook link, and the alarm and
      metric caps hold. Destroy: `refinery destroy`.
- [ ] 8.4 Runbook pages under `context-lake/runbooks/`, one per alert. Proof: link check in CI.
- [ ] 8.5 Alert drill in a real account: force a failed run, a dead-letter message and a
      PII flag, and confirm each notification arrives. Proof: screenshots or message ids in the PR.

## 9. Proof of concept on a public dataset

- [ ] 9.0 `support-tickets` parsers for the PoC support pool: Nemotron-PII ticket and
      complaint types (909 + 758), Gretel English tickets and chat logs (1,715) and a random
      2,500 Bitext requests, with the issue-category label task. Proof:
      `tests/dataset_types/test_support_sources.py` (counts and lineage per source).
- [ ] 9.1 `business-documents` plugin for `nvidia/Nemotron-PII` (parser, policy, pre-label
      prompt and template, exporter) and a committed 200-record fixture with attribution.
      Proof: `tests/dataset_types/test_business_documents.py`.
- [ ] 9.2 PoC loader: download at a pinned revision, verify checksums, withhold `spans` as
      truth, ingest as supplier `poc-synthetic` with a grant recording CC BY 4.0.
      Proof: `tests/poc/test_loader.py`.
- [ ] 9.3 Scorers: recall and precision per entity type, leak search for original span
      values, surrogate consistency, pre-label accuracy against `document_type`.
      Proof: `tests/poc/test_scorers.py` on the fixture.
- [ ] 9.4 `make poc` and the PoC report; the ingest gate that refuses real suppliers until a
      passing report exists. Proof: `tests/cli/test_poc_gate.py`.
- [ ] 9.6 Two-tenant canary leak test: split the PoC dataset into two synthetic suppliers,
      seed per-supplier canaries, run both at once through publish and delivery manifests.
      Proof: `tests/poc/test_canary_leak.py` on the fixture, and the real-account run in 9.5.
- [ ] 9.5 Run the PoC in a real account, including the 1 GB resampled throughput run, the
      at least 5,000 human-labeled records (500 by the owner, the rest through Mechanical Turk)
      and one Gemma run. Proof: the report in the PR with run
      ids, every measure and the cost by tag.

## 10. Cost controls and first real run

- [ ] 10.1 Cost allocation tags on every stack and an AWS Budgets alarm with a configurable
      monthly limit. Proof: `tests/infra/test_tags_and_budget.py`.
- [ ] 10.2 After 9.5, `refinery destroy` and confirm in the PR that only retained data
      resources remain.
- [ ] 10.3 Security review of roles, bucket policies and the Fargate network path before any
      real supplier data.
