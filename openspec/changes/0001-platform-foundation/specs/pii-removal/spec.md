# PII removal

## ADDED Requirements

### Requirement: Raw text is read by the de-identification stage only

The system SHALL grant read access to the quarantine zone and decrypt access to supplier keys
to the de-identification role alone. Labeling, export and training roles, and the operator's
everyday role, SHALL have no such access. The quarantine zone, supplier keys and
de-identifier SHALL form a clean room stack that can be deployed to a separate account.

#### Scenario: Labeling role reads quarantine
- **WHEN** the labeling role requests an object in the quarantine zone
- **THEN** the request SHALL be denied

#### Scenario: Policy check at plan
- **WHEN** the Terraform plan is produced
- **THEN** a test SHALL fail if any role other than the ingest and de-identification roles
  holds an allow statement on the quarantine bucket or a supplier key

### Requirement: Detected entities are replaced with consistent surrogates

The system SHALL replace each detected entity with a surrogate value derived from a keyed
hash that is stable within a supplier across every dataset type, so that records stay
coherent and linked while the original value cannot be read from the output.

#### Scenario: Same person across sources
- **WHEN** the same person appears in a chat record, an invoice record and a CRM record from
  one supplier
- **THEN** all three SHALL carry the same surrogate name and email

#### Scenario: Same value, two suppliers
- **WHEN** the same email address appears in records from two suppliers
- **THEN** the surrogates SHALL differ

#### Scenario: Business facts survive
- **WHEN** a record contains an amount, a stage or an approval alongside a name
- **THEN** the name SHALL be replaced and the amount, stage and approval SHALL be unchanged

#### Scenario: Placeholder policy
- **WHEN** a dataset type's policy selects typed placeholders
- **THEN** entities SHALL be replaced by placeholders such as `<EMAIL_7f3a>` instead of
  realistic surrogates

#### Scenario: No lookup table
- **WHEN** de-identification completes
- **THEN** no mapping from real values to surrogates SHALL exist outside the clean room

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

### Requirement: Redaction can be run by an independent party without data leaving AWS

The system SHALL allow the clean room stack to be deployed into an independent party's own AWS
account, returning cleaned data to our clean zone through a write-only role, and SHALL send
raw records to outside reviewers only when the supplier's grant allows it.

#### Scenario: Independent clean room
- **WHEN** the clean room is deployed with another party's account id
- **THEN** raw data SHALL be stored and processed only in that account, and our roles SHALL
  have no read access to it

#### Scenario: Outside review of held batches
- **WHEN** a held batch is sent for human review and the grant does not allow outside review of raw data
- **THEN** the review job SHALL use the private workforce only

### Requirement: Detectors are replaceable

The system SHALL call detectors through a `Detector` port so that a detector can be added,
removed or replaced by configuration in the dataset type's policy.

#### Scenario: Add a detector
- **WHEN** a dataset type's policy lists an additional registered detector
- **THEN** the de-identification stage SHALL run it with no infrastructure change
