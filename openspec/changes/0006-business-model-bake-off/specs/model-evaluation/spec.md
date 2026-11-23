# Model evaluation

## ADDED Requirements

### Requirement: A tuned model is compared with Claude on the same held-out records

The system SHALL score a tuned model and each chosen Claude model on the same held-out
records of a published dataset version, with the same label set, and SHALL record accuracy,
macro F1, the confusion matrix, latency, token usage and cost for each.

#### Scenario: Same records for every method
- **WHEN** an evaluation runs with a tuned model and two Claude models
- **THEN** every method SHALL be scored on the identical list of record ids

#### Scenario: Few-shot examples come from training data only
- **WHEN** a Claude model is scored with a few-shot prompt
- **THEN** every example in the prompt SHALL come from the version's training split and none from the held-out split

#### Scenario: Thinking tokens are priced
- **WHEN** a Claude model returns thinking tokens
- **THEN** they SHALL be counted in its output tokens and in its cost

### Requirement: The comparison states whether the tuned model beats the frontier model

The system SHALL report, for the tuned model against the best Claude method, the accuracy
difference and a paired significance test, and SHALL state which of the configured pass
thresholds were met.

#### Scenario: A win
- **WHEN** the tuned model is more accurate than few-shot Opus and the paired test is significant at 5 percent
- **THEN** the report SHALL state that the quality threshold passed

#### Scenario: A tie or a loss
- **WHEN** the difference is not significant, or the tuned model is less accurate
- **THEN** the report SHALL state that the quality threshold did not pass and SHALL show the measured difference

### Requirement: Evaluation data is free of leakage

The system SHALL exclude from a held-out set every record whose content appears in any
training data the compared models are known to have seen, and SHALL record what was excluded.

#### Scenario: Records already in the PoC pool
- **WHEN** a held-out set is built from a dataset that overlaps the PoC pool
- **THEN** the overlapping records SHALL be excluded by content hash and their count recorded

### Requirement: Hosting cost is measured, not assumed

The system SHALL measure records per second for batch inference and latency percentiles for
live inference of a tuned model, and SHALL compute cost per million records and the monthly
break-even against each Claude method from those measurements and dated prices.

#### Scenario: Batch job
- **WHEN** a batch inference job labels a held-out set
- **THEN** the report SHALL show its records per second, its instance-hours and its cost per million records

#### Scenario: Live endpoint torn down
- **WHEN** the live endpoint test ends or reaches its deadline
- **THEN** the endpoint SHALL be deleted and its running time recorded
