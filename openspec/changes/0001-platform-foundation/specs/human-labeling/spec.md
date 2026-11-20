# Human labeling

## ADDED Requirements

### Requirement: Labelers receive clean records only

The system SHALL build labeling tasks from the clean zone only, using the dataset type's
labeling template.

#### Scenario: Labeling job input
- **WHEN** a labeling job is started for a run
- **THEN** every object referenced by its input manifest SHALL be in the clean zone

### Requirement: Waiting for people costs nothing

The system SHALL pause the pipeline while a labeling job is open and resume it from the job's
completion event, with no polling compute.

#### Scenario: Job completes
- **WHEN** the labeling job reports completion
- **THEN** the paused execution SHALL resume and consolidate labels

#### Scenario: Job stalls
- **WHEN** a labeling job passes its configured deadline
- **THEN** the run status SHALL be `labeling-overdue` and the operator SHALL be notified

### Requirement: Labels are joined to records with agreement

The system SHALL write each labeled record to the labeled zone with the label value, the
number of annotators and their agreement.

#### Scenario: Two annotators disagree
- **WHEN** annotators give different labels for a record
- **THEN** the record SHALL carry an agreement score below 1.0 and SHALL be excluded from
  publishing unless the dataset type's policy allows it

### Requirement: A labeler can flag residual PII

The system SHALL give every labeling task a way to flag personal information, and SHALL treat
a flag as a de-identification failure.

#### Scenario: Record flagged
- **WHEN** a labeler flags a record as containing personal information
- **THEN** the record SHALL be removed from the clean and labeled zones and queued for
  quarantine review
- **AND** the flag SHALL be counted in the measured recall for that dataset type

### Requirement: The labeling service is replaceable

The system SHALL reach the labeling service through a `LabelingBackend` port.

#### Scenario: Second backend
- **WHEN** a second backend adapter is registered and selected in configuration
- **THEN** the pipeline SHALL use it with no change to the state machine definition
