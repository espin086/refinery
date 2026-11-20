# Human labeling

## ADDED Requirements

### Requirement: Labelers receive clean records only

The system SHALL build labeling tasks from the clean zone only, using the dataset type's
labeling template.

#### Scenario: Labeling job input
- **WHEN** a labeling job is started for a run
- **THEN** every object referenced by its input manifest SHALL be in the clean zone

### Requirement: A model pre-labels every record and people verify a slice

The system SHALL pre-label every clean record with a managed model, and SHALL send to
people every record below the confidence threshold plus a random audit sample of the rest.

#### Scenario: Confident pre-label
- **WHEN** a record's pre-label confidence is at or above the threshold and it is not drawn
  for the audit sample
- **THEN** the record SHALL keep its model label and SHALL NOT be sent to a person

#### Scenario: Low confidence
- **WHEN** a record's pre-label confidence is below the threshold
- **THEN** the record SHALL be included in the human verification job with its pre-label shown

#### Scenario: Audit sample
- **WHEN** a verification job is built for a dataset version
- **THEN** it SHALL include a random sample of at least the configured fraction of confident
  records, and human and model agreement on that sample SHALL be recorded

#### Scenario: Provenance of a label
- **WHEN** a record carries a model label
- **THEN** the model id and prompt version SHALL be recorded on the record

### Requirement: Labeling can be outsourced by tier, within the supplier's grant

The system SHALL route each labeling job to the cheapest workforce tier (private, vendor or
public) that both the supplier's grant and the task template allow, and SHALL record the tier
on the job and in the version's scorecard.

#### Scenario: Grant forbids outsourcing
- **WHEN** a supplier's grant lists only the private tier
- **THEN** no job for that supplier SHALL be sent to a vendor or public workforce

#### Scenario: Low-expertise task with public permission
- **WHEN** the grant lists `outsourced-labeling: public`, the template is `expertise: low` with
  excerpt exposure, and the records passed the recall gate and a stricter second scan
- **THEN** the job MAY go to the Mechanical Turk workforce, showing excerpts with no supplier
  name and no record ids, with several workers per item, gold questions and a qualification test

#### Scenario: High-expertise task
- **WHEN** a template is marked `expertise: high`
- **THEN** it SHALL never be sent to the public workforce

#### Scenario: Provenance for the buyer
- **WHEN** a version is published
- **THEN** its scorecard SHALL list the tiers that labeled it and the agreement in each

### Requirement: A labeling job never mixes suppliers

The system SHALL build each labeling input manifest and job from one supplier's records.

#### Scenario: Two suppliers in one run request
- **WHEN** a verification set would contain records from two suppliers
- **THEN** it SHALL be split into one job per supplier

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

### Requirement: Labels are held in an append-only ledger in object storage

The system SHALL write every model and human judgment as one line in an append-only label
ledger in the labeled zone, and SHALL NOT store per-record labels in the control table.

#### Scenario: Judgment recorded
- **WHEN** a model or a person labels a record
- **THEN** a ledger line SHALL record the record id, task, value, source, model id and
  prompt version or pseudonymous annotator id, confidence, job id and timestamp

#### Scenario: Correction
- **WHEN** a label is corrected
- **THEN** a new judgment SHALL be appended and the earlier one SHALL remain

#### Scenario: Control table stays small
- **WHEN** a labeling job covering one million records completes
- **THEN** the control table SHALL have gained items for the job and its run only

#### Scenario: Query without a database
- **WHEN** an operator queries the ledger for agreement by task
- **THEN** the query SHALL run through the catalog table over the ledger files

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
