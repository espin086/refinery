<p align="center">
  <img src="docs/assets/banner.svg" alt="refinery: licensed business text in, clean labeled training data out" width="100%">
</p>

**Turns the business text a company has the right to license into privacy-cleaned, labeled training data for language models, with a record of where every record came from and what it may be used for.**

[![CI](https://github.com/espin086/refinery/actions/workflows/ci.yml/badge.svg)](https://github.com/espin086/refinery/actions/workflows/ci.yml)
[![CodeQL](https://github.com/espin086/refinery/actions/workflows/codeql.yml/badge.svg)](https://github.com/espin086/refinery/actions/workflows/codeql.yml)
[![License](https://img.shields.io/github/license/espin086/refinery)](https://github.com/espin086/refinery/blob/main/LICENSE)

## Why it matters

Companies hold years of support tickets and documents that could train useful models, but they cannot
hand that text to an AI developer: it is full of customer names, emails and account numbers, and nobody
can prove the company had the right to sell it. AI developers have the opposite worry. They cannot use
data whose origin and permitted uses are unknown. Refinery sits between the two. It removes personal
information, has people check a labeled sample, and ships a versioned dataset together with its rights
record, so the supplier can show what was removed and the buyer can show where every record came from.

## What you can do with it

| You want to | refinery gives you |
|---|---|
| Accept a supplier's text without installing anything on their side | A one-time upload link per supplier, with a signed rights grant (allowed uses, start date, agreement file) recorded first |
| Remove personal data before anyone sees the text | Three layers of cleaning: pattern rules, Amazon Comprehend, and an open model as a second scan. On 3,546 labeled public synthetic test records, at least 93 percent of replaced items were personal data (precision 0.930, a lower bound) and 84 percent of personal items were caught (recall 0.843) |
| Get labels without labeling everything by hand | A model pre-labels every record; records below a confidence threshold, plus a verification sample, go to people on a private, vendor or public workforce |
| Let the supplier sign off before anything ships | A review package with a sample and scorecard, and a recorded approval, before a dataset version is published |
| Hand a buyer a dataset they can trust | Versioned JSONL datasets (`support-tickets@2026.12.1`), licensed per buyer and per use, with lineage back to the source run |
| Find out whether a small model trained on the data is good enough | A command that fine-tunes Gemma on a published version, and a report that compares it with Gemini and Claude on quality and cost |
| Keep the bill near zero when nothing is running | A pay-per-use serverless design, one command to bring each component up or down, and budget alerts |

## See it in action

Measured on a real AWS account on 2026-11-22: the cleaning step scored against labeled public synthetic
records standing in for two suppliers. No real supplier's data has been scored. The first row leaves out one public dataset's train split, because an open model may have
trained on it. Precision is a lower bound, because the test labels do not mark everything that is personal.

| Records scored | Precision | Recall (span) | F1 |
|---|---|---|---|
| 3,546 records, 30,331 labeled items | 0.930 | 0.843 | 0.867 |
| 5,345 records, 43,538 labeled items | 0.941 | 0.866 | 0.882 |

Method, setting and raw numbers: [PII redaction report](docs/reports/2026-11-22-pii-redaction-methodology.md).
A separate local labeling comparison on 3,080 Banking77 test records scored a LoRA-tuned Gemma at 0.814
accuracy against 0.821 for zero-shot Claude Sonnet; the raw files are in the
[bake-off results](docs/reports/2026-11-23-banking77-bakeoff/README.md). Mock-ups of the supplier, buyer,
labeler and operator views are in [`site/mockups/`](site/mockups/index.html).

## Get started

You need Python 3.12, Terraform, and an AWS profile with Bedrock access and SageMaker quota
([runbook 00](docs/runbooks/00-aws-account-setup.md) covers account setup). Set `AWS_PROFILE` first.

```bash
python3.12 -m venv .venv && .venv/bin/python -m pip install -e ".[dev,poc]"
refinery doctor                       # checks tools, identity, Bedrock and quotas
refinery infra up all --region us-west-2 --prelabel-model <bedrock id> --alert-email you@example.com
refinery poc download && refinery poc prepare && refinery poc run --auto --train
refinery infra down all               # everything except data; add --include-data to delete it
```

`poc run --auto` plays the supplier and the labelers on public synthetic data, so it needs no real
customer. The guided run, where you act as the people, is in
[runbook 07](docs/runbooks/07-poc-end-to-end.md).

## How it works

A supplier uploads through a signed link. Raw text lands in a quarantine zone encrypted with that
supplier's own key, and only the cleaning step reads it. Cleaned records move to a clean zone, get model
pre-labels, then human labels, and the supplier approves a sample before a dataset version is published.

```mermaid
flowchart LR
    S[Supplier upload link] --> Q[Quarantine zone, per-supplier key]
    Q --> C[PII cleaning: rules, Comprehend, open model]
    C --> G[Recall check, recorded]
    G --> P[Model pre-labels]
    P --> H[Human labeling]
    H --> A[Supplier review and approval]
    A --> D[Versioned JSONL dataset]
    D --> B[Buyer license and download]
    D --> T[Optional Gemma fine-tune and evaluation]
```

**Built with**

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Typer](https://img.shields.io/badge/Typer-000000?logo=typer&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?logo=pydantic&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-232F3E)
![Terraform](https://img.shields.io/badge/Terraform-844FBA?logo=terraform&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Ruff](https://img.shields.io/badge/Ruff-D7FF64?logo=ruff&logoColor=black)
![pre-commit](https://img.shields.io/badge/pre--commit-FAB040?logo=pre-commit&logoColor=black)
![OpenSpec](https://img.shields.io/badge/OpenSpec-444444)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

## Status and roadmap

In development: version 0.1.0, not yet released. The ingestion and cleaning pipeline has run on a real AWS
account (the cleaning measurements above, and the fixes recorded in the [changelog](CHANGELOG.md)). The
proof of concept uses public synthetic data, not a real supplier's.

Not done yet, each tracked as an OpenSpec change or decision record:

- **Training and evaluation on AWS.** The `train`, `eval` and `report` commands exist but have not run end to end in a real account.
- **Claude comparison through Bedrock.** Access to Claude is still denied in the proof-of-concept AWS account, so Claude was scored through its command line locally.
- **Business-model bake-off.** Whether a Gemma model trained on a business's own data matches Claude on quality at lower cost is being measured ([change 0006](openspec/changes/0006-business-model-bake-off/proposal.md)). Local results are in the bake-off report above.
- **Selling trained models and hosted model access.** Planned, not built ([ADR 0024](context-lake/decisions/0024-selling-and-hosting-models.md)).
- **Real supplier data.** Real data has no answer key, so cleaning quality is set on labeled test sets, and the recall check records its result instead of holding a run unless a stage sets `recall_gate = enforce`.

Every number and API detail that only a real account can confirm is listed in the runbooks.

## For developers

### Command line

One Typer app, `refinery`, installed by `pyproject.toml`. Run `refinery --help` for the groups; the main ones:

| Group | Does |
|---|---|
| `doctor`, `auth`, `secrets` | Check tools, identity, Bedrock and quotas; wrap the AWS CLI; store evaluation keys |
| `infra`, `stage`, `env` | Bring components up and down; create and delete stages |
| `supplier`, `grant`, `intake`, `runs` | Onboard a supplier, record a rights grant, upload, follow and rerun a run |
| `label`, `review`, `sourcing` | Run labeling on a workforce, export and approve the supplier review, choose a labeling source |
| `dataset`, `buyer`, `license` | Publish a versioned dataset, add a buyer, license a dataset |
| `model`, `train`, `fireworks`, `eval`, `report` | Import a pinned base model, fine-tune Gemma, host and evaluate it, report cost and value |
| `analytics`, `poc` | Athena queries over the label ledger; the public-data proof of concept |

Dataset types are plugins in `src/refinery/dataset_types/`: `support-tickets` and `business-documents`.

### Layout

| Path | What it is |
|---|---|
| `src/refinery/core/` | Pure logic: detectors, surrogates, recall, ledger, publishing. No I/O; `tests/architecture/` enforces it |
| `src/refinery/cli/`, `aws/`, `handlers/` | Thin adapters: the command line, boto3 clients, and Lambda entry points |
| `src/refinery/dataset_types/` | One folder per dataset type: parsers, policy, labeling, exporter |
| `src/refinery/training/` | Entry point that runs inside the SageMaker training container |
| `infra/` | Terraform: `bootstrap/`, one root module per component under `stacks/` (core, observability, ingestion, labeling, training, analytics), shared `modules/`, the Step Functions definition. See [infra/README.md](infra/README.md) |
| `site/` | Static mock-ups of the supplier, buyer, labeler and operator views |
| `context-lake/` | Architecture decision records, C4 diagrams, research notes and the decision log |
| `openspec/` | The project rules and every change as proposal, design, tasks and specs |

### Docs

| Read this | For |
|---|---|
| [docs/runbooks/](docs/runbooks/00-aws-account-setup.md) | Step by step: account setup, deploy, upload as a customer, cleaning, labeling, publish, training, hosting, evaluation, cost report, teardown. Follow 00 to 09 in order for the full path |
| [docs/dev/CONTRACTS.md](docs/dev/CONTRACTS.md) | Build contracts: names, schemas, safety rules, CLI surface |
| [openspec/project.md](openspec/project.md) | What the project is and the six rules every change is checked against |
| [openspec/changes/0001-platform-foundation/](openspec/changes/0001-platform-foundation/proposal.md) | The first change: proposal, design, tasks and specs |
| [context-lake/decision-log.md](context-lake/decision-log.md) | Every decision so far, newest first |
| [context-lake/architecture/c4.md](context-lake/architecture/c4.md) | C4 diagrams: context, containers, components, deployment, run sequences |
| [context-lake/decisions/](context-lake/decisions/README.md) | Architecture decision records for each major service |

Proof of concept: [the public dataset chosen and how each stage is scored](context-lake/2026-11-19-poc-dataset-candidates.md).
Market reference: [what an existing operating-data broker promises suppliers](context-lake/2026-11-19-market-reference-operating-data-broker.md).

### Testing and checks

`make check` is the pull request gate: ruff, mypy, offline pytest with an 85 percent coverage floor, and
`openspec validate --all`. CI also builds the package and the Docker image, scans the image and the
dependencies, and runs CodeQL. Tests marked `network`, `aws` or `browser` need a network, a real AWS
account or Playwright; deselect them with `-m "not network"` and similar.

### Working on it

Every change starts with a GitHub issue, then a planning pull request holding an OpenSpec change, then
the implementation pull request. Read [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). The
six rules, including zero idle cost, the PII boundary and tenant isolation, are in
[openspec/project.md](openspec/project.md). Releases follow [docs/RELEASING.md](docs/RELEASING.md);
security reports follow [SECURITY.md](SECURITY.md). The project was started from
[espin086/project-template](https://github.com/espin086/project-template), and a workflow pulls template
fixes into it.

## License

MIT, see [LICENSE](LICENSE).
