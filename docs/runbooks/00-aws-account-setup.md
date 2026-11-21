# Runbook 00: prepare the AWS account and your laptop

**Goal:** an AWS account and a laptop that can deploy Refinery and run the proof of concept.
Do this once per account. Time: about 1 hour of your work, plus waiting for AWS to approve
quota requests (hours to a few days, so start with step 4).

Everything below that says "to confirm" was written from memory and is checked by
`refinery doctor` or by the first real run.

## 1. Tools on your laptop

| Tool | Version | Check |
|---|---|---|
| Python | 3.12 | `python3.12 --version` |
| Terraform | 1.10 or later (the state lock needs it) | `terraform -version` |
| AWS CLI | v2 | `aws --version` |
| Git | any | `git --version` |

Docker is not needed.

Install Refinery from the repository root:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[dev,poc]"
.venv/bin/refinery --version
```

## 2. An AWS identity that can deploy

For the proof of concept, use a principal with `AdministratorAccess` in the target account,
ideally through IAM Identity Center (single sign-on):

```bash
aws configure sso            # name the profile, e.g. refinery-poc; region us-west-2
aws sts get-caller-identity --profile refinery-poc
export AWS_PROFILE=refinery-poc
```

Every `refinery` command also takes `--profile`.

## 3. Amazon Bedrock model access (for AI pre-labels)

1. Open the Bedrock console in **us-west-2**, then "Model access".
2. Request access to the Claude model you want for pre-labels (decision 23: a mid-size
   Claude model). Anthropic models ask for a short use-case form the first time.
3. Copy the model's **inference profile id** (it starts with `us.`) or model id. You pass it
   to `refinery deploy --prelabel-model <id>`.

`refinery doctor` makes one tiny call to confirm access.

**New account hold.** On a new account the first call can fail with
`AccessDeniedException: Your account is currently being verified. Verification normally
takes less than 2 hours.` This is an account check, not the Anthropic use-case form, and
there is nothing to fill in. Wait and retry the same call. If it still fails after 2 hours,
write to aws-verification@amazon.com. Only after the hold clears does Bedrock show the
use-case form, if one is needed.

## 4. Service quotas to request now

Open Service Quotas in **us-west-2** and request:

| Service | Quota | Ask for | Why |
|---|---|---|---|
| Amazon SageMaker | `ml.g5.2xlarge for spot training job usage` | 1 | Gemma 4 E4B training on spare capacity |
| Amazon SageMaker | `ml.g5.2xlarge for training job usage` | 1 | Fallback when spare capacity is unavailable (`--on-demand`) |
| AWS Lambda | Concurrent executions | 1,000 | New accounts can start far lower; the pipeline runs shards in parallel |

New accounts often start at 0 for GPU training instances. Training cannot run until the
first two are approved.

Check a request's status (the Lambda quota code is `L-B99A9384`):

```bash
AWS_PAGER="" aws service-quotas list-requested-service-quota-change-history-by-quota \
  --service-code lambda --quota-code L-B99A9384 --region us-west-2 \
  | jq '.RequestedQuotas[] | {Status, DesiredValue, CaseId}'
```

`CASE_OPENED` means AWS Support took the request as a case; wait for the reply there.

Status observed on 2026-11-21 (proof account, us-west-2):

| Item | State |
|---|---|
| SageMaker `ml.g5.2xlarge` spot training (`L-CAEE7DB7`) | value 1 |
| SageMaker `ml.g5.2xlarge` training (`L-2D6DEB3C`) | value 1 |
| Lambda concurrent executions (`L-B99A9384`), asked 1,000, was 10 | `CASE_OPENED`, no reply yet |
| Bedrock `us.anthropic.claude-sonnet-5-5` | blocked by the account verification hold above |

## 5. Things AWS emails you during deploy

- **SNS subscription confirmation** to the alert email: click the link, or you get no alerts.
- **Labeler invitations** from Amazon Cognito for each `--labeler-email`: a temporary
  password and the labeling portal link.

## 6. What the proof run costs (estimates, unverified rates)

| Item | Volume | Rough cost |
|---|---|---|
| Comprehend PII detection | about 6 million characters (support pool + 2,000-document recall set) | about USD 6 at USD 0.0001 per 100 characters |
| Bedrock pre-labels | 5,882 records, about 500 tokens each | under USD 20 for a mid-size model |
| Ground Truth, private workforce (you) | 500 records | about USD 40 in Ground Truth fees, no worker pay |
| Ground Truth, Mechanical Turk | 4,500 records x 3 workers | about USD 360 in fees plus about USD 490 worker pay at USD 0.036 per judgment |
| Gemma 4 E4B training | one run, about 1 to 3 hours on ml.g5.2xlarge spot | a few dollars |
| Lambda, Step Functions, S3, DynamoDB | PoC volume | under USD 5 |
| Idle platform | per month | about USD 15 (alarms, keys, storage) |

The Mechanical Turk line dominates. To spend less, label fewer records through the public
tier (`refinery label verify --records`) or label more yourself. Set `--budget` on deploy to
what you are willing to spend in a month (default 100 alerts early; raise it to about 1,000 for
the full proof run).

## 7. Check everything

```bash
refinery doctor --region us-west-2 --prelabel-model <id>
```

It reports each item above as ok, missing, or to confirm. Then continue with
[runbook 01: deploy](01-deploy.md).
