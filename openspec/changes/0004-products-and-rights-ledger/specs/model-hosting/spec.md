# Model hosting

## ADDED Requirements

### Requirement: Buyers reach a hosted model only through the gateway

The system SHALL serve hosted models through its own gateway, which checks the buyer's key,
the license and the rights behind the model on every request, and SHALL never give a buyer
the hosting provider's credential.

#### Scenario: Unknown key
- **WHEN** a request carries an unknown or revoked key
- **THEN** it SHALL be refused before any call to the provider

#### Scenario: Rights ended
- **WHEN** the model's `model-hosted` right has ended and the wind-down has passed
- **THEN** requests SHALL be refused

#### Scenario: Host is not visible
- **WHEN** the gateway returns a success, a streamed answer or an error to a buyer
- **THEN** the response SHALL contain no hosting provider name, model id, header, request id or URL

#### Scenario: Buyers are separate
- **WHEN** two buyers use the same hosted model
- **THEN** each SHALL have its own key and usage records, and neither SHALL see the other's

### Requirement: Hosted use is metered to a license

The system SHALL record deployment-hours, requests and tokens against the license that
covers them.

#### Scenario: Dedicated hours
- **WHEN** a dedicated deployment runs for a buyer
- **THEN** each hour it exists SHALL be recorded against that buyer's license

#### Scenario: Shared use
- **WHEN** a buyer calls a shared deployment
- **THEN** its requests and tokens SHALL be recorded against its license

#### Scenario: Prompts stay private
- **WHEN** the gateway handles a request
- **THEN** logs, metrics and usage records SHALL hold ids, counts and durations only

### Requirement: An hourly-billed deployment exists only while a license covers it

The system SHALL refuse to create a deployment without a covering license and SHALL remove
any deployment whose license has ended.

#### Scenario: No license
- **WHEN** `refinery host deploy` runs with no active `model-hosted` license for the model
- **THEN** it SHALL be refused

#### Scenario: License ends
- **WHEN** the last license covering a dedicated deployment ends
- **THEN** the reaper SHALL remove the deployment

#### Scenario: Unlicensed deployment
- **WHEN** a deployment runs with no covering license for more than 15 minutes
- **THEN** an urgent alert SHALL fire

#### Scenario: Infrastructure stays idle-free
- **WHEN** the Terraform stacks are planned
- **THEN** they SHALL still contain no hourly-billed resource

### Requirement: Hosting is behind one port

The system SHALL reach every hosting provider through one `HostingBackend` port with
`dedicated` and `shared` modes.

#### Scenario: Second provider
- **WHEN** a second hosting backend is added
- **THEN** the gateway, licenses and metering SHALL not change

### Requirement: A hosted license can carry a service level that is measured

The system SHALL let a `dedicated` hosting license state a monthly availability target and a
response-time target, SHALL measure both, and SHALL report the result and any credit owed.

#### Scenario: Measured from real calls and a probe
- **WHEN** a dedicated deployment is running
- **THEN** availability SHALL be computed from the buyer's own requests, not counting requests the buyer got wrong, and from a small probe sent through the gateway every five minutes

#### Scenario: Probe stops with the deployment
- **WHEN** no dedicated deployment exists
- **THEN** no probe SHALL run

#### Scenario: Target missed
- **WHEN** a month's measured availability is below the license's target
- **THEN** the statement SHALL show the shortfall and the credit the license sets
- **AND** a notice alert SHALL fire when the month-to-date figure first falls below the target

#### Scenario: Shared mode makes no response-time promise
- **WHEN** a license is for `shared` mode
- **THEN** a response-time target SHALL be refused, because a deployment that scales to zero starts cold

### Requirement: A buyer can see its own usage without asking us

The system SHALL give a hosted-model buyer its usage, service level and license terms through
its own key and through a time-limited page, with no always-on portal.

#### Scenario: Usage by key
- **WHEN** a buyer calls the gateway's usage address with its key
- **THEN** it SHALL receive its own requests, tokens, deployment-hours and measured availability for the period, and nothing about another buyer

#### Scenario: Statement page
- **WHEN** an operator runs `refinery host statement-link --license <id>`
- **THEN** a time-limited, read-only page SHALL show that license's terms, key ids, usage and deliveries

#### Scenario: Nothing runs between visits
- **WHEN** nobody opens the page or calls the usage address
- **THEN** no resource SHALL bill
