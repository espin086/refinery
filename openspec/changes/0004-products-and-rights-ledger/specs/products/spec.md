# Products

## ADDED Requirements

### Requirement: Four products are sold from assets

The system SHALL sell clean data, labeled data, model weights and hosted model access, each
from an asset (a published dataset version or a released model) with a recorded lineage.

#### Scenario: Dataset version is an asset
- **WHEN** a dataset version is published
- **THEN** an asset record SHALL exist naming its tier and every grant and supplier in its lineage

#### Scenario: Model is an asset
- **WHEN** a model is released
- **THEN** an asset record SHALL exist naming its dataset version, the grants under that
  version, the base model and the base model's license

#### Scenario: Unreleased model
- **WHEN** a license, delivery or deployment is requested for a training run that was not released
- **THEN** it SHALL be refused

### Requirement: A labeled version shows its label quality per label

The system SHALL publish, in the scorecard of every labeled dataset version, the share of
records carrying each label and the measured accuracy for each label on the audit sample.

#### Scenario: Per-label figures
- **WHEN** a `model-labeled` or `human-verified` version is published
- **THEN** its scorecard SHALL list, for each label, its share of records and its accuracy on the audit sample

#### Scenario: Clean version
- **WHEN** a `clean` version is published
- **THEN** its scorecard SHALL carry no label figures

### Requirement: A license names one asset and one channel

The system SHALL record each sale as a license for one buyer, one asset and one channel,
with its term, price terms, exclusivity and the SHA-256 of the signed agreement.

#### Scenario: Same asset, several buyers
- **WHEN** two buyers are licensed the same asset through the same channel and neither license is exclusive
- **THEN** both licenses SHALL be recorded

#### Scenario: Supplier buys its own model
- **WHEN** a supplier is licensed hosted access to a model trained on its own records
- **THEN** the license SHALL be recorded like any other buyer's and linked to that supplier

#### Scenario: Exclusive clash
- **WHEN** a license is requested for an asset and channel that another buyer holds exclusively
- **THEN** it SHALL be refused and name the existing license

#### Scenario: Tier not granted
- **WHEN** a `labeled-data` license is requested for a `human-verified` version and a grant in its lineage allows only the `model-labeled` tier
- **THEN** it SHALL be refused and name the supplier

### Requirement: Nothing is delivered without a license in force

The system SHALL check the license and the rights behind the asset at every delivery.

#### Scenario: License ended
- **WHEN** a buyer whose license has ended asks for download links
- **THEN** no link SHALL be issued

#### Scenario: Delivery recorded
- **WHEN** links are issued for a dataset version or model weights
- **THEN** a delivery record SHALL name the license, the asset, the object count and the expiry
