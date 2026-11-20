# Dataset export

## ADDED Requirements

### Requirement: Published versions are immutable JSONL

The system SHALL publish a dataset version as compressed JSON Lines shards under
`datasets/<type>/<version>/` and SHALL never modify a published version.

#### Scenario: Publish
- **WHEN** an operator runs `refinery dataset publish support-tickets --version 2026.12.0`
- **THEN** the version folder SHALL contain the shards, a manifest with a SHA-256 per shard,
  a datasheet and a lineage file

#### Scenario: Version exists
- **WHEN** the version already exists
- **THEN** the command SHALL exit non-zero and write nothing

#### Scenario: Tampering detected
- **WHEN** `refinery dataset verify` runs on a version whose shard was altered
- **THEN** it SHALL exit non-zero and name the shard

### Requirement: Every version ships its diligence documents

The system SHALL write, beside the shards of every version, a dataset card, a quality
scorecard, a source manifest and an audit trail extract.

#### Scenario: Scorecard contents
- **WHEN** a version is published
- **THEN** its quality scorecard SHALL state measured de-identification recall, the label
  tier, human and model agreement on the audit sample, and the duplicate rate

#### Scenario: Tier not met
- **WHEN** a publish requests the `human-verified` tier and audit agreement is below the
  configured level
- **THEN** the command SHALL exit non-zero and name the measured agreement

### Requirement: Versions are delivered by signed download links

The system SHALL deliver a published version to a buyer through time-limited signed download
links for each shard, issued only after checking that the buyer's license covers the version.

#### Scenario: Links made on demand
- **WHEN** a buyer's download tool asks the link broker for a shard
- **THEN** the broker SHALL issue a link for that shard only, valid for minutes

#### Scenario: Share
- **WHEN** an operator runs `refinery dataset share support-tickets@2026.12.0 --buyer <id>`
  and the buyer's license covers that version
- **THEN** a delivery manifest SHALL list every shard with its signed URL, size and SHA-256
- **AND** an audit event SHALL record the buyer, version, shard count and expiry

#### Scenario: No license
- **WHEN** the buyer has no license covering the version
- **THEN** the command SHALL exit non-zero and issue no links

#### Scenario: Expired link
- **WHEN** a link has expired
- **THEN** the download SHALL fail, and `refinery dataset share --refresh` SHALL issue new links and a new audit event

#### Scenario: Downloads are visible
- **WHEN** a buyer downloads a shard
- **THEN** the datasets bucket access log SHALL record the request

### Requirement: A version is single-supplier unless pooling is granted

The system SHALL build a dataset version from one supplier's records unless every
contributing supplier's grant includes the `pooling` use.

#### Scenario: Pooled without grants
- **WHEN** a publish includes records from two suppliers and one grant lacks `pooling`
- **THEN** the command SHALL exit non-zero and name the supplier

#### Scenario: Pooled with grants
- **WHEN** every contributing grant includes `pooling`
- **THEN** the version SHALL be flagged `pooled` in its manifest and scorecard, with its suppliers listed in the lineage file

### Requirement: Each line is a training example in the type's delivery layout

The system SHALL write each line using the dataset type's exporter, so that a buyer can load
the file with a standard JSONL reader and no Refinery code.

#### Scenario: Chat layout
- **WHEN** the `support-tickets` exporter runs
- **THEN** each line SHALL be one JSON object with a `messages` array of role and content pairs

### Requirement: Every shard traces to suppliers and grants

The system SHALL record, for each shard, the supplier ids, grant ids and run ids of the
records in it.

#### Scenario: Lineage lookup
- **WHEN** an auditor asks which grants cover a shard
- **THEN** the lineage file SHALL answer without reading the shard

#### Scenario: Ungranted use
- **WHEN** a publish would include a record whose grant does not cover the requested use
- **THEN** the record SHALL be excluded and counted in the publish report
