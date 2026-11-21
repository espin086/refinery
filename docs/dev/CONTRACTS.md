# Build contracts

The single source of truth for names, shapes and signatures shared between the package, the
Lambda handlers, Terraform and the CLI. Code that disagrees with this file is wrong. Change
this file first, in the same commit, when a contract must change.

Version 1 is a working proof of concept of `openspec/changes/0001-platform-foundation`.
Simplifications against the ADRs are listed in "PoC deviations" at the end; nothing else may
deviate silently.

## 1. Package layout

```
src/refinery/
  config.py                 Settings and resource naming (adapter layer; reads env)
  core/                     PURE: no I/O, no os/sys/pathlib/logging/boto3 (tests/architecture)
    ids.py keys.py models.py ports.py grants.py runstate.py
    detectors/rules.py detectors/secrets.py detectors/chain.py
    surrogates.py recall.py sizing.py sharding.py excerpts.py
    ledger.py consolidate.py publish.py sourcing.py poc_pool.py analytics.py
  dataset_types/            PURE plugins (same purity rule as core)
    registry.py
    support_tickets/__init__.py  parsers.py  policy.py  labeling.py  exporter.py
    business_documents/...  (same five modules)
  aws/                      boto3 adapters
    clients.py tenant.py control.py storage.py keys_kms.py comprehend.py
    bedrock.py groundtruth.py sagemaker.py audit.py
  handlers/                 Lambda entry points: one module per function, `handler(event, context)`
    start_run.py parse.py deidentify.py gate.py prelabel.py finalize.py
    link_broker.py web/upload.html web/download.html
    gt_pre.py gt_post.py reaper.py
  training/                 SageMaker training entry point (runs in the training container)
    train.py requirements.txt
  poc/                      PoC data download and pool building (adapter: network + files)
    download.py build_pool.py
  cli/main.py and cli/*.py  Typer app `refinery`
infra/
  bootstrap/                state bucket (applied once, local state)
  stacks/core/              KMS platform key, five zone buckets, control table, data role (holds data)
  stacks/observability/     SNS topics, alarms, failure rules, budget, dashboard
  stacks/ingestion/         intake queue, link broker, pipeline Lambdas, state machine
  stacks/labeling/          Cognito, private workforce and workteam, labeling role, GT Lambdas
  stacks/training/          training role, reaper
  stacks/analytics/         Glue database and tables, Athena workgroup, saved queries, analyst policy
  modules/                  zone_bucket, stage_function, alarm
  statemachine/pipeline.asl.json   Step Functions definition (templatefile)
```

## 2. Identifiers

- `supplier_id`, `run_id`, `grant_id`, `job_id`, `version`: produced by
  `core.ids.new_id(prefix, entropy: bytes, millis: int) -> str`. Format:
  `<prefix>_<26 Crockford base32 chars>` e.g. `sup_01JD3K...`. Prefixes: `sup`, `run`, `grt`,
  `job`, `shr`, `trn`, `int` (intake), `evt` (audit event).
- Validation: `core.ids.is_valid(id, prefix) -> bool`, regex `^<prefix>_[0-9A-HJKMNP-TV-Z]{26}$`.
- PoC suppliers use the same format; their human names live in the supplier profile.
- Dataset version strings: `YYYY.MM.N` (calendar versioning), validated by
  `core.publish.is_valid_version`.

## 3. Storage layout

Five buckets, one per zone. Name: `refinery-<stage>-<zone>-<account_id>-<region>`, built by
`config.Settings.bucket(zone)`. `stage` defaults to `poc`.

Every key is built by `core.keys.object_key(zone, supplier_id, run_id, *parts) -> str` and
starts `"<supplier_id>/<run_id>/"` (the bucket already names the zone). Parts are validated
against `^[A-Za-z0-9._=-]{1,200}$`. Fixed sub-layouts:

| Zone | Key under `<supplier_id>/<run_id>/` | Content |
|---|---|---|
| quarantine | `upload/<filename>` | the supplier's raw file(s) |
| quarantine | `upload/manifest.json` | `{files:[{name, bytes, sha256}]}` written by the upload page |
| quarantine | `shards/<nnnnn>.jsonl.gz` | canonical records, raw text, gzip JSONL |
| quarantine | `truth/<nnnnn>.jsonl.gz` | `{record_id, spans:[{start,end,label}]}` ground truth when the source has it (PoC); never leaves quarantine |
| clean | `shards/<nnnnn>.jsonl.gz` | records after de-identification |
| clean | `deid/<nnnnn>.json` | per-shard stats `{records, chars, entities_by_type, seconds, recall?: {...}}` |
| labeled | `judgments/<job_id>/part-<nnnnn>.jsonl.gz` | label ledger lines (section 7) |
| labeled | `prelabel/<nnnnn>.jsonl.gz` | model judgments for the shard |
| labeled | `gt/<job_id>/...` | Ground Truth input manifest, template, output |
| datasets | `<dataset_type>/<version>/...` (NOT under supplier/run) | published versions (section 8) |
| artifacts | `runs/<trn_id>/...` | training outputs; `base-models/...` optional imports |
| artifacts | `analytics/control/<table>/snapshot.jsonl.gz` (NOT under supplier/run) | control snapshot for Athena (section 22) |
| artifacts | `athena-results/...` (NOT under supplier/run) | Athena query results; deleted after 30 days |

Datasets zone keys are built by `core.keys.dataset_key(dataset_type, version, *parts)`.

## 4. Control table

One DynamoDB table `refinery-<stage>-control`, on-demand, keys `pk` (S), `sk` (S), TTL
attribute `ttl`. Items (all carry `type`):

| pk | sk | type | Attributes |
|---|---|---|---|
| `SUP#<sid>` | `PROFILE` | supplier | `name`, `profile` (map), `kms_key_arn`, `secret_ct` (base64 KMS ciphertext of the 32-byte surrogate secret), `sourcing` (map, section 9), `created` |
| `SUP#<sid>` | `GRANT#<gid>` | grant | fields of `core.models.Grant` |
| `SUP#<sid>` | `RUN#<rid>` | run | fields of `core.models.Run` |
| `SUP#<sid>` | `AUDIT#<iso_ts>#<evt_id>` | audit | `action`, `actor`, `detail` (map); written with `attribute_not_exists(pk)` and never updated |
| `SUP#<sid>` | `JOB#<job_id>` | job | labeling job pointer: `tier`, `task`, `status`, `records`, `s3_output`, `agreement`, `cost_usd?` |
| `SUP#<sid>` | `APPROVAL#<rid>` | approval | `approved_by`, `sha256`, `at` |
| `TOKEN#<sha256(token)>` | `TOKEN` | token | `direction` (`upload`/`download`), `supplier_id`, `run_id` or `share_id`, `expires` (epoch s), `uses_left`, `revoked`, `upload_id?`, `object_key?`, `max_bytes` |
| `SHARE#<shr>` | `SHARE` | share | `buyer`, `dataset_type`, `version`, `expires`, `created` |
| `BUYER#<buyer>` | `LICENSE#<dataset_type>` | license | `versions` (list or `*`), `uses`, `expires` |

## 5. Environment variables for every Lambda

`REFINERY_STAGE`, `REFINERY_ACCOUNT_ID`, `REFINERY_REGION` (Lambda also has `AWS_REGION`),
`REFINERY_TABLE`, `REFINERY_BUCKET_QUARANTINE`, `REFINERY_BUCKET_CLEAN`,
`REFINERY_BUCKET_LABELED`, `REFINERY_BUCKET_DATASETS`, `REFINERY_BUCKET_ARTIFACTS`,
`REFINERY_DATA_ROLE_ARN` (role assumed per supplier, section 6), `REFINERY_STATE_MACHINE_ARN`,
`REFINERY_NER` (`comprehend` | `none`), `REFINERY_RECALL_THRESHOLD` (default `0.99`),
`REFINERY_PRELABEL_MODEL_ID` (Bedrock model or inference profile id),
`REFINERY_LOG_LEVEL`. `config.Settings.from_env()` reads them; the CLI builds the same
`Settings` from `terraform output -json` (section 10).

## 6. Tenant isolation in code

- Execution roles have NO S3 data or KMS permissions. Handlers that touch supplier data call
  `aws.tenant.session_for(supplier_id, run_id, settings) -> boto3.Session`, which calls
  `sts:AssumeRole` on `REFINERY_DATA_ROLE_ARN` with `Tags=[{Key:'supplier_id',Value:sid}]`
  and caches the credentials per (container, supplier) until 5 minutes before expiry.
- The data role policy grants S3 only on `arn:aws:s3:::<bucket>/${aws:PrincipalTag/supplier_id}/*`
  for the four supplier zones, DynamoDB only on items with leading key
  `SUP#${aws:PrincipalTag/supplier_id}`, and KMS only on keys tagged
  `refinery:supplier_id = ${aws:PrincipalTag/supplier_id}`.
- Supplier KMS keys are created by `refinery supplier add` (not Terraform), alias
  `alias/refinery-<stage>-<sid>`, tag `refinery:supplier_id=<sid>`.

## 7. Core models and ledger line

`core.models` (pydantic v2, frozen where sensible):

```python
class Span(BaseModel): start: int; end: int; label: str
class Entity(BaseModel): start: int; end: int; type: str; score: float = 1.0; detector: str
class Record(BaseModel):
    record_id: str; dataset_type: str; schema_version: int = 1
    supplier_id: str; run_id: str; source: str; source_ref: str
    content: dict            # plugin-defined; support_tickets: {"messages":[{"role","text"}], "subject"?: str}
    deid: dict | None = None # {"policy", "detectors", "entities": int, "by_type": {...}, "mode"}
    labels: dict | None = None
    rights: dict             # {"grant_id", "uses": [...]}
class Grant(BaseModel):
    grant_id: str; supplier_id: str; uses: list[str]; starts: date; ends: date | None = None
    agreement_sha256: str; labeling_tiers: list[str] = ["private"]
    redaction_sites: list[str] = ["internal"]; outside_raw_review: bool = False
    pooling: bool = False; revoked: bool = False
class Run(BaseModel):
    run_id: str; supplier_id: str; dataset_type: str; status: str; created: datetime
    source: str | None = None; stats: dict = {}
class Judgment(BaseModel):
    record_id: str; task: str; value: str; source: Literal["model","human"]
    tier: Literal["model","private","vendor","public"]; model_id: str | None = None
    prompt_version: int | None = None; annotator: str | None = None
    confidence: float | None = None; job_id: str; at: datetime
```

Ledger line = `Judgment.model_dump_json()`; one line per judgment; appended, never rewritten.

Run statuses (`core.runstate`): `created → uploading → ingested → parsing → deidentifying →
gated → (held | clean) → prelabeling → prelabeled → verifying → labeled → approved →
published`, plus `failed`, `no-grant`, `integrity-failed`. `core.runstate.can_move(a, b)`.

## 8. Published version layout

`datasets/<dataset_type>/<version>/`: `shards/part-<nnnnn>.jsonl.gz` (exporter output),
`manifest.json`, `dataset_card.md`, `scorecard.json`, `lineage.json`, `audit.json`.

`manifest.json`: `{dataset_type, version, created, label_tier, records, shards:[{name, sha256,
bytes, records}], suppliers:[...], pooled: bool}`. `scorecard.json`: `{recall:{overall,
by_type, threshold}, label_tier, agreement:{by_tier}, label_accuracy?:{...},
source_mix:{...}, duplicate_rate}`. `lineage.json`: `{shards:[{name, suppliers, grants,
runs}]}`.

## 9. Sourcing

`supplier.sourcing` map: `{"redaction_site": "internal", "held_review": "internal",
"workforce": "auto", "rule": "internal-first"}`. Registries live in
`config.Settings.workforces` (from Terraform outputs + `refinery.toml`):
`{"private": {"workteam_arn": ...}, "vendor": {...} | null, "public": {"workteam_arn":
"arn:aws:sagemaker:<region>:394669845002:workteam/public-crowd/default", "price_usd": ...}}`.
`core.sourcing.route(grant, expertise, exposure, setting, rule, available) -> str` returns a
tier or raises `core.sourcing.NotAllowed(reason)`.

## 10. CLI configuration and infrastructure lifecycle

Infrastructure is six independent Terraform root modules (components) that the CLI brings
up and down on its own: `core`, `observability`, `ingestion`, `labeling`, `training`,
`analytics`. State
key: `refinery/<stage>/<component>.tfstate` in the bootstrap bucket. Up order is core,
observability, ingestion, labeling, training, analytics; down order is the reverse. Cross-stack inputs
are passed by the CLI as a generated `-var-file` built from earlier stacks' outputs (no
`terraform_remote_state`). Only `core` holds data and is never destroyed without
`--include-data`. After every up or down the CLI merges all live stacks' `terraform output
-json` into `~/.refinery/<stage>.json` (a component that is down simply has no keys there). Every other command builds `Settings` from that file (override
with `--config`). AWS credentials come from the normal AWS profile chain (`--profile` /
`AWS_PROFILE`).

## 11. Step Functions contract

Execution input: `{"supplier_id", "run_id", "dataset_type", "source": "upload|poc"}`.
The SQS-triggered `start_run` Lambda checks the grant before starting an execution. States:
`Parse` (Lambda `parse`; re-checks the grant first, then returns `{"shards": [0..n-1],
"records": n, "chars": n}`), `Deidentify` (Map over shards, MaxConcurrency from input
`concurrency`, default 20), `Gate` (returns `{"passed": bool, "recall": x}`), Choice →
`Held` (Lambda `finalize` mode `held`) or `Prelabel` (Map over shards) → `Finalize`
(mode `ready`). Every Lambda receives `{"supplier_id","run_id","dataset_type", ...}` and
returns a JSON object; failures go to a `Fail` state after `finalize` mode `failed`.

## PoC deviations from the ADRs (documented, temporary)

1. **Named-entity detection uses Amazon Comprehend** (`REFINERY_NER=comprehend`) behind the
   `Detector` port, instead of a Presidio container. Rules and secrets detectors are ours.
   Reason: no container build is needed for the first run, and PoC volume is a few MB.
   ADR 0005 stands for production; the Presidio adapter is the next change.
2. ~~One platform root module~~ withdrawn on 2026-11-20: components are separate stacks.
3. **Inline Map** (max concurrency 40) instead of Distributed Map.
4. **The state machine stops at `prelabeled`.** Human verification, consolidation, review,
   publish and training are CLI-driven steps, not task-token waits.
5. **Training jobs run without network isolation** so the Hugging Face container can install
   pinned libraries and pull Gemma weights from the Hub. The training stack is not created
   per run; the reaper stops overdue jobs.
6. **Bedrock pre-labels use the Converse API on demand** for PoC volume; batch inference is a
   later adapter.

## 12. CLI surface (the runbooks use exactly these)

Global options on every command: `--stage` (default `poc`), `--config PATH`, `--profile NAME`
(AWS profile), `--json` (machine-readable output).

| Command | Does |
|---|---|
| `refinery doctor` | Checks local tools (terraform >= 1.10, Python), AWS identity, region, Bedrock model access, service quotas named in the runbook, and the deployed config |
| `refinery infra status` | Each component: up or down, resource count, last apply time, what it costs while idle |
| `refinery infra plan COMPONENT|all` | Terraform plan for one component or all |
| `refinery infra up COMPONENT|all [--region R] [--prelabel-model ID] [--alert-email E] [--labeler-email E ...] [--budget USD] [--yes]` | Builds `build/lambda.zip` when ingestion or labeling is included, applies bootstrap once, then the components in order; settings are remembered in `~/.refinery/<stage>.settings.json` |
| `refinery infra down COMPONENT|all [--include-data] [--yes]` | Destroys components in reverse order; refuses `core` without `--include-data`; stops running labeling or training jobs before taking their component down |
| `refinery deploy ...` / `refinery destroy ...` | Shortcuts for `infra up all` / `infra down all` |
| `refinery env create NAME` / `refinery env delete NAME` | A throwaway stage for testing (`--stage NAME` everywhere): all components up, and down with data on delete |
| `refinery supplier add --name N [--profile-file F]` / `list` / `remove SUP` | Creates the supplier, its KMS key and surrogate secret; removal schedules key deletion and lists affected versions and models |
| `refinery grant add --supplier SUP --use training [--use ...] --agreement FILE [--starts D] [--ends D] [--tiers private,vendor,public] [--pooling] [--outside-raw-review]` / `list` / `revoke` | Rights grants |
| `refinery sourcing show|set --supplier SUP [--workforce auto|private|vendor|public] [--rule internal-first|cheapest|fastest] [--redaction-site internal]` | Sourcing settings |
| `refinery intake create --supplier SUP --type T [--max-gb N] [--expires-days N]` | Creates a run and a one-time upload link; prints the URL to send the supplier |
| `refinery intake revoke --run RUN` | Revokes the link |
| `refinery ingest FILE --supplier SUP --type T` | Operator upload path (no link) |
| `refinery runs list [--supplier SUP]` / `refinery runs status RUN [--watch]` | Run state, shards done, rate, recall |
| `refinery label verify --run RUN [--workforce auto|private|vendor|public] [--records N] [--audit-fraction 0.02] [--threshold 0.8] [--price-usd X]` | Builds the verification set and starts a Ground Truth job |
| `refinery label status JOB` / `refinery label consolidate --run RUN` | Job progress; merge judgments into the label ledger and records |
| `refinery review export --run RUN --out DIR` / `refinery review approve --run RUN --by NAME` | Supplier review package and recorded approval |
| `refinery buyer add NAME` / `refinery license add --buyer B --type T [--versions V|*] --use training` | Buyers and licenses |
| `refinery dataset publish --type T --version V --runs RUN[,RUN...]` / `verify T@V` / `share T@V --buyer B [--days N]` | Publish, verify checksums, download link |
| `refinery model import MODEL@REV` (optional) | Copies base weights into the artifacts zone |
| `refinery train run --dataset T@V [--base MODEL] [--revision REV] [--instance ml.g5.2xlarge] [--on-demand] [--max-hours 4] [--wait] [--ephemeral]` / `status TRN` / `stop TRN` / `results TRN` | Gemma fine-tuning job and its evaluation; `--ephemeral` brings the training component up first and down after the job (ADR 0008) |
| `refinery runs start RUN [--from parse]` | Re-run the pipeline for an existing upload |
| `refinery analytics sync` / `queries` / `query [--name N | --sql S] [--timeout S]` | Make new ledger batches and dataset versions queryable and refresh the control snapshot; list the saved queries; run one and print rows, bytes scanned and the estimated price (section 22) |
| `refinery poc throughput [--gb 1]` | Resamples PoC records to the given size, runs the pipeline on them and reports the measured rate |
| `refinery poc download [--dir DIR]` | Downloads the three public datasets at pinned revisions |
| `refinery poc prepare [--dir DIR] [--seed S]` | Builds the 5,882-record support pool as upload files (one per synthetic supplier) and a 2,000-document Nemotron recall set |
| `refinery poc run [--auto] [--labelers private,public] [--train] [--skip-upload]` | End to end on the PoC data: suppliers, grants, intake, pipeline, pre-labels, verification, consolidation, approval, publish, training, report. Without `--auto` it pauses where a person acts (upload in a browser, labeling) and prints what to do |
| `refinery poc report [--out FILE]` | Writes the PoC report with every measure in the poc-validation spec |

## 13. Safety before destructive actions (owner requirement, 2026-11-20)

Every command that deletes, stops, revokes or overwrites goes through one module,
`refinery.cli.safety`, and no command bypasses it.

| Class | Examples | Before acting | Non-interactive |
|---|---|---|---|
| 1. Recoverable | `infra down` of a stateless component, `train stop`, `label stop`, `intake revoke`, `secrets delete`, `fireworks undeploy` | Show what stops or disappears, then a `y/N` prompt (default No) | `--yes` |
| 2. Data loss | `infra down core --include-data`, `infra down all --include-data`, `destroy --include-data`, `env delete`, `supplier remove`, `dataset delete` | Show account, region, profile, stage, the exact resources and how much data (object counts and bytes per bucket, item counts), then require typing the stage name (and the supplier id for `supplier remove`) | `--confirm <stage>` (and `--confirm-supplier <sid>`); `--yes` alone is refused |
| 3. Protected stage | any class 2 command on a stage marked protected (`refinery stage protect`) | Refused until `refinery stage unprotect <stage>`, which is itself class 2 | Never automatic |

Guards that apply to every class:
- **Wrong-account guard:** the live AWS identity must match the account recorded for the stage
  in `~/.refinery/<stage>.settings.json`; a mismatch refuses the command.
- **Running-work guard:** taking down ingestion, labeling or training refuses while executions,
  labeling jobs or training jobs are running, unless `--stop-running` (which stops them first,
  itself a class 1 action shown in the same prompt).
- **Dry run:** every destructive command takes `--dry-run`, which prints the plan and exits.
- **Plan first:** infra changes always show a Terraform plan summary (to add, change, destroy)
  before the prompt; destroys list each resource type and count.
- **Backup before data loss:** class 2 commands export the control table to
  `~/.refinery/backups/<stage>-<utc>.jsonl.gz` and keep Terraform state before acting.
- **Soft delete where AWS allows it:** supplier removal disables the supplier's KMS key at
  once (data unreadable immediately) and schedules deletion after 30 days, so a mistaken removal
  can be undone with `refinery supplier restore` inside that window.
- **Deletion protection in infrastructure:** the control table has deletion protection, the
  zone buckets refuse to be destroyed while non-empty unless `force_destroy` is set by the CLI
  for an approved class 2 action, and the platform key uses a 30-day deletion window.
- **Audit:** every destructive action writes an audit event to the control table (when it
  still exists) and a line to `~/.refinery/audit.log`, with who, what, when and the plan shown.

## 14. AWS CLI integration

- Refinery uses the AWS CLI's own profiles and SSO token cache (boto3 reads the same files),
  so there is one place to manage credentials.
- `refinery login [--profile P]` runs `aws sso login --profile P` when the profile uses SSO,
  then checks identity. `refinery whoami` prints profile, account, region, stage and which
  components are up.
- The stage remembers its profile, account and region in `~/.refinery/<stage>.settings.json`;
  every command (including Terraform and `aws` subprocesses) runs with that profile and region.
- `refinery aws -- <args>` runs the AWS CLI with the stage's profile and region injected, for
  anything Refinery does not wrap (for example `refinery aws -- s3 ls`).
- `refinery doctor` requires AWS CLI v2.

## 15. Secrets (Gemini and Fireworks API keys)

- Stored in AWS Systems Manager Parameter Store as `SecureString` parameters named
  `/refinery/<stage>/secrets/<name>` (`gemini_api_key`, `fireworks_api_key`,
  `fireworks_account_id`), encrypted with the platform KMS key. Standard parameters have no
  monthly fee, which keeps the zero-idle-cost rule.
- `refinery secrets set <name>` reads the value from a hidden prompt or `--from-stdin`, never
  from a command-line argument (shell history). `refinery secrets list` shows names and last
  change only. `refinery secrets delete <name>` is a class 1 action.
- Values are never printed, logged, written to `~/.refinery`, or passed on a command line;
  they are fetched at the moment of use. A CI run may pass them through environment variables
  `REFINERY_GEMINI_API_KEY` and `REFINERY_FIREWORKS_API_KEY` instead.

## 16. Model training, storage and hosting backends (owner requirement, 2026-11-20)

Data intake, cleaning, PII redaction and labeling stay on AWS. Training and hosting are
pluggable backends. Facts below were read from vendor pages on 2026-11-20
(`context-lake/2026-11-20-fireworks-gemini-evaluation-research.md`).

| Step | Default | Alternative | Why |
|---|---|---|---|
| Train | SageMaker training job on managed Spot, ephemeral (`train run --ephemeral`) | Fireworks training (`--backend fireworks`) for base models Fireworks lists as fine-tunable | Fireworks' Gemma 4 E4B page says "Fine-tuning: Not Supported", and its managed SFT jobs "no longer accept new jobs" |
| Store the model | The LoRA adapter (`adapter_config.json` + `adapter_model.safetensors`), `evaluation.json` and the model card in `artifacts/runs/<trn>/` on S3 | | One durable copy under our keys |
| Host | A Fireworks deployment running a **vLLM container** (owner decision, 2026-11-20: Fireworks supports bring-your-own container with vLLM settings, from the owner's own use), serving the official Gemma base plus our LoRA adapter, created for an evaluation burst or for serving and deleted after | Fireworks' own engine with an uploaded adapter (`--engine fireworks`); SageMaker endpoints are NOT used (hourly-billed, ADR 0001) | vLLM keeps serving portable and identical across hosts; an H100 is USD 8.00 per hour billed per minute |

- **LoRA rank must be 4 to 64** for Fireworks upload; training defaults to 16.
- **Fireworks export profile:** `refinery dataset export --profile fireworks` writes JSONL lines
  with ONLY `{"messages":[{"role":"system"|"user"|"assistant","content":...}]}` (no extra keys;
  at least 3 lines) plus a sidecar `ids.jsonl` with record ids and labels in the same order.
- **Fireworks CLI integration:** `refinery fireworks` wraps the Fireworks REST API and, where
  installed, `firectl`: `upload-model --run <trn>` (adapter from S3), `deploy <model> [--wait]`,
  `undeploy <deployment>` (class 1), `deployments list`, `predict`. Every deployment carries a
  Refinery deadline; `refinery fireworks reap` deletes overdue ones, and `poc run` always
  undeploys in a `finally` block. Fireworks keys come from section 15.
- **vLLM deployment spec:** `src/refinery/hosting/vllm.toml` holds the image
  (`vllm/vllm-openai`, pinned by digest), the base model path, and vLLM settings:
  `--enable-lora`, `--max-lora-rank 64`, `--max-model-len`, `--gpu-memory-utilization`,
  `--dtype bfloat16`, `--served-model-name`. Fireworks runs containers you specify with vLLM (confirmed by the owner, who has done it).
  The request that creates the deployment is built in ONE function
  (`refinery.hosting.fireworks.container_deployment_request`) so its field names can be
  adjusted in one place on the first real deploy; `--dry-run` prints it.
- **Unverified, confirmed by `refinery doctor` or the first real call:** the REST paths for
  model upload and deployments, the delete command, the fine-tuned model id format
  (`accounts/<account>/models/<name>`), and whether the Gemma 4 E4B base accepts LoRA addons.

## 17. Evaluation and the frontier comparison

- **Primary score:** deterministic accuracy, macro F1 and a confusion matrix against known
  labels (Bitext categories and the consolidated human labels), computed in `core.evaluation`.
- **Where predictions come from:** (1) base and tuned Gemma inside the SageMaker training job
  (already in `evaluation.json`), (2) the tuned Gemma on its Fireworks deployment (proves the
  hosted model matches), (3) the frontier model through the Gemini API (`gemini-3.8-flash` by
  default; `gemini-3.1-pro-preview` optional; model id is a setting), (4) optionally Claude on
  Bedrock. All on the same held-out records, same prompt, temperature 0.
- **Per-request measurements:** latency, input and output tokens, errors; stored as JSONL in
  `artifacts/evals/<eval_id>/`.
- **Optional LLM-as-a-judge:** for generative tasks (agent replies), an Amazon Bedrock
  model-evaluation job with bring-your-own responses, judge = a Claude model on Bedrock.
  Not needed for the classification PoC; built as `refinery eval judge` behind a flag.
- **Governance:** sending cleaned records to an outside model provider (Gemini, Fireworks)
  requires the grant use `external-model` (PoC data is public and synthetic and gets it).
- **Commands:** `refinery eval run --dataset T@V --models tuned-fireworks,gemini[,claude-bedrock] [--records 500]`,
  `refinery eval results <eval_id>`, `refinery eval judge ...`.

## 18. End-to-end cost and value report

- `refinery report build [--volume REQUESTS_PER_MONTH] [--out DIR]` writes `report.json` and
  `report.md`: cost to clean (Comprehend, Lambda, Step Functions, S3), to label (Bedrock
  pre-labels, Ground Truth fees, worker pay by tier), to train (SageMaker billable seconds x
  instance price; spot savings as SageMaker reports them), to evaluate (Fireworks deployment
  minutes, Gemini tokens), to serve per 1M requests (Fireworks GPU-hours from measured
  throughput vs Gemini per-token from measured tokens), monthly cost at the projected volume,
  and the savings against the frontier model, with quality (accuracy) side by side.
- **Two cost sources, both shown:** estimates from measured usage x a price table
  (`src/refinery/prices.toml`, every price with its source URL and read date, editable), and
  AWS actuals from Cost Explorer by the `refinery:run` and `refinery:stage` cost allocation
  tags when they are activated (Cost Explorer lags about a day).
- `refinery report draft [--with bedrock]` writes a narrative draft next to the report: with
  `--with bedrock` it calls a Claude model on Bedrock; without it, it writes `draft-prompt.md`
  for the owner to give to Claude locally. The numbers come only from `report.json`.

## 19. Application layer (`refinery.ops`)

Every CLI command is a thin wrapper over a function in `src/refinery/ops/<area>.py` that takes
a `Context` (settings, boto3 session, stage settings, output sink) and returns a dict. `poc
run` and tests call `ops` functions directly; nothing calls Typer commands from code.

## 20. Model supply-chain security (owner requirement, 2026-11-20)

Only official model files are trained on or served, and only in safe formats.

1. **Official source only.** Base models come from an allowlist of official publishers and
   repositories in `src/refinery/hosting/models.toml` (Gemma: `google/gemma-4-E2B-it`,
   `google/gemma-4-E4B-it`, `google/gemma-4-12B-it`), never a fork or re-upload.
2. **Pinned revision.** A model is always used at a full 40-character commit hash, never `main`.
3. **Safetensors only.** Import refuses any repository revision whose weight files are not
   `*.safetensors` (no `.bin`, `.pt`, `.pth`, `.pkl`, `.ckpt`, no pickle anywhere), and refuses
   repositories that need `trust_remote_code`; loading always passes `trust_remote_code=False`
   and `use_safetensors=True`.
4. **Checksums.** Each file's SHA-256 is compared with the Hub's Git LFS object id for that
   revision; each safetensors header is parsed and checked (valid length, JSON header, tensor
   offsets inside the file) before use.
5. **One verified copy.** `refinery model import google/gemma-4-E4B-it@<commit>` downloads,
   verifies and stores the files in `artifacts/base-models/<repo>/<commit>/` with a
   `provenance.json` (publisher, revision, license, file list, SHA-256, verified-at). Training
   jobs and deployments read ONLY that copy and re-verify the manifest before loading; training
   then needs no Hub access for weights.
6. **Our outputs are safe too.** Adapters are written as `adapter_model.safetensors` +
   `adapter_config.json` only, with their SHA-256 in the model card; uploads to Fireworks send
   those files only.
7. **License recorded.** The model card's license (Apache-2.0 for Gemma 4, per the Hub) and
   the license page URL go into `provenance.json` and every model card.

## 21. `ops` functions shared by the two halves of the CLI

Platform half (`ops.infra`, `ops.stage`, `ops.auth`, `ops.secrets`, `ops.suppliers`,
`ops.grants`, `ops.sourcing`, `ops.intake`, `ops.runs`, `ops.labeling`, `ops.review`,
`ops.buyers`, `ops.datasets`):

```python
ops.infra.up(ctx, components: list[str], **overrides) -> dict      # "all" expands; order core, observability, ingestion, labeling, training, analytics
ops.infra.down(ctx, components, *, include_data=False, confirm=None, stop_running=False) -> dict
ops.infra.status(ctx) -> dict ; ops.infra.plan(ctx, components) -> dict
ops.secrets.set_secret(ctx, name, value) ; ops.secrets.get_secret(ctx, name) -> str ; list_secrets ; delete_secret
ops.suppliers.add_supplier(ctx, name, profile=None) -> {"supplier_id"} ; list_suppliers ; remove_supplier ; restore_supplier
ops.grants.add_grant(ctx, supplier_id, uses, agreement_path, *, starts=None, ends=None, tiers=("private",), pooling=False, outside_raw_review=False) -> {"grant_id"}
ops.intake.create_intake(ctx, supplier_id, dataset_type, *, max_gb=20, expires_days=7) -> {"run_id", "url", "token"}
ops.intake.upload_via_link(url: str, files: list[Path], part_size=64*2**20) -> dict   # Python client of the link broker API (same calls as upload.html)
ops.runs.status(ctx, run_id) -> dict ; ops.runs.wait(ctx, run_id, until: tuple[str,...], timeout_s=3600, poll_s=15) -> dict ; ops.runs.start(ctx, run_id, from_step="parse")
ops.labeling.verify(ctx, run_id, *, workforce="auto", records=None, audit_fraction=0.02, threshold=0.8, price_usd=None) -> {"job_id", "tier", "records"}
ops.labeling.wait_job(ctx, job_id, timeout_s) -> dict ; ops.labeling.consolidate(ctx, run_id) -> dict
ops.review.export(ctx, run_id, out_dir) -> dict ; ops.review.approve(ctx, run_id, by) -> dict
ops.buyers.add_buyer(ctx, name) -> {"buyer_id"} ; ops.buyers.add_license(ctx, buyer_id, dataset_type, versions="*", uses=("training",))
ops.datasets.publish(ctx, dataset_type, version, run_ids) -> dict ; verify ; share(ctx, dataset_type, version, buyer_id, days=7) -> {"url"}
ops.datasets.export(ctx, dataset_type, version, *, profile="fireworks"|"default", split="train"|"eval", dest: str) -> dict   # dest = local dir or s3:// uri
```

Machine-learning half (`ops.models`, `ops.training`, `ops.hosting`, `ops.evaluation`,
`ops.report`, `ops.poc`):

```python
ops.models.import_model(ctx, repo, revision) -> {"s3_prefix", "provenance"}
ops.training.run(ctx, dataset, *, base, revision, instance="ml.g5.2xlarge", on_demand=False, max_hours=4, ephemeral=True, wait=True, backend="sagemaker") -> dict
ops.training.status / stop / results(ctx, trn_id) -> dict
ops.hosting.deploy(ctx, trn_id, *, engine="vllm", wait=True) -> {"deployment_id", "model", "base_url"} ; undeploy ; list_deployments ; predict ; reap
ops.evaluation.run(ctx, dataset, *, models=("tuned-fireworks", "gemini"), records=500) -> {"eval_id", ...} ; results(ctx, eval_id)
ops.report.build(ctx, *, volume, out_dir) -> dict ; ops.report.draft(ctx, report_dir, *, with_bedrock=False) -> dict
ops.poc.download / prepare / run / report / throughput
```

## 22. Analytics (change 0003, ADR 0020)

- **Names.** Glue database `refinery_<stage>` with `-` written as `_`
  (`core.analytics.database_name`); Athena workgroup `refinery-<stage>`; analyst policy
  `refinery-<stage>-analytics`; optional role `refinery-<stage>-analyst`. Terraform outputs:
  `analytics_database`, `analytics_workgroup`, `analytics_results_location`,
  `analytics_policy_arn`, `analytics_role_arn`, `analytics_queries`.
- **Schema.** `infra/stacks/analytics/tables.json` is the only definition of table names,
  columns, partition keys, zone and prefix. Terraform reads it with `jsondecode`; a test
  compares it with the rows the package writes. Every table is gzip JSON lines.
- **Partitions** (`core.analytics`), registered by `ops.analytics.sync`:

  | Table | Partition keys | Location |
  |---|---|---|
  | `ledger` | `supplier_id`, `run_id`, `batch` | `batch = prelabel` for `<sid>/<rid>/prelabel/`; `batch = <job_id>` for `<sid>/<rid>/judgments/<job_id>/` |
  | `dataset_records` | `dataset_type`, `version` | `<type>/<version>/shards/` |

  `gt/` and `final/` objects are never a partition.
- **Snapshot tables** (`core.analytics.SNAPSHOT_TABLES`): `suppliers`, `grants`, `runs`,
  `audit_events`, `labeling_jobs`, `approvals`, `training_runs`, `dataset_versions`. Each is
  one object, `core.analytics.snapshot_key(table)`, rewritten by every sync, every row
  stamped `snapshot_at`. Maps are one JSON string column (`stats_json`, `detail_json`,
  `scorecard_json`). Never copied: `secret_ct`, `kms_key_arn`, the supplier profile,
  `agreement_sha256`, and token, run-pointer, buyer, license and share items.
- **Exporter contract.** Every dataset type's exported row carries
  `metadata: {record_id, dataset_type, label, source}`; `dataset_records` joins to `ledger`
  on `metadata.record_id = record_id`.
- **Workgroup.** Configuration is enforced: results to `athena-results/` in the artifacts
  zone (SSE-S3), per-query scan limit `scan_limit_mb` (default 1024). A cancelled or failed
  query makes `refinery analytics query` exit 1 with the reason.
- **Functions.**

  ```python
  ops.analytics.sync(ctx) -> {"database", "ledger_partitions", "ledger_partitions_added", "dataset_partitions", "dataset_partitions_added", "snapshot_at", "snapshot_rows": {table: n}}
  ops.analytics.queries(ctx) -> {"workgroup", "queries": [{"name", "description", "sql"}]}
  ops.analytics.query(ctx, *, sql=None, name=None, timeout_s=300) -> {"query_id", "state", "scanned_bytes", "estimated_cost_usd", "rows"?, "truncated"?, "ok"?, "reason"?}   # at most 1,000 rows
  ```
