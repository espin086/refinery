# Context lake

Project context that is not software lives here: the durable record of why the code looks
the way it does, kept next to the code but outside the package. The layout follows
[espin086/template-python-cli](https://github.com/espin086/template-python-cli).

| Folder or file | Holds |
|---|---|
| [decision-log.md](decision-log.md) | Every decision so far, newest first, who made it and where its reasoning lives |
| [architecture/c4.md](architecture/c4.md) | C4 diagrams: context, containers, components, deployment, run sequences |
| [decisions/](decisions/README.md) | Architecture decision records, one per major service choice |
| [2026-11-19-poc-dataset-candidates.md](2026-11-19-poc-dataset-candidates.md) | Public datasets considered for the proof of concept, the one chosen and how each stage is scored with it |
| `runbooks/` (added with the observability tasks) | One page per alert: what it means and what to do first |
| [2026-11-19-market-reference-operating-data-broker.md](2026-11-19-market-reference-operating-data-broker.md) | What an existing operating-data broker promises suppliers, with the firm's name removed, and what that means for this design |
| [2026-11-23-labeling-bakeoff-local-results.md](2026-11-23-labeling-bakeoff-local-results.md) | Banking77 labeling bake-off: trained and untrained open models, Claude Haiku and Sonnet, vector search and human labelers, with cost per label and what it means for who should train a model |
| [2026-11-22-anonymization-liability-and-proof.md](2026-11-22-anonymization-liability-and-proof.md) | Who is liable when de-identified data is re-identified, the six things regulators and standards ask a company to prove, and where Refinery stands on each |

## Conventions

One topic per file, Markdown, lowercase kebab-case names, dated when the content is
time-bound. Link a page from the OpenSpec proposal that relies on it instead of copying its
text. No secrets, credentials or supplier data. Market material from third parties is
summarized in our own words with the firm, its partners and its people removed.
