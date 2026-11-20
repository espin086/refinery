# Training jobs

## ADDED Requirements

### Requirement: A training run creates its own infrastructure and removes it

The system SHALL create a stack for each training run and SHALL delete it when the run ends,
whether the job succeeded, failed or was stopped.

#### Scenario: Successful run
- **WHEN** `refinery train run --dataset support-tickets@2026.12.0 --base <model>` completes
- **THEN** model artifacts and an evaluation report SHALL be in the artifacts zone
- **AND** the run's stack SHALL no longer exist

#### Scenario: Failed job
- **WHEN** the training job fails
- **THEN** the run's stack SHALL be deleted and the failure reason recorded on the run

#### Scenario: Operator's machine dies mid-run
- **WHEN** the CLI process that started the run exits before the job ends
- **THEN** the reaper SHALL delete the run's stack no later than the run's deadline

### Requirement: Training compute has a hard stop

The system SHALL set a maximum runtime on every training job and SHALL stop any job that
exceeds its deadline.

#### Scenario: Runaway job
- **WHEN** a job is still running at its deadline
- **THEN** the job SHALL be stopped and the run status SHALL be `stopped-deadline`

### Requirement: Training uses interruptible capacity and survives interruption

The system SHALL request managed Spot capacity by default and SHALL checkpoint to the
artifacts zone.

#### Scenario: Spot interruption
- **WHEN** the instance is reclaimed mid-job
- **THEN** the job SHALL resume from the last checkpoint when capacity returns

#### Scenario: On-demand override
- **WHEN** the operator passes `--on-demand`
- **THEN** the job SHALL use on-demand capacity and the run SHALL record that choice

### Requirement: Training reads published dataset versions only

The system SHALL accept only a published dataset version as training input, and the training
container SHALL have no outbound network access.

#### Scenario: Unpublished input
- **WHEN** the `--dataset` value is not a published version
- **THEN** the command SHALL exit non-zero before creating any infrastructure

### Requirement: No inference infrastructure is created

The system SHALL NOT create endpoints, notebook instances or any resource that outlives the run.

#### Scenario: Policy check
- **WHEN** the training stack is synthesized
- **THEN** it SHALL pass the idle-cost policy test
