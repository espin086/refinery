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

### Requirement: A buyer can see a sample before paying

The system SHALL deliver a small fixed sample of a dataset version, with its dataset card
and scorecard, to a prospective buyer without a license, and SHALL treat the sample as a
recorded delivery that needs the same rights as a sale.

#### Scenario: Sample issued
- **WHEN** an operator runs `refinery dataset sample support-tickets@2026.12.1 --buyer B`
- **THEN** time-limited links SHALL be issued for the sample, the dataset card and the scorecard
- **AND** a delivery of kind `sample` SHALL be recorded against that buyer

#### Scenario: Sample is fixed and small
- **WHEN** two buyers are sent a sample of the same version
- **THEN** both SHALL receive the same records, at most 100 and at most 1 percent of the version

#### Scenario: Sample needs the right
- **WHEN** a grant in the version's lineage does not allow the channel the version would be sold under
- **THEN** the sample SHALL be refused

#### Scenario: One sample per buyer
- **WHEN** a buyer who already received a sample of a version asks again
- **THEN** new links SHALL be issued for the same sample and no further records

### Requirement: Every version carries a fixed held-back test set

The system SHALL mark each record of a published version as `train` or `eval`, by a rule
that depends only on the record's id, so that a record never changes side between versions.

#### Scenario: Split is stable
- **WHEN** a record appears in two versions of the same dataset type
- **THEN** it SHALL carry the same split in both

#### Scenario: Split is in the file and the manifest
- **WHEN** a version is published
- **THEN** each line SHALL carry its split, and the manifest SHALL state the record count of each split

#### Scenario: Training respects the split
- **WHEN** a model is trained on a version
- **THEN** it SHALL be trained on `train` records only and evaluated on `eval` records only

### Requirement: A version or model can be delivered into the buyer's own S3 bucket

The system SHALL copy a licensed dataset version or released model into an Amazon S3 bucket
the buyer owns, when the buyer has registered that bucket, and SHALL verify the copy.

#### Scenario: Destination registered
- **WHEN** an operator registers a destination with a bucket, a prefix and the buyer's AWS account id
- **THEN** it SHALL be recorded against the buyer

#### Scenario: Wrong owner
- **WHEN** the bucket is not owned by the registered account
- **THEN** every write SHALL be refused and nothing SHALL be copied

#### Scenario: Verified copy
- **WHEN** `refinery dataset deliver` completes
- **THEN** every object's checksum at the destination SHALL equal the manifest's
- **AND** a delivery record SHALL name the license, the destination and the object count

#### Scenario: No license
- **WHEN** the buyer has no license in force for the asset
- **THEN** nothing SHALL be copied

#### Scenario: Copy role reaches only that delivery
- **WHEN** the copy runs
- **THEN** its credentials SHALL allow reading only that asset and writing only that destination prefix

### Requirement: A license can include later versions

The system SHALL let a license state a date until which the buyer is entitled to later
versions of the same dataset or model.

#### Scenario: Later version within the period
- **WHEN** a new version is published or released before the license's update date
- **THEN** the buyer SHALL be able to receive it under the same license, and a notice SHALL be recorded

#### Scenario: Later version after the period
- **WHEN** a new version appears after the update date
- **THEN** delivery of it under that license SHALL be refused

#### Scenario: Rights still checked
- **WHEN** a later version's lineage no longer allows the channel
- **THEN** it SHALL be refused whatever the license says
