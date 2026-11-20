# Governance

## ADDED Requirements

### Requirement: No run without an active rights grant

The system SHALL check for an active rights grant covering the requested use as the first
step of every ingest, pipeline execution and publish.

#### Scenario: No grant
- **WHEN** a run is requested for a supplier with no grant
- **THEN** the run SHALL stop before reading any data, with status `no-grant`

#### Scenario: Revoked mid-run
- **WHEN** a grant is revoked while a run is waiting on labeling
- **THEN** the run SHALL stop at its next stage boundary and publish nothing

#### Scenario: Grant names outside parties
- **WHEN** a grant is recorded
- **THEN** it SHALL state which labeling tiers (private, vendor, public) and which outside
  redaction parties may see the supplier's data, defaulting to private only

#### Scenario: Grant recorded
- **WHEN** an operator runs `refinery grant add`
- **THEN** the grant SHALL record supplier, permitted uses, start and end dates, and the
  SHA-256 of the signed agreement

### Requirement: The supplier approves what leaves

The system SHALL require a recorded supplier approval of the clean output before any version
containing that supplier's records is published.

#### Scenario: No approval
- **WHEN** a publish would include records from a run with no supplier approval
- **THEN** those records SHALL be excluded and counted in the publish report

#### Scenario: Approval recorded
- **WHEN** an operator runs `refinery review approve --run <run-id>`
- **THEN** the approval SHALL record who approved, when, and the SHA-256 of the sample and
  scorecard that were reviewed

### Requirement: A supplier has a profile

The system SHALL store, for each supplier, employees, years in business, industry, systems
in use, expected volume, languages and geography.

#### Scenario: Language drives detection
- **WHEN** a supplier's profile lists a language with no registered detector
- **THEN** `refinery ingest` SHALL refuse the run and name the language

### Requirement: Everything that ran is on record

The system SHALL append an audit event for every grant change, ingest, stage transition,
recall measurement, labeling job, publish, training run and deletion, and SHALL prevent
changes to existing events.

#### Scenario: Tamper attempt
- **WHEN** any pipeline role tries to update or delete an audit event
- **THEN** the request SHALL be denied

### Requirement: A supplier's data can be removed

The system SHALL support removing a supplier: raw data becomes unreadable, derived records
are deleted from the clean and labeled zones, and affected published versions are listed.

#### Scenario: Models trained on the supplier
- **WHEN** a supplier is removed
- **THEN** the command SHALL also list every training run and model whose model card names that supplier

#### Scenario: Supplier removal
- **WHEN** an operator runs `refinery supplier remove acme`
- **THEN** the supplier's KMS key SHALL be scheduled for deletion
- **AND** records with `supplier_id` `acme` SHALL be deleted from the clean and labeled zones
- **AND** the command SHALL list every published version containing `acme` records
