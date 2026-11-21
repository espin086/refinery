# Throughput

## ADDED Requirements

### Requirement: De-identification time scales with workers, not with archive size

The system SHALL split every run into shards that are processed independently and in
parallel, so that wall-clock time is set by the number of concurrent workers.

#### Scenario: Supplier archive
- **WHEN** a 100 GB archive is ingested and the account's quotas allow the computed concurrency
- **THEN** all records SHALL be in the clean zone or held by the recall gate within 4 hours
  of upload completing

#### Scenario: Pilot
- **WHEN** a 1 GB export is ingested
- **THEN** all records SHALL be in the clean zone or held within 15 minutes

#### Scenario: Shard retry
- **WHEN** a worker fails or is interrupted mid-shard
- **THEN** only that shard SHALL be reprocessed, and its output SHALL be identical to a first-time run

### Requirement: A quotable sample is ready within an hour

The system SHALL process a random sample of shards first and produce a profile and a
de-identified sample before the rest of the run finishes.

#### Scenario: Early sample
- **WHEN** an archive of any supported size finishes uploading
- **THEN** within 1 hour a profile (record counts, languages, entity density) and at least
  10,000 de-identified records SHALL be available to the operator

### Requirement: Control-plane load is proportional to shards

The system SHALL write to the control table and call the key service per shard and per run,
never per record.

#### Scenario: Large run
- **WHEN** a run contains 100 million records in 25,000 shards
- **THEN** control table writes for the run SHALL number in the tens of thousands, not millions

### Requirement: One run cannot starve another

The system SHALL cap concurrency per run and per supplier and SHALL queue runs beyond a
global cap.

#### Scenario: Two suppliers at once
- **WHEN** a second supplier's run starts while a large run is in progress
- **THEN** the second run SHALL receive workers within 5 minutes

#### Scenario: Burst beyond the cap
- **WHEN** more runs arrive than the global cap allows
- **THEN** the extra runs SHALL wait in the intake queue with status `queued` and SHALL NOT be dropped

### Requirement: People do not gate publishing

The system SHALL allow a dataset version to be published at the `clean` or `model-labeled`
tier without waiting for human labeling to finish.

#### Scenario: Labeling still open
- **WHEN** a version is published at the `model-labeled` tier while a verification job is open
- **THEN** the publish SHALL succeed and the version's tier SHALL be recorded in its manifest

### Requirement: Throughput is measured and reported

The system SHALL record records, characters and seconds per shard for every stage and SHALL
show the current rate and estimated time to finish.

#### Scenario: Status during a run
- **WHEN** an operator runs `refinery status <run-id>` during de-identification
- **THEN** the output SHALL show shards done, characters per second and estimated completion time

#### Scenario: Rate below plan
- **WHEN** the measured rate for a run is below half the rate used to size it
- **THEN** the run SHALL raise a warning that names the measured and planned rates
