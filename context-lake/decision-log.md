# Decision log

Every decision about Refinery so far, newest first. "Owner" means the owner decided it in
review; "Proposed" means the plan proposes it in an ADR and it is accepted when the planning
pull request merges. Each row links the record that holds the reasoning and the rejected
options.

| # | Date | Decision | Decided by | Record |
|---|---|---|---|---|
| 61 | 2026-11-22 | Human labels are treated as an investment: the fixed audit repays itself through the labeled-tier price, the classifier it trains and a gold set reused across archives | Owner asked, plan proposes | [ADR 0027](decisions/0027-human-labeling-after-the-clouds-left.md) |
| 60 | 2026-11-22 | Human labeling moves off Ground Truth to a self-hosted Label Studio in the clean-zone account; labelers from a contracted company sign in to it; the public crowd tier is removed | Owner asked, plan proposes | [ADR 0027](decisions/0027-human-labeling-after-the-clouds-left.md) |
| 59 | 2026-11-22 | Human labeling is a fixed audit sample per dataset (2,401 records, two people each), bought from a vendor workforce; Mechanical Turk is closed and leaves the tiers | Owner asked, plan proposes | [ADR 0026](decisions/0026-economics-of-deidentification-and-labeling.md) |
| 58 | 2026-11-22 | De-identification stays in-house; it is not sold as a service until an outside review and three suppliers, and then as clean-room software in the customer's account | Owner asked, plan proposes | [ADR 0026](decisions/0026-economics-of-deidentification-and-labeling.md) |
| 57 | 2026-11-22 | Batch inference for small tuned models runs on SageMaker Batch Transform; a live API runs on a SageMaker real-time endpoint with one adapter per customer, only while a paid license covers it | Owner asked, plan proposes | [ADR 0025](decisions/0025-train-on-business-data-labeler-first.md) |
| 56 | 2026-11-22 | The tuned model is scored against Claude Opus 5.5 as the quality ceiling and Claude Haiku 5.5 as the cost bar, each zero-shot and few-shot | Owner asked, plan proposes | [ADR 0025](decisions/0025-train-on-business-data-labeler-first.md) |
| 55 | 2026-11-22 | Banking77 is the primary labeled business test and Bitext customer support the second; non-commercial datasets are not used | Proposed | [ADR 0025](decisions/0025-train-on-business-data-labeler-first.md) |
| 54 | 2026-11-22 | The first model trained on business data is a labeler; a chatbot follows as phase 2 | Owner asked, plan proposes | [ADR 0025](decisions/0025-train-on-business-data-labeler-first.md) |
| 53 | 2026-11-21 | The supplier approves only its cleaned data; we approve a model's release, and the approval is recorded | Owner | [ADR 0024](decisions/0024-selling-and-hosting-models.md) |
| 52 | 2026-11-21 | Labeled data is its own channel with its own revenue share, separate from clean data, because labeling is value we add | Owner | [ADR 0023](decisions/0023-rights-ledger.md) |
| 51 | 2026-11-21 | Hosted models run on Fireworks because it is cheapest, behind our own endpoint in our AWS account; buyers see only Refinery, and a model can be sold back to the supplier whose data trained it | Owner | [ADR 0024](decisions/0024-selling-and-hosting-models.md) |
| 50 | 2026-11-21 | Models are released through a gate with a memorization test; weights go by signed links; hosted models sit behind our own metering gateway, on Fireworks first and Bedrock when confirmed; an hourly deployment exists only while a license covers it | Owner asked, plan proposes | [ADR 0024](decisions/0024-selling-and-hosting-models.md) |
| 49 | 2026-11-21 | A rights ledger: grants carry a right per channel, what may be sold is computed from lineage, and licenses, deliveries and usage are records | Owner asked, plan proposes | [ADR 0023](decisions/0023-rights-ledger.md) |
| 48 | 2026-11-21 | The business sells four products, not only data: clean data, labeled data, model weights and hosted model access, each to several buyers | Owner | [ADR 0022](decisions/0022-four-products-one-rights-chain.md) |
| 47 | 2026-11-21 | Pre-label model is chosen per task: start on the smallest LLM that passes, move to a small classifier once labels exist and it wins a bake-off on the PoC data | Owner asked, plan proposes | [ADR 0021](decisions/0021-pre-labels-classifier-models-vs-llms.md) |
| 46 | 2026-11-21 | Query datasets, the label ledger and run history together in Athena, with saved queries as dashboards and nothing billed while idle | Owner asked, plan proposes | [ADR 0020](decisions/0020-analytics-on-athena.md) |
| 45 | 2026-11-20 | Only official model files are used: allowlisted publishers, pinned commits, safetensors only, no remote code, checksums against the Hub, one verified copy in S3 with provenance | Owner | CONTRACTS section 20 |
| 44 | 2026-11-20 | Hosting on Fireworks runs a vLLM container (bring-your-own container with vLLM settings), with Fireworks' own engine as a fallback | Owner | [ADR 0017](decisions/0017-training-on-sagemaker-spot-hosting-on-fireworks.md), CONTRACTS section 16 |
| 43 | 2026-11-20 | Static mock-ups of the supplier, buyer, labeler and operator views live in `site/mockups/` | Owner | `site/mockups/index.html` |
| 42 | 2026-11-20 | An end-to-end report shows the cost to clean, label, train and serve, the Fireworks versus Gemini serving cost at measured throughput, and the savings, with accuracy beside each | Owner | [ADR 0018](decisions/0018-evaluation-frontier-comparison-and-cost-report.md) |
| 41 | 2026-11-20 | The tuned model is scored against known answers and compared with Gemini (`gemini-3.8-flash`) on the same records; LLM-as-a-judge on Bedrock is optional for generative tasks | Owner asked, plan proposes | [ADR 0018](decisions/0018-evaluation-frontier-comparison-and-cost-report.md) |
| 40 | 2026-11-20 | Train on SageMaker spot ephemerally, keep the model in S3, host on Fireworks; Fireworks training is a backend where Fireworks supports the base model | Owner (Fireworks), plan (split, because Fireworks cannot fine-tune Gemma 4 E4B) | [ADR 0017](decisions/0017-training-on-sagemaker-spot-hosting-on-fireworks.md) |
| 39 | 2026-11-20 | Gemini and Fireworks API keys live in SSM Parameter Store SecureString parameters, entered at a hidden prompt | Owner asked, plan proposes | [ADR 0018](decisions/0018-evaluation-frontier-comparison-and-cost-report.md) |
| 38 | 2026-11-20 | The CLI uses the AWS CLI's profiles and SSO; `refinery aws` runs the AWS CLI against the stage | Owner | [ADR 0019](decisions/0019-cli-safety-aws-cli-integration-and-component-lifecycle.md) |
| 37 | 2026-11-20 | Destructive CLI actions are classified and guarded: prompts, typed stage name for data loss, protected stages, wrong-account and running-work guards, dry run, backup, audit | Owner | [ADR 0019](decisions/0019-cli-safety-aws-cli-integration-and-component-lifecycle.md) |
| 36 | 2026-11-20 | The CLI deploys and tears down each component on its own (core, observability, ingestion, labeling, training) and throwaway test stages | Owner | [ADR 0019](decisions/0019-cli-safety-aws-cli-integration-and-component-lifecycle.md) |
| 35 | 2026-11-20 | The 5,000 human labels come from a combined support pool of 5,882: 909 Nemotron tickets, 1,715 Gretel English tickets and logs, 758 Nemotron complaints and 2,500 Bitext requests, labeled by issue category; ticket data alone holds only 2,624 | Plan proposes after counting | [PoC dataset note](2026-11-19-poc-dataset-candidates.md) |
| 34 | 2026-11-20 | In-house or outsourced redaction and labeling are settings per supplier and per run, chosen from registries and capped by the grant | Owner | [ADR 0016](decisions/0016-outsourcing-redaction-and-labeling.md), sourcing spec |
| 33 | 2026-11-20 | The proof run must produce at least 5,000 human-labeled records: 500 by the owner as the audit set, the rest through Mechanical Turk on the synthetic public data | Owner set the 5,000; split proposed by the plan | [PoC dataset note](2026-11-19-poc-dataset-candidates.md) |
| 32 | 2026-11-20 | Redaction and labeling can be outsourced: an independent party may run the clean room in its own AWS account; labeling routes by tier (private, vendor, Mechanical Turk for low-expertise tasks on cleaned excerpts) within each supplier's grant | Owner asked, plan proposes | [ADR 0016](decisions/0016-outsourcing-redaction-and-labeling.md) |
| 31 | 2026-11-20 | Suppliers upload by opening a link in a browser and choosing files; data goes straight into our own S3 bucket and they install nothing. A script stays optional for very large archives | Owner | [ADR 0014](decisions/0014-supplier-intake-by-signed-links.md) |
| 30 | 2026-11-20 | Tenant isolation is project rule 6: the supplier is the boundary, enforced by addressing, a key per supplier, a per-shard data role and process rules, proven by a two-supplier canary test | Owner asked, plan proposes | [ADR 0015](decisions/0015-tenant-isolation.md) |
| 29 | 2026-11-20 | One link broker issues short-lived signed links for supplier uploads and buyer downloads, made at the moment of use | Owner asked, plan proposes | [ADR 0014](decisions/0014-supplier-intake-by-signed-links.md) |
| 28 | 2026-11-20 | Draft the questions for a privacy lawyer; nothing real is ingested before counsel answers | Owner | Brief kept in the owner's notes, not in this repo |
| 27 | 2026-11-20 | Track the build on one Kanban card linked to issue #1 | Owner | Owner's board |
| 26 | 2026-11-20 | Delivery to buyers by time-limited signed download links from our bucket | Owner | [design, Delivery](../openspec/changes/0001-platform-foundation/design.md) |
| 25 | 2026-11-20 | The owner labels the proof run's 500-record audit set (amended by 33); then 2 to 3 contractors under NDA before real supplier data; no vendor team | Owner | [design, decisions table](../openspec/changes/0001-platform-foundation/design.md) |
| 24 | 2026-11-20 | The clean room stays in the same AWS account until a supplier asks for an independent party | Owner | [ADR 0005](decisions/0005-pii-removal-open-source-detectors.md) |
| 23 | 2026-11-20 | Pre-labels by a mid-size Claude model on Amazon Bedrock, exact model chosen by a cost and accuracy test; a model may read cleaned text | Owner | [ADR 0006](decisions/0006-labeling-on-aws-services.md) |
| 22 | 2026-11-20 | Support tickets are the first real dataset type; the proof run uses business documents | Owner | [design, decisions table](../openspec/changes/0001-platform-foundation/design.md) |
| 21 | 2026-11-20 | 99 percent recall is the working gate for the proof run; the contract figure waits for a measurement on real data | Owner | [ADR 0005](decisions/0005-pii-removal-open-source-detectors.md) |
| 20 | 2026-11-20 | `gemma-4-E4B-it` for the first training run | Owner | [ADR 0013](decisions/0013-gemma-fine-tuning-on-aws.md) |
| 19 | 2026-11-20 | AWS region `us-west-2` (Oregon) | Owner | [ADR 0001](decisions/0001-aws-serverless-zero-idle-cost.md) |
| 18 | 2026-11-19 | Prove the whole path on the public synthetic dataset `nvidia/Nemotron-PII` before any real data | Owner asked, plan proposes | [PoC dataset note](2026-11-19-poc-dataset-candidates.md) |
| 17 | 2026-11-19 | Train Gemma models: QLoRA adapters on SageMaker, weights imported once, base against tuned evaluation | Owner | [ADR 0013](decisions/0013-gemma-fine-tuning-on-aws.md) |
| 16 | 2026-11-19 | Terraform for all infrastructure | Owner | [ADR 0002](decisions/0002-infrastructure-as-code-terraform.md) |
| 15 | 2026-11-19 | Observability and alerting on CloudWatch; record text never in telemetry; urgent and notice alerts with runbooks | Owner asked, plan proposes | [ADR 0012](decisions/0012-observability-and-alerting.md) |
| 14 | 2026-11-19 | Labels live in an append-only S3 ledger; DynamoDB holds only per-job pointers | Owner asked, plan proposes | [ADR 0011](decisions/0011-label-store-s3-ledger.md) |
| 13 | 2026-11-19 | Throughput targets: 1 GB in 15 minutes, 100 GB in 4 hours, a quotable sample in 1 hour; sized by formula | Owner asked, plan proposes | [ADR 0010](decisions/0010-throughput-targets-and-scaling.md) |
| 12 | 2026-11-19 | Labeling on AWS services: a model pre-labels everything, people verify a slice | Owner asked, plan proposes | [ADR 0006](decisions/0006-labeling-on-aws-services.md) |
| 11 | 2026-11-19 | Learn from a competitor's supplier deck, recorded with the firm's name removed | Owner | [market reference](2026-11-19-market-reference-operating-data-broker.md) |
| 10 | 2026-11-19 | A rights gate before every run, supplier approval before publish, an append-only audit trail | Proposed | [ADR 0009](decisions/0009-rights-gate-keys-and-audit.md) |
| 9 | 2026-11-19 | Ephemeral training on SageMaker training jobs with managed Spot and a reaper | Proposed | [ADR 0008](decisions/0008-ephemeral-training-sagemaker-spot.md) |
| 8 | 2026-11-19 | Dataset types are plugins; immutable JSONL versions with card, scorecard and manifests | Proposed | [ADR 0007](decisions/0007-dataset-type-plugins-and-jsonl.md) |
| 7 | 2026-11-19 | PII removal with open-source detectors in our own compute, consistent surrogates, a recall gate | Proposed | [ADR 0005](decisions/0005-pii-removal-open-source-detectors.md) |
| 6 | 2026-11-19 | Event-driven pipeline: EventBridge, SQS, Step Functions, Lambda, Fargate Spot for overflow | Proposed | [ADR 0004](decisions/0004-event-driven-orchestration.md) |
| 5 | 2026-11-19 | S3 data zones with a key per supplier on raw data, DynamoDB on-demand control table | Proposed | [ADR 0003](decisions/0003-s3-zones-and-dynamodb-control-plane.md) |
| 4 | 2026-11-19 | Serverless with zero idle cost, enforced by a test on the infrastructure plan | Owner asked, plan proposes | [ADR 0001](decisions/0001-aws-serverless-zero-idle-cost.md) |
| 3 | 2026-11-19 | Plan before code: OpenSpec guidelines, C4 diagrams and an ADR per major service | Owner | [project.md](../openspec/project.md) |
| 2 | 2026-11-19 | Build from the owner's `template-python-cli` repository and its OpenSpec-gated workflow | Owner | [project.md](../openspec/project.md) |
| 1 | 2026-11-19 | AWS as the cloud, for a low-cost serverless platform that removes PII, collects human labels, saves JSONL and trains models on short-lived infrastructure | Owner | [ADR 0001](decisions/0001-aws-serverless-zero-idle-cost.md) |

## Still open

| Question | Settled by |
|---|---|
| The recall figure to put in a contract | A measurement on a real supplier sample |
| The pre-label model for each task: which LLM, or a classifier | The bake-off in [ADR 0021](decisions/0021-pre-labels-classifier-models-vs-llms.md) |
| Whether to sell datasets that pool several suppliers | Owner and co-founders |
| Link broker limits: link lifetime for the slowest download, and whether a web firewall is needed | Tasks 3.4 and 6.3 |
| Counsel's answers on the rights chain and data broker registration | Privacy lawyer |
| Whether de-identified data cleaned with a destroyed mapping is outside the California Delete Act, which license clause meets the CCPA recipient duty, and how EDPS v SRB applies to a model developer as buyer | Counsel, before the first sale ([research note](2026-11-22-anonymization-liability-and-proof.md)) |
| What contracts, SOC 2 scope and insurance a de-identification service would need | Counsel, before ADR 0026 point 6 is reopened |
| Whether model weights are a derivative of the training data, what a supplier may revoke after weights are delivered, and liability for a hosted model's output | Counsel, before a real grant uses a model channel |
| Open questions in change 0004's design (default wind-down, pricing a supplier's purchase of its own model) | Owner |
| How buyer contracts describe subprocessors without naming the host, and whether Fireworks' terms allow reselling under our name | Counsel, before the first hosted sale |
| Whether Bedrock Custom Model Import accepts Gemma, and its rate | Task 4.1 of change 0004 |
| Whether Anthropic's terms allow training a model on Claude-generated labels (ADR 0025 decision 6) | Counsel, before any Claude-labeled training set |
| Claude access for the bake-off while Bedrock is denied in the `poc` account | Owner |
| Whether a paying customer exists for a live API before an endpoint runs | Owner |
