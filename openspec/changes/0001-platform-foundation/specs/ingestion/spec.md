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
