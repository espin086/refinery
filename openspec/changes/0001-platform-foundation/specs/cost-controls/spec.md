# Cost controls

## ADDED Requirements

### Requirement: No hourly-billed resources in the platform

The system SHALL NOT include, in any stack, a resource that bills by the hour while no data
is moving, unless an accepted ADR names it and its monthly cost.

#### Scenario: Disallowed resource added
- **WHEN** a change adds a NAT gateway, load balancer, provisioned database instance,
  OpenSearch domain, EKS cluster, SageMaker endpoint or notebook instance
- **THEN** the idle-cost policy test SHALL fail in CI

#### Scenario: Recorded exception
- **WHEN** a resource type is listed in the policy's exceptions with an ADR number
- **THEN** the test SHALL pass for that resource type

### Requirement: Spend is attributable

The system SHALL tag every resource with project, stack and, where it applies, supplier and
run, so that cost can be reported per supplier and per run.

#### Scenario: Untagged resource
- **WHEN** a synthesized taggable resource lacks the project tag
- **THEN** a test SHALL fail

### Requirement: The owner hears about overspend

The system SHALL create a monthly budget with an alert at a configurable amount.

#### Scenario: Threshold crossed
- **WHEN** forecast or actual spend crosses the configured amount
- **THEN** a notification SHALL be sent to the configured address

### Requirement: Everything can be removed

The system SHALL provide one command that removes all stacks, keeping only data resources
marked for retention.

#### Scenario: Destroy
- **WHEN** an operator runs `refinery destroy`
- **THEN** the pipeline, labeling and any training stacks SHALL be deleted
- **AND** the data zones and supplier keys SHALL remain unless `--include-data` is passed
