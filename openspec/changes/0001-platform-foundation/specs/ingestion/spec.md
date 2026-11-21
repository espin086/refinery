# Ingestion

## ADDED Requirements

### Requirement: Supplier files land encrypted in quarantine

The system SHALL store every ingested file in the quarantine zone under the supplier's own
prefix, encrypted with that supplier's KMS key, so that raw text is isolated per supplier and
can be made unreadable by deleting one key.

#### Scenario: Successful ingest
- **WHEN** an operator runs `refinery ingest <file> --supplier acme --type support-tickets`
  and `acme` has an active rights grant
- **THEN** the file SHALL be written to `quarantine/acme/<run-id>/` encrypted with the `acme` key
- **AND** a run record with status `ingested` SHALL exist in the control table

#### Scenario: Large file
- **WHEN** the file is larger than a single S3 PUT allows
- **THEN** the upload SHALL use multipart upload and resume after an interrupted part

### Requirement: Suppliers can upload through signed links

The system SHALL let a supplier upload into our own bucket from a web browser, with nothing to
install and no AWS credentials, through links issued by a link broker against a one-time
intake token.

#### Scenario: Create an intake
- **WHEN** an operator runs `refinery intake create --supplier acme --type support-tickets`
  and `acme` has an active rights grant
- **THEN** the command SHALL print a token, an expiry and a size cap
- **AND** the control table SHALL hold a hashed token scoped to that supplier, run and the upload direction

#### Scenario: No grant
- **WHEN** the supplier has no active grant for the use
- **THEN** no intake SHALL be created

#### Scenario: Nothing to install
- **WHEN** the supplier opens the intake link in a current web browser
- **THEN** an upload page SHALL be served, and choosing files SHALL be the only action needed

#### Scenario: Resume after a dropped connection
- **WHEN** the connection drops mid-upload and the supplier reopens the link and chooses the same file
- **THEN** the upload SHALL continue from the last completed part

#### Scenario: Multipart upload
- **WHEN** the upload page asks the broker for part links for a 100 GB file
- **THEN** the broker SHALL return signed links for the requested parts only, each valid for
  minutes, and the object SHALL be assembled when all parts are uploaded

#### Scenario: Write-only and tenant-bound
- **WHEN** a link is used to read, list or write outside `quarantine/<supplier>/<run>/`
- **THEN** the request SHALL be denied

#### Scenario: Wrong key
- **WHEN** an upload does not use the supplier's KMS key
- **THEN** the request SHALL be denied

#### Scenario: Expired or revoked token
- **WHEN** a token is expired, revoked or used up
- **THEN** the broker SHALL return the same response as for an unknown token, and no links

#### Scenario: Integrity
- **WHEN** the intake stage recomputes a file's SHA-256 and it differs from the supplier's manifest
- **THEN** the run SHALL stop with status `integrity-failed`

#### Scenario: Hostile archive
- **WHEN** an uploaded archive exceeds the configured size, entry count, nesting depth or compression ratio
- **THEN** the run SHALL fail with a recorded reason and the platform SHALL be unaffected

#### Scenario: Audit
- **WHEN** a token is created, used or revoked
- **THEN** an audit event SHALL record it

### Requirement: Ingest starts a pipeline run without a server

The system SHALL start the pipeline from the S3 object-created event, with no polling process
and no always-on service.

#### Scenario: Object created
- **WHEN** an object is created under `quarantine/<supplier>/<run-id>/`
- **THEN** exactly one state machine execution SHALL start for that run id

#### Scenario: Duplicate event
- **WHEN** the same object-created event is delivered twice
- **THEN** the second delivery SHALL NOT start a second execution

#### Scenario: Starter failure
- **WHEN** the starter fails three times for a message
- **THEN** the message SHALL move to the dead-letter queue and the run status SHALL be `failed`

### Requirement: Unknown dataset types are rejected at the door

The system SHALL refuse an ingest whose `--type` has no registered dataset type plugin.

#### Scenario: Unregistered type
- **WHEN** an operator passes `--type` with a name that is not registered
- **THEN** the command SHALL exit non-zero, list the registered types, and upload nothing
