# Rights ledger

## ADDED Requirements

### Requirement: A grant states a right per channel

The system SHALL record, on each grant, a right for each of the channels `data`, `labeled-data`,
`train`, `model-weights` and `model-hosted` that the supplier allows, with its dates, tiers,
exclusivity, denied buyers, end-of-right rule and revenue share.

#### Scenario: Channel not listed
- **WHEN** a grant lists `data` and `train` only
- **THEN** every `model-weights` and `model-hosted` check on that supplier's records SHALL be refused

#### Scenario: Labeled data is its own right
- **WHEN** a grant lists `data` and not `labeled-data`
- **THEN** a `clean` version of that supplier's records SHALL be sellable and a `model-labeled` or `human-verified` version SHALL be refused

#### Scenario: Labeled data has its own share
- **WHEN** a grant states different revenue shares for `data` and `labeled-data`
- **THEN** revenue from a labeled version SHALL be shared at the `labeled-data` rate

#### Scenario: Existing grant
- **WHEN** a grant recorded before this change has the use `training`
- **THEN** it SHALL be read as `data`, `labeled-data` and `train` with `stop-new`, and as no model channel

#### Scenario: Agreement on record
- **WHEN** a grant is added or its rights change
- **THEN** the SHA-256 of the signed agreement SHALL be recorded with the change

### Requirement: What may be sold is derived from lineage

The system SHALL compute, for any asset and channel, whether it may be sold from every grant
in the asset's lineage, and SHALL name the grant that causes a refusal.

#### Scenario: One supplier refuses
- **WHEN** a pooled version has two suppliers and one grant does not allow `model-weights`
- **THEN** `refinery rights check` for a model trained on that version SHALL refuse `model-weights` and name that supplier

#### Scenario: Earliest end wins
- **WHEN** two grants in a lineage allow a channel until different dates
- **THEN** the effective right SHALL end on the earlier date

#### Scenario: Denied buyer
- **WHEN** any grant in the lineage denies a buyer
- **THEN** a license for that buyer SHALL be refused

#### Scenario: Base model license
- **WHEN** the base model's license does not permit redistribution
- **THEN** `model-weights` SHALL be refused for every model built on it

#### Scenario: Checked wherever something leaves
- **WHEN** a publish, training start, model release, license, delivery, deployment or hosted key is requested
- **THEN** the effective right for its channel SHALL be checked first

### Requirement: Ending a right stops what depends on it

The system SHALL, when a grant is revoked or a channel right ends, stop new sales of every
affected asset at once and apply the end-of-right rule to existing licenses.

#### Scenario: Impact shown before revoking
- **WHEN** an operator runs `refinery rights impact --grant <id>`
- **THEN** it SHALL list every asset, license, deployment and hosted key that depends on the grant

#### Scenario: Stop new
- **WHEN** a right with `stop-new` ends
- **THEN** new licenses and deliveries SHALL be refused and existing licenses SHALL keep their term

#### Scenario: Wind down
- **WHEN** a `model-hosted` right with `wind-down:30` ends
- **THEN** affected licenses SHALL end within 30 days, after which their keys SHALL be revoked

#### Scenario: Hosted buyer is given notice
- **WHEN** a wind-down starts for a license on a hosted model
- **THEN** the buyer's notice, with the end date, SHALL be recorded against that license

#### Scenario: Operator is told
- **WHEN** a right ends while a license, deployment or key depends on it
- **THEN** an urgent alert SHALL list them

### Requirement: The ledger accounts for every sale

The system SHALL keep grants, assets, licenses, deliveries and hosted usage as records whose
history cannot be changed, and SHALL compute revenue per license and the share owed to each
supplier.

#### Scenario: Tamper attempt
- **WHEN** any role tries to update or delete a rights event
- **THEN** the request SHALL be denied

#### Scenario: Statement
- **WHEN** an operator runs `refinery ledger statement --month 2026-12`
- **THEN** it SHALL list revenue per license and, for each supplier, the share owed under its grants

#### Scenario: Pooled share
- **WHEN** revenue comes from an asset with two suppliers
- **THEN** each supplier's share SHALL be weighted by its record count in that asset

#### Scenario: Queryable
- **WHEN** `refinery analytics sync` runs
- **THEN** assets, licenses, deliveries and usage SHALL be queryable in the analytics database
