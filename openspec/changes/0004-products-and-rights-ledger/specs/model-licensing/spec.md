# Model licensing

## ADDED Requirements

### Requirement: A model is released through a gate

The system SHALL refuse to sell or host a model until it has been released, and SHALL
release it only when its rights, base license, memorization test, evaluation report and
model card all pass.

#### Scenario: Channel not granted
- **WHEN** `refinery model release` runs and no model channel is allowed by the lineage
- **THEN** the release SHALL be refused and name the grant

#### Scenario: Memorization
- **WHEN** the model reproduces training text above the threshold, or its output contains detected personal information
- **THEN** the release SHALL fail and record the measured rate

#### Scenario: Released model is immutable
- **WHEN** a model version has been released
- **THEN** its files SHALL never be modified, and releasing the same version again SHALL be refused

### Requirement: Weights are delivered only under a weights license

The system SHALL deliver model weights by time-limited signed links, only to a buyer holding
a `model-weights` license for that model.

#### Scenario: Hosted license is not a weights license
- **WHEN** a buyer holding only a `model-hosted` license asks for the weights
- **THEN** no link SHALL be issued

#### Scenario: What is delivered
- **WHEN** weights are shared
- **THEN** the delivery SHALL contain the adapter in safetensors, its checksums, the model card and the evaluation report, and nothing from the training data

### Requirement: A model is single-supplier unless pooling is granted

The system SHALL refuse to train or release a model on records from more than one supplier
unless every contributing grant allows pooling.

#### Scenario: Pooled without grants
- **WHEN** a model's dataset version is pooled and one grant lacks pooling
- **THEN** the release SHALL be refused and name the supplier
