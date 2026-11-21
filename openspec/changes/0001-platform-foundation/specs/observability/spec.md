# Observability

## ADDED Requirements

### Requirement: Telemetry never contains record text

The system SHALL log ids, counts, durations and error classes only, and SHALL NOT write
record content from any zone to logs, metrics or traces.

#### Scenario: Handler logs content
- **WHEN** a handler passes record content to the logger
- **THEN** a test SHALL fail in CI

#### Scenario: Error in de-identification
- **WHEN** a shard fails in the de-identifier
- **THEN** the log line SHALL carry the run id, shard id and error class, and no text from the shard

### Requirement: Every run can be followed from logs alone

The system SHALL emit structured log lines carrying run id, supplier id, dataset type, stage
and shard for every stage transition.

#### Scenario: Where is my run
- **WHEN** an operator runs the saved query for a run id
- **THEN** the result SHALL show each stage's start, end, shard counts and errors in order

### Requirement: Stage metrics have fixed cardinality

The system SHALL publish records, characters, seconds, errors and retries per stage, with
dimensions limited to stage and dataset type.

#### Scenario: New supplier
- **WHEN** a new supplier's first run completes
- **THEN** the number of billed custom metrics SHALL be unchanged

### Requirement: The operator is told when a human is needed

The system SHALL notify the operator through an urgent or a notice channel for each
condition in the alert table of ADR 0012.

#### Scenario: Labeler flags personal information
- **WHEN** a PII flag is recorded at consolidation
- **THEN** an urgent notification SHALL be sent within 5 minutes, naming the run and linking the runbook

#### Scenario: Unexpected quarantine access
- **WHEN** a principal other than the ingest or de-identify role reads the quarantine zone
  or uses a supplier key
- **THEN** an urgent notification SHALL be sent

#### Scenario: Run failure
- **WHEN** a pipeline execution fails or times out
- **THEN** a notice SHALL be sent with the run id and failed stage

#### Scenario: Slow run
- **WHEN** a stage's rate stays below half of plan for 15 minutes
- **THEN** a notice SHALL be sent with the measured and planned rates

#### Scenario: Training overrun
- **WHEN** the reaper stops a job or destroys a training stack at the deadline
- **THEN** an urgent notification SHALL be sent

### Requirement: Every alert has a runbook

The system SHALL link each notification to a runbook page that states what the alert means
and the first action to take.

#### Scenario: Alert without runbook
- **WHEN** an alarm or event rule is defined with no runbook link
- **THEN** a test over the Terraform plan SHALL fail

### Requirement: Observability cost is capped

The system SHALL define no more than 20 alarms and 30 custom metrics unless a later ADR
raises the cap.

#### Scenario: Cap exceeded
- **WHEN** a change raises the planned alarm or custom metric count above the cap
- **THEN** a test over the Terraform plan SHALL fail
