# Tasks

One pull request for the whole change (`.claude/rules/one-pr-per-spec.md`). Tests named here
are the proof.

## 1. Run on a real account

- [x] 1.1 Handlers read supplier items through the data role (`handlers/_common.tenant_control`).
      Proof: `tests/handlers/test_real_permissions.py`.
- [x] 1.2 Function URL invoke permission in the ingestion stack; AWS provider 6.73 for that
      stack. Proof: `terraform validate`, an upload through the link on AWS.
- [x] 1.3 Upload client reports the HTTP status; the link service logs the AWS error code.
      Proof: `tests/ops/test_intake_upload.py`, `tests/handlers/test_real_permissions.py`.

## 2. Detectors

- [x] 2.1 `ComprehendEntityDetector` and `ner = comprehend+entities`. Proof:
      `tests/aws/test_storage_kms_comprehend.py`.
- [x] 2.2 `refinery.detectors.gliner`: `GlinerDetector`, `CrossCheckedDetector`, bounded input
      pieces. Proof: `tests/test_gliner_detector.py`.
- [x] 2.3 `ner = comprehend+gliner` with `gliner_threshold`, and
      `ner = comprehend+entities+gliner`. Proof: `tests/handlers/test_pipeline_handlers.py`.
- [x] 2.4 `SENSITIVE_ATTRIBUTE` in both dataset policies. Proof: `tests/test_gliner_detector.py`.

## 3. Container image

- [x] 3.1 `infra/images/deidentify/Dockerfile` and `scripts/build_deidentify_image.py`: model
      pinned by revision and SHA-256, loaded offline at build as a check.
- [x] 3.2 Function module accepts an image; ECR repository, `deidentify_image_uri`,
      `deidentify_memory_mb`, `shard_bytes` in the ingestion stack. Destroy:
      `refinery infra down ingestion` (the repository is removed with its images).

## 4. Recall gate

- [x] 4.1 `recall_gate` setting: `record` (default) or `enforce`. Proof:
      `tests/handlers/test_pipeline_handlers.py` (both modes).

## 5. Measurement and documents

- [x] 5.1 `scripts/poc_quality_report.py`: precision, recall and F1 from a run's own files.
      Proof: `tests/test_poc_quality_report.py`.
- [x] 5.2 Reports in `docs/reports/`; runbook 03 section on choosing detectors.
- [x] 5.3 All three PoC files cleaned on AWS with the chosen setting and scored.
