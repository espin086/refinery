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
    ledger.py consolidate.py publish.py sourcing.py poc_pool.py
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
  bootstrap/                state bucket, CI role (applied once, local state)
  platform/                 everything long-lived (one root module for the PoC)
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

## 10. CLI configuration

`refinery deploy` runs Terraform in `infra/platform` and writes `terraform output -json` to
`~/.refinery/<stage>.json`. Every other command builds `Settings` from that file (override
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
2. **One platform Terraform root module** instead of one per stack.
3. **Inline Map** (max concurrency 40) instead of Distributed Map.
4. **The state machine stops at `prelabeled`.** Human verification, consolidation, review,
   publish and training are CLI-driven steps, not task-token waits.
5. **Training jobs run without network isolation** so the Hugging Face container can install
   pinned libraries and pull Gemma weights from the Hub. The training stack is not created
   per run; the reaper stops overdue jobs.
6. **Bedrock pre-labels use the Converse API on demand** for PoC volume; batch inference is a
   later adapter.
