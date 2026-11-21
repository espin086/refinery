# refinery infrastructure

Terraform for the serverless pipeline. Every component is its own root module with its own
state, so each can be deployed and destroyed alone through the `refinery` CLI.

## Layout

| Path | What it is |
|---|---|
| `bootstrap/` | Local-state module. Creates the state bucket `refinery-tfstate-<account>-<region>` (versioned, encrypted, private, TLS-only). Applied once. |
| `stacks/<component>/` | One root module per component, each with `backend "s3" {}` (partial). |
| `modules/zone_bucket` | The only way a zone bucket is made. |
| `modules/stage_function` | Lambda + log group (30 days) + execution role (logging, X-Ray, shared control-table statements, optional extra policy). |
| `modules/function_env` | The environment variables of CONTRACTS section 5. |
| `statemachine/pipeline.asl.json` | Step Functions definition, rendered with `templatefile` by `stacks/ingestion`. |

## Components and order

`refinery up` applies **core, observability, ingestion, labeling, training, analytics**. `refinery down`
destroys the reverse. Only `core` holds data.

| Stack | Creates | Variables it expects (besides `stage`, `region`) | Outputs |
|---|---|---|---|
| `core` | platform KMS key and alias, five zone buckets, control table, data role | `force_destroy` (default false) | stage, account_id, region, table, buckets, platform_kms_key_arn, data_role_arn |
| `observability` | SNS urgent and notice topics, alarms, EventBridge failure rules, budget, dashboard | `alert_email`; `monthly_budget_usd`; optional `state_machine_arn`, `intake_dlq_name`, `alarm_function_names` (empty skips what needs them) | sns_urgent_arn, sns_notice_arn, dashboard_name, budget_name |
| `ingestion` | intake queue and DLQ, EventBridge rule, Lambdas start-run, parse, deidentify, gate, prelabel, finalize, link-broker (+ function URL), pipeline state machine | `table`, `buckets`, `platform_kms_key_arn`, `data_role_arn`, `lambda_zip_path`, `prelabel_model_id`; `ner`, `recall_threshold`, `pipeline_concurrency`, optional `sns_notice_arn` | state_machine_arn, intake_queue_url, link_broker_url, ner, recall_threshold, prelabel_model_id (also intake_dlq_name, function_names) |
| `labeling` | Cognito pool, domain, client, group, users, SageMaker workforce and private workteam, labeling role, gt-pre and gt-post Lambdas | `table`, `buckets`, `platform_kms_key_arn`, `data_role_arn`, `lambda_zip_path`; `labeler_emails`, `public_workteam_arn`, optional `link_broker_url`, `prelabel_model_id`, `ner`, `recall_threshold` | private_workteam_arn, labeling_portal_url, public_workteam_arn, labeling_role_arn, gt_pre_lambda_arn, gt_post_lambda_arn, cognito_user_pool_id |
| `training` | training role, reaper Lambda and 15-minute schedule, training image URI | `table`, `buckets`, `platform_kms_key_arn`, `data_role_arn`, `lambda_zip_path`; `dlc_account`, `training_image_tag`, `training_image_uri`, optional `link_broker_url`, `prelabel_model_id`, `ner`, `recall_threshold` | training_role_arn, training_image_uri, reaper_function_name |
| `analytics` | Glue database and tables (from `tables.json`), Athena workgroup with a per-query scan limit, saved queries (`queries/*.sql`), read-only analyst policy and optional role | `buckets`, `platform_kms_key_arn`; `scan_limit_mb` (default 1024), `analyst_principal_arns` (empty creates no role) | analytics_database, analytics_workgroup, analytics_results_location, analytics_policy_arn, analytics_role_arn, analytics_queries |

Stacks share nothing but plain variables. The CLI reads each applied stack's
`terraform output -json` and writes a `-var-file` JSON for the next one (for example the
`buckets` map, `table`, `data_role_arn` from core; `state_machine_arn` and `intake_dlq_name`
from ingestion into observability). No stack uses `terraform_remote_state`. The state machine
ARN, function names and bucket names are built from names, never from another stack's
resources, so stacks come up in any order after `core`. Observability and the optional
cross-references take an empty string and skip what needs it; re-apply observability after
ingestion to add the pipeline alarms.

## How the CLI drives it

```
terraform -chdir=infra/stacks/<component> init \
  -backend-config="bucket=refinery-tfstate-<account>-<region>" \
  -backend-config="key=refinery/<stage>/<component>.tfstate" \
  -backend-config="region=<region>" \
  -backend-config="use_lockfile=true"
terraform -chdir=infra/stacks/<component> apply -var-file=<generated>.json
```

`use_lockfile=true` (S3 native locking, no DynamoDB lock table) needs **Terraform >= 1.10**.
Everything else works on 1.8. Build the Lambda zip first: `python scripts/build_lambda.py`
writes `build/lambda.zip` (default `lambda_zip_path` is `../../../build/lambda.zip`).

## Destroy

`refinery down` removes stacks in reverse order and leaves nothing behind: log groups, the
function URL, the Cognito domain and the workforce all delete cleanly. `core` keeps its data:
buckets have `force_destroy = var.force_destroy` (default false), so `refinery destroy
--include-data` applies `-var force_destroy=true` first, then destroys. The KMS key is
scheduled for deletion with a 30-day window. The control table has deletion protection (`deletion_protection_enabled = !var.force_destroy`), so a plain `terraform destroy` cannot remove it; the same `force_destroy` apply lifts it inside the approved action.

## Reviewed exceptions

- **Execution roles and the control table key.** Every function may use the platform key
  only through DynamoDB (`kms:ViaService`) so it can read `TOKEN#`, `SHARE#`, `BUYER#` items
  (`dynamodb:LeadingKeys`). `SUP#` items are reachable only through the data role.
- **gt-post reads the labeled bucket** under `*/*/gt/*` (Ground Truth output), read only.
- **Wildcard resources** where AWS has no resource-level support: Comprehend
  `DetectPiiEntities`, X-Ray, Step Functions log delivery, `sagemaker:ListTrainingJobs`,
  ECR pull for the Deep Learning Containers account.
- **Bedrock** invoke is granted on `foundation-model/*` in any region and on inference
  profiles in this account, because the ARN form depends on `prelabel_model_id`.
- **Quarantine CORS** allows PUT from any origin (the function URL origin is not known at
  plan time; uploads are authorised by presigned URLs).
- **Link broker function URL** has `NONE` auth; the control table decides what a link may do.
  Reserved concurrency is 10, which fails on a new account whose total concurrency quota is
  still at the default of 10; ask for a quota increase first.
- **Artifacts bucket uses SSE-S3**, not the platform key, because S3 server access logs
  (written there by the datasets bucket) cannot be delivered to a KMS-encrypted bucket.
- **No CloudTrail**: data events are billed per event and the product's audit trail lives in
  the control table.

## Things to confirm before the first apply

- `training_image_tag`: check it in the AWS Deep Learning Containers image list.
- `public_workteam_arn`: the Mechanical Turk workteam ARN for the region.
- An account may have only **one private SageMaker workforce per region**; `labeling` fails if
  one exists. Import it or use another region.
- Cognito: SageMaker rewrites the app client's callback URLs; Terraform ignores that drift.

## Analytics

`analytics` holds no data and bills nothing while no query runs. Its tables read files that
`core` already stores: ledger batches in the labeled zone, published shards in the datasets
zone, and the control snapshot that `refinery analytics sync` writes under
`analytics/control/` in the artifacts zone. Query results go to `athena-results/` in the
artifacts zone; the `core` stack expires them after 30 days, so re-apply `core` once after
this stack is added. To let a person use the Athena console, attach the policy in
`analytics_policy_arn` to their permission set, or pass their principal in
`analyst_principal_arns` and have them assume `analytics_role_arn`. The policy denies the
quarantine bucket and grants neither the clean zone nor labeled `final/` records.
