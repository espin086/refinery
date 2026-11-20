# refinery

Refinery turns business text into licensed training data for language models. It takes in
text a company has the right to license, removes personal information, pre-labels every record with a
model and has people verify a slice, and publishes versioned JSONL datasets with lineage. It can fine-tune a
Gemma model on a dataset to prove its value and remove the training infrastructure afterwards.

It runs serverless on AWS, is provisioned with Terraform, and is designed to cost almost
nothing while idle.

**Status:** planning. No code or cloud resources exist yet.

| Read this | For |
|---|---|
| [openspec/project.md](openspec/project.md) | What the project is and the six rules every change is checked against |
| [openspec/changes/0001-platform-foundation/](openspec/changes/0001-platform-foundation/proposal.md) | The first change: proposal, design, tasks and specs |
| [context-lake/decision-log.md](context-lake/decision-log.md) | Every decision so far, newest first |
| [context-lake/architecture/c4.md](context-lake/architecture/c4.md) | C4 diagrams: context, containers, components, deployment, run sequences |
| [context-lake/decisions/](context-lake/decisions/README.md) | Architecture decision records for each major service |

Proof of concept: [the public dataset chosen and how each stage is scored](context-lake/2026-11-19-poc-dataset-candidates.md).

Market reference: [what an existing operating-data broker promises suppliers](context-lake/2026-11-19-market-reference-operating-data-broker.md).

Built from [espin086/template-python-cli](https://github.com/espin086/template-python-cli).
