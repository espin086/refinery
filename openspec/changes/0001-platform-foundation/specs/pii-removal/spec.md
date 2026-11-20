# PII removal

## ADDED Requirements

### Requirement: Raw text is read by the de-identification stage only

The system SHALL grant read access to the quarantine zone and decrypt access to supplier keys
to the de-identification role alone. Labeling, export and training roles SHALL have no such
access.

#### Scenario: Labeling role reads quarantine
- **WHEN** the labeling role requests an object in the quarantine zone
- **THEN** the request SHALL be denied

#### Scenario: Policy check at synth
- **WHEN** the infrastructure is synthesized
- **THEN** a test SHALL fail if any role other than the ingest and de-identification roles
  holds an allow statement on the quarantine bucket or a supplier key

### Requirement: Detected entities are replaced with stable typed pseudonyms

The system SHALL replace each detected entity with a typed placeholder derived from a keyed
hash that is stable within a supplier, so that conversations stay coherent while the original
value cannot be read from the output.

#### Scenario: Same person twice
- **WHEN** the same email address appears in two records from one supplier
- **THEN** both SHALL be replaced by the same placeholder, such as `<EMAIL_7f3a>`

#### Scenario: Same value, two suppliers
- **WHEN** the same email address appears in records from two suppliers
- **THEN** the placeholders SHALL differ

#### Scenario: Secrets
- **WHEN** a record contains a string matching an API key or credential pattern
- **THEN** the string SHALL be removed, not pseudonymized

### Requirement: A batch crosses the boundary only after a measured recall gate

The system SHALL score every batch against a labeled check set for its dataset type and SHALL
write to the clean zone only when measured recall meets the configured threshold.

#### Scenario: Recall below threshold
- **WHEN** measured recall for a batch is below the threshold
- **THEN** nothing from the batch SHALL be written to the clean zone
- **AND** the run status SHALL be `held` with the measured recall recorded

#### Scenario: Recall recorded
- **WHEN** a batch passes the gate
- **THEN** the measured recall, check set version and detector versions SHALL be recorded on the run

### Requirement: Detectors are replaceable

The system SHALL call detectors through a `Detector` port so that a detector can be added,
removed or replaced by configuration in the dataset type's policy.

#### Scenario: Add a detector
- **WHEN** a dataset type's policy lists an additional registered detector
- **THEN** the de-identification stage SHALL run it with no infrastructure change
