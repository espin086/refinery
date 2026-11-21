# Proof-of-concept validation

## ADDED Requirements

### Requirement: The platform is proven on a public synthetic dataset before real data

The system SHALL pass an end-to-end run on the chosen public dataset
(`nvidia/Nemotron-PII`, see `context-lake/2026-11-19-poc-dataset-candidates.md`) before any
real supplier data is ingested.

#### Scenario: End-to-end run
- **WHEN** `make poc` runs in a real AWS account
- **THEN** the dataset SHALL be ingested as supplier `poc-synthetic`, de-identified,
  pre-labeled, human-labeled on at least 5,000 records, published as `poc-business-documents@<version>` and
  used for one Gemma training run
- **AND** a PoC report SHALL record every measure below with the run ids

#### Scenario: Real data before the PoC passed
- **WHEN** an ingest is requested for a supplier other than `poc-synthetic` and no passing
  PoC report is recorded for the deployed version
- **THEN** the command SHALL refuse unless `--override-poc-gate` is passed, and the override
  SHALL be written to the audit trail

### Requirement: De-identification is scored against span ground truth

The system SHALL score de-identification on the PoC dataset by comparing detector output to
the dataset's span annotations, which are withheld from the detectors.

#### Scenario: Recall and precision
- **WHEN** the PoC run completes de-identification
- **THEN** the report SHALL state recall and precision per entity type and for all types

#### Scenario: Leak search
- **WHEN** the clean zone is searched for every original span value of the PoC dataset
- **THEN** the number of exact matches SHALL be reported, and the PoC SHALL fail if recall
  for all types is below the configured threshold

#### Scenario: Surrogate consistency
- **WHEN** the same original value occurs in several PoC records
- **THEN** every occurrence SHALL carry the same surrogate

### Requirement: Labels are scored against known answers

The system SHALL score model pre-labels against the dataset's `document_type` field.

#### Scenario: Pre-label accuracy
- **WHEN** pre-labeling completes on the PoC dataset
- **THEN** the report SHALL state accuracy against `document_type` and the share of records
  below the confidence threshold

#### Scenario: Human labels reach their check
- **WHEN** the human labels for the PoC are consolidated
- **THEN** human and model agreement SHALL be recorded and every judgment SHALL appear in
  the label ledger

### Requirement: The PoC produces at least 5,000 human-labeled records

The system SHALL produce at least 5,000 PoC records carrying a human issue-category label,
drawn from a combined support pool (support tickets and customer complaints with PII ground
truth from Nemotron-PII and Gretel, and customer requests with known categories from Bitext),
published at the `human-verified` tier, labeled by two tiers: at least 500 by the private tier as the audit
set, and the rest through the public (Mechanical Turk) tier with several workers per item.

#### Scenario: Count
- **WHEN** the PoC report is written
- **THEN** it SHALL state the number of human-labeled records, and the PoC SHALL fail if it is below 5,000

#### Scenario: Accuracy per tier
- **WHEN** human and model labels on Bitext records are compared with their known categories
- **THEN** the report SHALL state accuracy for the private tier, the public tier and the
  model, and the agreement between them on all sources

#### Scenario: Source mix
- **WHEN** the PoC report is written
- **THEN** it SHALL state how many labeled records came from each source and use case, and
  how many pool records were held or dropped

#### Scenario: Public tier on synthetic data
- **WHEN** PoC records are sent to the public tier
- **THEN** they SHALL be excerpts that passed the recall gate and the second scan, as for any
  supplier that allows the public tier

### Requirement: The training proof shows a measured gain

The system SHALL fine-tune a Gemma model on the published PoC version and SHALL compare it
with the base model on the held-out split.

#### Scenario: Evaluation report
- **WHEN** the PoC training run completes
- **THEN** `evaluation.json` SHALL state base and tuned accuracy on the test split, the
  sample count and the seed

#### Scenario: Nothing left running
- **WHEN** the PoC training run has ended
- **THEN** no training stack, training job, endpoint or notebook SHALL exist for it

### Requirement: The PoC proves tenant isolation

The system SHALL run the PoC dataset as two synthetic suppliers at the same time, with a unique
canary string seeded into every record of each, and SHALL find no canary outside its own tenant.

#### Scenario: Canary leak search
- **WHEN** both PoC suppliers have completed through publish
- **THEN** a search of every zone, manifest, ledger, log, dataset version and delivery manifest
  for each supplier's canary SHALL find it only in that supplier's own areas

### Requirement: Throughput is measured, not assumed

The system SHALL run the pipeline on PoC records resampled to 1 GB of text and record the
measured rate.

#### Scenario: Pilot target
- **WHEN** the 1 GB resampled run completes
- **THEN** the report SHALL state time to clean zone, characters per second per worker and
  workers used, and whether the 15 minute target was met

### Requirement: The PoC is reproducible and cheap to repeat

The system SHALL pin the PoC dataset by revision hash and SHALL report the AWS cost of the run.

#### Scenario: Pinned source
- **WHEN** the PoC downloads the dataset
- **THEN** it SHALL use a recorded revision hash and verify file checksums

#### Scenario: Cost recorded
- **WHEN** the PoC report is written
- **THEN** it SHALL include the cost of the run by cost allocation tag

#### Scenario: Offline test fixture
- **WHEN** the unit test suite runs in CI
- **THEN** it SHALL use a committed fixture of at most 200 PoC records with their
  attribution, and SHALL NOT call the network
