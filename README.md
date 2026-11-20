# refinery

Refinery turns business text into licensed training data for language models. It takes in
text a company has the right to license, removes personal information, sends the cleaned
records to human labelers, and publishes versioned JSONL datasets with lineage. It can run a
short training job on a dataset and remove the training infrastructure afterwards.

It runs serverless on AWS and is designed to cost almost nothing while idle.

**Status:** planning. No code or cloud resources exist yet.

| Read this | For |
|---|---|
| [openspec/project.md](openspec/project.md) | What the project is and the five rules every change is checked against |
| [openspec/changes/0001-platform-foundation/](openspec/changes/0001-platform-foundation/proposal.md) | The first change: proposal, design, tasks and specs |
| [docs/architecture/c4.md](docs/architecture/c4.md) | C4 diagrams: context, containers, components, deployment, run sequences |
| [docs/decisions/](docs/decisions/README.md) | Architecture decision records for each major service |

Built from [espin086/template-python-cli](https://github.com/espin086/template-python-cli).
