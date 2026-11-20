# Sourcing

## ADDED Requirements

### Requirement: In-house or outsourced work is a setting

The system SHALL let the operator choose, per supplier and per run, the redaction site, the
reviewers of held batches and the labeling workforce, from registries of sites and
workforces, without code changes.

#### Scenario: Set defaults
- **WHEN** an operator runs `refinery sourcing set --supplier acme --workforce auto --rule cheapest`
- **THEN** later labeling jobs for `acme` SHALL be routed by that rule, and an audit event SHALL record the change

#### Scenario: Override for one run
- **WHEN** an operator passes `--workforce private` to `label run`
- **THEN** that run SHALL use the private workforce and the supplier's defaults SHALL be unchanged

#### Scenario: Add a vendor
- **WHEN** a new vendor workforce is added to the registry with its exposure rule and price
- **THEN** it SHALL become selectable with no code or infrastructure change

### Requirement: The grant caps every sourcing choice

The system SHALL refuse a sourcing setting or override that the supplier's grant does not allow.

#### Scenario: Outside the grant
- **WHEN** an operator sets `--workforce public` for a supplier whose grant allows only the private tier
- **THEN** the command SHALL exit non-zero and name the grant

#### Scenario: Grant narrowed later
- **WHEN** a grant is changed to remove a tier that a supplier's defaults use
- **THEN** routing SHALL fall back to the allowed tiers at the next stage boundary and raise a notice

### Requirement: An independent redaction site is a full clean room

The system SHALL route a supplier's intake, raw storage and de-identification to the
redaction site set for that supplier.

#### Scenario: Independent site chosen
- **WHEN** a supplier's redaction site is an independent site
- **THEN** its intake links SHALL point at that site's quarantine bucket, and only that site's
  de-identifier SHALL read the raw data

### Requirement: Sourcing results are comparable

The system SHALL report cost, elapsed time and agreement per tier and per site for every job.

#### Scenario: Scorecard by tier
- **WHEN** a version is published from records labeled by two tiers
- **THEN** its scorecard SHALL show, per tier, the records labeled, the cost, the time taken and the agreement
