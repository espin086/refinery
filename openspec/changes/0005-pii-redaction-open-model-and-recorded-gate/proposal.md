# PII redaction on real AWS: an open model as the second scan, and a recall gate that records

Issues: [#20](https://github.com/espin086/refinery/issues/20),
[#22](https://github.com/espin086/refinery/issues/22),
[#25](https://github.com/espin086/refinery/issues/25),
[#27](https://github.com/espin086/refinery/issues/27). Builds on
[change 0001](../0001-platform-foundation/proposal.md). The owner asked on 2026-11-22 for one
pull request that carries the fixes, the chosen detector combination and the measurements, so
this change folder and its implementation travel together
(`.claude/rules/one-pr-per-spec.md`).

## Why

The proof of concept could not clean a record on a real AWS account, and once it could, PII
detection alone caught 80 percent of the labeled personal data. Company names, record and
employee numbers and sensitive attributes were left in the text. Three things were learned by
running it:

- The pipeline had never met real IAM. Upload links answered HTTP 403 and every stage was
  denied the supplier's control-table items.
- A second scan is needed, and an open model that runs on our own compute does the job with
  no second per-character fee.
- The 0.99 recall gate cannot govern real data. Supplier files arrive without an answer key,
  so a run of real data has nothing to be scored against, and the gate either passes it
  unmeasured or, on labeled test data, holds every run on a bar that published systems do
  not reach.

## What changes

- **Runs on real AWS.** Handlers read supplier items through the per-supplier data role; the
  link service's function URL gets the second permission Lambda requires; a failed upload
  reports its HTTP status.
- **The second scan.** The stage's `ner` setting chooses the detectors. The chosen setting is
  `comprehend+gliner`: Amazon Comprehend PII detection first, then an open GLiNER model for
  the entity types Comprehend's PII detection does not return. Two alternatives stay
  available and measured: `comprehend+entities` (a second Comprehend call, no container) and
  `comprehend+entities+gliner` (the model as a second opinion on that call).
- **A container image for the cleaning function.** The model does not fit a zip package. The
  image carries it at a pinned revision and checksum and never calls out for it.
- **Sensitive attributes** (race, religion, political view, sexual orientation) become a
  replaceable type.
- **The recall gate records instead of holding.** Where a run has ground truth, recall and
  leaked values are measured and stored on the run. By default the run is not held. Setting
  `recall_gate = enforce` restores the hold. The quality bar is established on labeled test
  sets and written down, not re-tested on data that has no labels.

## What does not change

- Raw text is still read by the de-identification stage only.
- Surrogates, secret removal and tenant isolation are as in change 0001.
- An integrity failure or a missing grant still stops a run.

## Evidence

`docs/reports/2026-11-22-pii-redaction-methodology.md` states the method and the measured
precision, recall and F1. The two longer reports beside it hold the comparisons that led to
the choice.

## Risks

- **With the gate recording only, a run with low recall proceeds to labeling.** Labelers may
  see personal data the detectors missed. The mitigation is the measured bar on labeled sets,
  a per-supplier labeled sample at onboarding, and `enforce` for any supplier that needs a
  hold.
- **The open model's publisher does not state its training data,** and its weights are a
  PyTorch pickle, pinned by checksum. Decision 45 asks for safetensors for training models.
- **The cleaning function runs near the 3,008 MB limit of a new account.**
