# Analytics

## ADDED Requirements

### Requirement: Datasets, the ledger and run history are queryable together

The system SHALL provide one Athena database per stage in which published dataset records,
label ledger judgments and a snapshot of control state can be joined in a single statement.

#### Scenario: One statement across all three
- **WHEN** the operator runs the saved query `dataset-lineage`
- **THEN** it SHALL read `dataset_records`, `ledger` and `runs` in one statement

#### Scenario: Saved query by name
- **WHEN** the operator runs `refinery analytics query --name pipeline-status`
- **THEN** the saved statement SHALL run in the stage's workgroup and database
- **AND** the output SHALL include the rows, the bytes scanned and an estimated price

### Requirement: Sync makes existing data queryable without reading anything else

The system SHALL register one catalog partition per ledger batch and per published dataset
version, each pointing at that batch's or version's exact prefix, and SHALL be safe to repeat.

#### Scenario: New ledger batch
- **WHEN** a run has pre-labels and one consolidated labeling job and `refinery analytics sync` runs
- **THEN** the `ledger` table SHALL gain one partition for the pre-labels and one for the job

#### Scenario: Second sync adds nothing
- **WHEN** `refinery analytics sync` runs again with no new data
- **THEN** no partition SHALL be added

#### Scenario: Other objects never become partitions
- **WHEN** the labeled zone also holds `final/` records and `gt/` task files for the run
- **THEN** no partition SHALL point at them

### Requirement: The control snapshot leaves out secrets

The system SHALL write the control snapshot without key material, tokens or agreement hashes.

#### Scenario: Supplier secrets are not copied
- **WHEN** the snapshot is written
- **THEN** no row SHALL contain a supplier's encrypted secret, key ARN or profile

#### Scenario: Tokens are not copied
- **WHEN** the control table holds upload or download tokens
- **THEN** no snapshot row SHALL contain a token item

#### Scenario: Rows match catalog columns
- **WHEN** the package writes a snapshot row for a table
- **THEN** its fields SHALL equal that table's columns in `infra/stacks/analytics/tables.json`

### Requirement: Analytics costs nothing between queries and a query's cost is bounded

The system SHALL add no resource that bills while no query runs, and SHALL cancel a query
that would scan more than a configured limit.

#### Scenario: Nothing bills between queries
- **WHEN** the analytics stack is planned
- **THEN** it SHALL contain only catalog, workgroup, saved-query and IAM resources

#### Scenario: Runaway query is cancelled
- **WHEN** a query would scan more than the workgroup's limit
- **THEN** Athena SHALL cancel it, and `refinery analytics query` SHALL report the reason and exit non-zero

#### Scenario: Results older than 30 days are deleted
- **WHEN** a query result has been stored for 30 days
- **THEN** a lifecycle rule SHALL delete it

### Requirement: Analytics never reads raw text

The system SHALL deny the analytics identity the quarantine zone and SHALL NOT grant it the
clean zone or labeled records.

#### Scenario: Quarantine is denied
- **WHEN** the analyst policy is evaluated for any object in the quarantine bucket
- **THEN** an explicit deny SHALL apply

#### Scenario: Clean zone and labeled records are not granted
- **WHEN** the analyst policy's read statements are listed
- **THEN** they SHALL name only published datasets, ledger batches and the control snapshot
