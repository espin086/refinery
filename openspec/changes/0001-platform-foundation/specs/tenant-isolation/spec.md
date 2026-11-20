# Tenant isolation

## ADDED Requirements

### Requirement: The supplier is the tenant boundary

The system SHALL tag every object, record, key, job, log line and control table item with an
opaque supplier id, and SHALL build every storage key through one function that accepts only
well-formed ids.

#### Scenario: Malformed id
- **WHEN** a supplier id contains path separators, dots, wildcard characters or the wrong length
- **THEN** key construction SHALL fail and no request SHALL be made

#### Scenario: Look-alike ids
- **WHEN** two supplier ids share a prefix
- **THEN** no key of one SHALL match a path pattern of the other

### Requirement: Functions hold no data permissions of their own

The system SHALL grant data access only through a data role assumed for one supplier at a
time, with the supplier id as a session tag.

#### Scenario: Cross-tenant read
- **WHEN** a stage holding supplier A's data role requests an object under supplier B's prefix
- **THEN** the request SHALL be denied

#### Scenario: Control table
- **WHEN** a stage holding supplier A's data role queries items with supplier B's partition key
- **THEN** the request SHALL be denied

#### Scenario: Execution role
- **WHEN** a function's own execution role requests any object in a data zone
- **THEN** the request SHALL be denied

### Requirement: Each supplier's data is encrypted under its own key

The system SHALL encrypt each supplier's data with a key whose policy allows use only to
principals tagged with that supplier's id.

#### Scenario: Wrong tag
- **WHEN** a principal tagged for supplier B calls decrypt on supplier A's key
- **THEN** the call SHALL be denied

#### Scenario: Assumption is recorded
- **WHEN** a data role is assumed for a supplier
- **THEN** an audit event SHALL record the caller, supplier and run

### Requirement: Work is never mixed across suppliers by default

The system SHALL keep batches, labeling jobs, manifests, dataset versions and training inputs
single-supplier unless every contributing grant allows pooling.

#### Scenario: Surrogates differ
- **WHEN** the same person appears in two suppliers' records
- **THEN** the surrogates SHALL be unrelated

#### Scenario: Training lineage
- **WHEN** a training run completes
- **THEN** its model card SHALL list every supplier whose records were in its dataset version

### Requirement: Isolation is proven on every deploy

The system SHALL run policy tests, negative functional tests and a canary leak test, and SHALL
fail a deploy if any of them fails.

#### Scenario: Policy simulation
- **WHEN** the policy tests run for two test suppliers
- **THEN** every data role SHALL be denied every action on the other supplier's prefix and key

#### Scenario: Negative functional test
- **WHEN** each stage is run with supplier A's credentials against supplier B's objects and items
- **THEN** every attempt SHALL fail

#### Scenario: Canary found
- **WHEN** a canary string of one supplier is found in another supplier's area
- **THEN** the deploy SHALL fail and an urgent alert SHALL be raised
