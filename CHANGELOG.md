# Changelog

All notable changes to this project are recorded here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/). A push to `main` whose version is not yet on
PyPI publishes that version (see `docs/RELEASING.md`).

## [Unreleased]

### Documentation
- README rewritten value first: why it matters, what you can do with it, then setup (#46).

- Runbook 00 now covers the Bedrock account-verification hold on new accounts and how to check a quota request's status (#12).

### Added

- Athena analytics: a sixth component, `refinery infra up analytics`, creates a Glue database, an Athena workgroup with a per-query scan limit and twelve saved queries over the label ledger, published datasets and a snapshot of run history. `refinery analytics sync` makes new data queryable, and `refinery analytics query` runs a saved query or one statement and prints the bytes scanned. Nothing bills while no query runs. `refinery deploy` now brings this component up too (#8).

- A second PII scan with Amazon Comprehend entity detection. Set the stage's `ner` to `comprehend+entities` and the cleaning step also replaces organizations, people, locations, dates and identifier-like values that PII detection alone misses (company names, record and employee numbers). It adds a second per-character Comprehend charge, so it is off by default (#25).

- An open model as a second opinion in PII cleaning. With the stage's `ner` set to `comprehend+entities+gliner`, the cleaning step keeps an entity-scan detection only where a GLiNER model also found something, and adds the model's own finds for the types nothing else catches: sensitive attributes (race, religion, political view, sexual orientation), organizations and identifier formats. The cleaning function then runs from a container image that carries the model at a pinned revision and checksum; build it with `scripts/build_deidentify_image.py`, set `deidentify_image_uri`, and use small shards (`shard_bytes`) and a `pipeline_concurrency` that fits the account's Lambda limit. Sensitive attributes are now a replaceable type in both dataset policies. Off by default (#27).

- The recommended PII setting, `ner = comprehend+gliner`: Comprehend PII detection first, then the open model as the second scan, with `gliner_threshold` (default 0.7) deciding how confident the model must be. It needs no second Comprehend charge (#27).

### Changed

- The recall gate records instead of holding. Recall, per-label recall and leaked values are still measured wherever a run has ground truth and are stored on the run, but a run below the bar now proceeds to labeling. Set `recall_gate = enforce` for a stage to restore the hold. Real supplier data has no answer key, so the bar is established on labeled test sets (`docs/reports/2026-11-22-pii-redaction-methodology.md`) (#27).

- PR gates exempt bot authors (Dependabot) from the OpenSpec, CHANGELOG, title and issue gates; the version gate still applies. Dependabot commits now use `build(deps)` / `ci(deps)` prefixes. The Claude review and conformance jobs skip bot PRs and, when `ANTHROPIC_API_KEY` is unset, warn and pass instead of failing (#12).

- Every pull request closes a GitHub issue. PR gate 5 checks GitHub's `closingIssuesReferences`, and a `pr-issue-link` hook stops Claude Code and Codex from opening an unlinked PR. Planning PRs close a `Plan:` sub-issue (#7).

### Fixed

- The pipeline now runs on a real AWS account. Upload links answered HTTP 403 because the link service's function URL lacked the `lambda:InvokeFunction` permission, and every pipeline function was denied the supplier's records because it read them with its own credentials. Functions now read supplier records through the per-supplier data role, as the tenant-isolation design requires. A failed upload reports the HTTP status, and the link service logs the AWS error code. The ingestion stack needs AWS provider 6.73 or later; run `refinery infra up ingestion` to apply (#20).

## [0.1.0] - 2026-09-16

### Added

- Template scaffolding: `src/` layout with pure `core/` and thin `cli/`, architecture tests,
  CI (ruff, mypy, pytest matrix, build smoke, Docker build + Trivy, pip-audit, CodeQL),
  version-gated release to PyPI, Docker Hub and GHCR, PR gates (OpenSpec, CHANGELOG,
  SemVer, Conventional Commits), Claude PR review, the shared Claude/Codex harness under
  `.claude/` and `.agents/`, and a `context-lake/` folder for non-code project context.

[Unreleased]: https://github.com/espin086/template-python-cli/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/espin086/template-python-cli/releases/tag/v0.1.0
