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

### Requirement: Gemma is fine-tuned with adapters from imported weights

The system SHALL fine-tune Gemma models with QLoRA from base weights previously imported
into the artifacts zone, with the model id and revision recorded on the run.

#### Scenario: Weights not imported
- **WHEN** `refinery train run --base google/gemma-4-E4B-it@<revision>` is called and that
  revision is not in the artifacts zone
- **THEN** the command SHALL exit non-zero and name `refinery model import`

#### Scenario: Import
- **WHEN** an operator runs `refinery model import google/gemma-4-E4B-it@<revision>`
- **THEN** the weights, their checksums and the license identifier SHALL be stored under
  `artifacts/base-models/`

#### Scenario: Chat template
- **WHEN** training examples are tokenized
- **THEN** the model's own chat template SHALL be applied through its tokenizer

#### Scenario: Outputs
- **WHEN** a Gemma run completes
- **THEN** the artifacts zone SHALL hold the adapter, `evaluation.json` with base and tuned
  scores on the held-out split, and a model card naming the dataset version and base revision

#### Scenario: Reproducible run
- **WHEN** a run is recorded
- **THEN** it SHALL include the dataset version, base revision, image digest,
  hyperparameters and seed

### Requirement: No inference infrastructure is created

The system SHALL NOT create endpoints, notebook instances or any resource that outlives the run.

#### Scenario: Policy check
- **WHEN** the training stack is planned
- **THEN** it SHALL pass the idle-cost policy test
