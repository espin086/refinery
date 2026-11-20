# Tasks

Each numbered group is one small PR of one to three tasks. Every task that creates AWS
resources names how they are destroyed. Tests named here are the proof for the task.

## 0. Plan

- [ ] 0.1 Tracking issue and this planning PR merged by the maintainer.
- [ ] 0.2 Owner answers the open questions in `design.md` (region, base model, recall
      threshold, first dataset type, pre-label model, clean room operator, workforce,
      delivery target).

## 1. Scaffold and guardrails

- [ ] 1.1 Generate the repository from `template-python-cli` and run
      `python scripts/rename.py refinery`. Proof: `make test` passes, `refinery --version` prints.
- [ ] 1.2 Add `infra/` as a CDK Python app with an empty `refinery-data` stack and a
      `make synth` target. Proof: `tests/infra/test_synth.py` asserts the app synthesizes.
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
      `tests/infra/test_cleanroom_stack.py` (synthesizes for a second account id).
      Destroy: `refinery destroy --include-data` after emptying buckets; default keeps them.
- [ ] 2.2 `GrantLedger` port, DynamoDB adapter and `refinery grant add|list|revoke`.
      Proof: `tests/core/test_grants.py`, `tests/aws/test_grant_ledger.py` (moto).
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
      fallback for large shards. Proof: `tests/handlers/test_deid_handler.py`, synth assertion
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

## 6. Dataset export

- [ ] 6.0 `refinery review export|approve`: sample package, scorecard, recorded approval.
      Proof: `tests/cli/test_review.py`.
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
- [ ] 7.3 Training launcher state machine and per-run stack. Proof:
      `tests/infra/test_training_stack.py` passes the idle-cost policy. Destroy: the run.
- [ ] 7.4 Reaper: scheduled at run start, deletes the run's stack and stops any job past its
      deadline. Proof: `tests/handlers/test_reaper.py`.
- [ ] 7.5 `refinery train run|status|down` and the evaluation report in `artifacts/`.
      Proof: `tests/cli/test_train.py`.

## 8. Cost controls and first real run

- [ ] 8.1 Cost allocation tags on every stack and an AWS Budgets alarm with a configurable
      monthly limit. Proof: `tests/infra/test_tags_and_budget.py`.
- [ ] 8.2 End-to-end run on synthetic tickets in a real account (marked test, not in CI).
      Proof: run id, published version, measured time against the 1 GB target and the Cost
      Explorer total for the run in the PR.
- [ ] 8.3 After 8.2, `refinery destroy` and confirm in the PR that only retained data
      resources remain.
- [ ] 8.4 Security review of roles, bucket policies and the Fargate network path before any
      real supplier data.
