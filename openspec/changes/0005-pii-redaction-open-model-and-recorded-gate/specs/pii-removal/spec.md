# PII removal

## MODIFIED Requirements

### Requirement: A batch crosses the boundary only after a measured recall gate

The system SHALL score every batch that carries ground truth against that truth and SHALL
record the measured recall, the leaked values found and the detectors used on the run. The
system SHALL hold a batch below the configured threshold only when the stage's recall gate is
set to enforce. With the gate set to record, which is the default, the measurement SHALL be
stored and the batch SHALL proceed.

#### Scenario: Recall recorded
- **WHEN** a batch with ground truth has been de-identified
- **THEN** the measured recall, the per-label recall, the leak count and the gate mode SHALL be recorded on the run

#### Scenario: Recall below threshold with the gate recording
- **WHEN** measured recall for a batch is below the threshold and the gate is set to record
- **THEN** the batch SHALL proceed
- **AND** the run SHALL record that the bar was not met

#### Scenario: Recall below threshold with the gate enforcing
- **WHEN** measured recall for a batch is below the threshold and the gate is set to enforce
- **THEN** the run status SHALL be `held` with the measured recall recorded

#### Scenario: No ground truth
- **WHEN** a batch carries no ground truth
- **THEN** the batch SHALL proceed and the run SHALL record that no check set was available

## ADDED Requirements

### Requirement: The detectors are chosen per stage

The system SHALL let the operator choose, per stage, which detectors the de-identification
stage runs, and SHALL record the detectors used on every cleaned record.

#### Scenario: Default
- **WHEN** no detector setting is given
- **THEN** the stage SHALL run Amazon Comprehend PII detection and the built-in rules

#### Scenario: Open model as the second scan
- **WHEN** the setting is `comprehend+gliner`
- **THEN** the stage SHALL run Comprehend PII detection and then an open model, and SHALL replace the model's finds at or above the configured confidence

#### Scenario: Model missing
- **WHEN** a setting that needs the open model is chosen and the function does not carry the model
- **THEN** the stage SHALL fail with an error that names the missing model and SHALL NOT clean the shard without it

### Requirement: An open model runs without leaving the account

The system SHALL run the open model inside the de-identification function from a container
image that carries the model at a pinned revision and checksum, and SHALL NOT fetch the model
or send record text to any service outside the account at run time.

#### Scenario: Build pins the model
- **WHEN** the image is built and the model weights do not match the pinned checksum
- **THEN** the build SHALL fail

#### Scenario: Offline at run time
- **WHEN** the function starts
- **THEN** it SHALL load the model from the image with network access to the model hub disabled

### Requirement: Sensitive attributes are replaced

The system SHALL treat race or ethnicity, religious belief, political view and sexual
orientation as a replaceable type in every dataset type's de-identification policy.

#### Scenario: Attribute detected
- **WHEN** a detector reports a sensitive attribute in a record
- **THEN** the cleaned record SHALL NOT contain the original value
