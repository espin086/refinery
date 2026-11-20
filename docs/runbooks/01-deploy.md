# Runbook 01: deploy Refinery into an AWS account

**Goal:** the whole platform running in one account and region, ready for a first supplier.
Time: about 15 minutes. Prerequisite: [runbook 00](00-aws-account-setup.md).

## The parts you can bring up and tear down

| Component | What it is | Holds data | Idle cost |
|---|---|---|---|
| `core` | Storage zones, control table, platform key, data role | Yes | Storage plus a key fee |
| `observability` | Alerts, budget, dashboard | No | About USD 11 a month for alarms (unverified) |
| `ingestion` | Upload and download link service, pipeline functions and state machine | No | Nothing |
| `labeling` | Labeler sign-in, private workforce, Ground Truth functions | No | Nothing |
| `training` | Training role and the job reaper | No | Nothing |

```bash
refinery infra status                      # what is up, what is down
refinery infra up ingestion                # one part
refinery infra down training               # one part (refuses while a job runs; add --stop-running)
refinery infra up all                      # everything, in order
refinery infra down all                    # everything except core's data
refinery infra down all --include-data     # everything, data too
refinery env create test1                  # a throwaway copy for testing; delete with env delete
```

## Deploy everything

```bash
export AWS_PROFILE=refinery-poc
refinery infra up all \
  --region us-west-2 \
  --prelabel-model <bedrock inference profile id from runbook 00> \
  --alert-email you@example.com \
  --labeler-email you@example.com \
  --budget 1000
```

What it does, in order:

1. Builds `build/lambda.zip` (the pipeline code plus pydantic for Lambda on arm64).
2. Applies `infra/bootstrap` once: the Terraform state bucket `refinery-tfstate-<account>-<region>`.
3. Applies the components in order: core, observability, ingestion, labeling, training.
4. Merges every live component's outputs into `~/.refinery/poc.json`, which every other
   command reads. Settings you passed are remembered, so later `infra up <component>` needs no flags.

`refinery deploy` is the same as `refinery infra up all`.

## Check it

```bash
refinery doctor
```

Then confirm the SNS email (one click) and look for the Cognito invitation for each labeler.

## If it fails

| Symptom | Likely cause | Fix |
|---|---|---|
| `use_lockfile` error at init | Terraform older than 1.10 | Upgrade Terraform |
| Workforce already exists | The account already has a private Ground Truth workforce in this region (only one is allowed) | Import it or deploy to a region without one; see `infra/README.md` |
| Bedrock access denied in doctor | Model access not granted or wrong id | Runbook 00 step 3 |
| Lambda concurrency warning | Account limit below 1,000 | Runbook 00 step 4; the pipeline still runs, slower |
