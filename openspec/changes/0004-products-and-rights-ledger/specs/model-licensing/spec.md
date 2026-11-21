# Model licensing

## ADDED Requirements

### Requirement: A model is released through a gate

The system SHALL refuse to sell or host a model until it has been released, and SHALL
release it only when its rights, base license, memorization test, evaluation report and
model card all pass and an operator has approved the release.

#### Scenario: Channel not granted
- **WHEN** `refinery model release` runs and no model channel is allowed by the lineage
- **THEN** the release SHALL be refused and name the grant

#### Scenario: Memorization
- **WHEN** the model reproduces training text above the threshold, or its output contains detected personal information
- **THEN** the release SHALL fail and record the measured rate

#### Scenario: We approve the release
- **WHEN** an operator runs `refinery model release` and confirms it
- **THEN** the approval SHALL record who approved, when, and the SHA-256 of the evaluation and test reports

#### Scenario: No supplier approval for models
- **WHEN** a model is released
- **THEN** no supplier approval SHALL be required beyond the supplier's approval of its cleaned data and the rights in its grant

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

### Requirement: Model sales use terms that counsel approved

The system SHALL refuse a `model-weights` or `model-hosted` license unless it names a terms
template that is recorded as approved, with the approver and the SHA-256 of the template.

#### Scenario: No approved template
- **WHEN** no terms template is approved for the channel
- **THEN** every license for that channel SHALL be refused

#### Scenario: Terms on the license
- **WHEN** a model license is recorded
- **THEN** it SHALL carry the template id, the permitted uses, the warranty, the liability limit and the SHA-256 of the signed agreement

#### Scenario: Template withdrawn
- **WHEN** an approved template is withdrawn
- **THEN** new licenses naming it SHALL be refused and existing licenses SHALL be unaffected

### Requirement: A model can be delivered as one merged file when its base allows

The system SHALL offer a released model either as an adapter with a pinned base or as merged
full weights, and SHALL produce the merged form only when the base model's license permits
redistributing derived weights.

#### Scenario: Base forbids it
- **WHEN** the base model is not recorded as allowing redistribution of derived weights
- **THEN** a merged release SHALL be refused

#### Scenario: Merged release
- **WHEN** `refinery model release --merged` succeeds
- **THEN** the merged weights SHALL be in safetensors with checksums, built by a job that exists only for the merge
- **AND** the model card SHALL name the base model, its license and the form delivered

#### Scenario: License names the form
- **WHEN** a buyer licensed for the adapter asks for the merged weights
- **THEN** no link SHALL be issued
