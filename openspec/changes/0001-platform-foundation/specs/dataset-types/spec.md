# Dataset types

## ADDED Requirements

### Requirement: A dataset type is a plugin

The system SHALL define a dataset type as a plugin that supplies a parser, a
de-identification policy, a labeling template and an exporter, and SHALL run every type
through the same pipeline.

#### Scenario: Add a type
- **WHEN** a plugin folder for a new type is added with its four parts and tests
- **THEN** `refinery ingest --type <new-type>` SHALL work
- **AND** the Terraform plan SHALL show no infrastructure changes

#### Scenario: Incomplete plugin
- **WHEN** a plugin is missing one of the four parts
- **THEN** registration SHALL fail at import with the name of the missing part

### Requirement: Every record uses the canonical envelope

The system SHALL represent every record, whatever its type, in one envelope carrying record
id, dataset type, schema version, supplier id, run id, source reference, content,
de-identification summary, labels and rights.

#### Scenario: Envelope validation
- **WHEN** a parser emits a record missing a lineage field
- **THEN** the parse stage SHALL reject the record and count it on the run

#### Scenario: Schema change
- **WHEN** a plugin changes the shape of `content`
- **THEN** it SHALL raise its `schema_version`, and earlier published versions SHALL stay readable

### Requirement: Reference plugins ship with the platform

The system SHALL include a `business-documents` plugin, used by the proof of concept, and a
`support-tickets` plugin as reference implementations.

#### Scenario: Several source layouts, one type
- **WHEN** support records arrive in three source layouts (Nemotron-PII, Gretel, Bitext)
- **THEN** the `support-tickets` plugin SHALL parse each with its own parser into the same
  envelope, recording the source in the lineage

#### Scenario: Reference fixtures
- **WHEN** the test suite runs
- **THEN** each plugin's parser and exporter SHALL be checked against known-answer fixtures
