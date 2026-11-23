# What companies that anonymize data are liable for, and what they have to prove

**Date:** 2026-11-22 · **Issue:** [#34: Human labeling rests on Ground Truth, which is closed to new customers, and nothing records what a de-identification seller must prove](https://github.com/espin086/refinery/issues/34) · Research note, not legal advice. Every legal reading here
goes to counsel before a sale (decision log, open items).

## Why this note exists

Refinery's first product is de-identified business text, and every other product is built on it
([ADR 0022](decisions/0022-four-products-one-rights-chain.md)). If the data can be traced back to a
person, three things go wrong at once. The dataset is still personal data, so selling it needs a
legal basis we do not have. Calling it de-identified becomes a misleading claim. And we may be a
data broker under California law, with deletion duties. This note sets out who carries that risk and
the evidence regulators ask for, then lists what Refinery has and lacks.

**In one line:** the law does not ask for a perfect scrub. It asks that re-identification is not
reasonably likely given who receives the data and what they could use, and that you can show your
work: measured detection, a risk assessment of what remains, the key out of reach, contracts against
re-identification, and claims that match.

## 1. Who is liable, under which law

| Law | When it applies to us | What it requires or punishes | Source |
|---|---|---|---|
| **GDPR**, Recital 26 and Article 4(5) | Supplier text about people in the EU | Anonymous data is outside the law; pseudonymized data (re-identifiable with extra information) is still personal data. Fines up to EUR 20 million or 4% of worldwide turnover (Article 83). A processor that scrubs on a controller's behalf is liable for damage when it breaks its own duties or the controller's instructions (Articles 28 and 82) | Regulation (EU) 2016/679 |
| **CJEU, EDPS v SRB** (C-413/23 P, 2025-09-04) | Any transfer of pseudonymized data | Whether data is personal is judged from the recipient's side: if the recipient has no reasonable means to re-identify, it may not be personal data for them. Only a summary was read, not the judgment | [Inside Privacy](https://www.insideprivacy.com/eu-data-protection/eu-court-of-justice-clarifies-the-concept-of-personal-data-in-the-context-of-a-transfer-of-pseudonymized-data-to-third-parties/), [Clifford Chance](https://www.cliffordchance.com/insights/resources/blogs/talking-tech/en/articles/2025/09/pseudonymized-data-after-edps-v-srb.html) |
| **EDPB Guidelines 01/2025 on pseudonymisation** | Same | Adopted for consultation in January 2025; the final text and its rework after SRB are not confirmed | [EDPB](https://edpb.europa.eu/news/news/2025/edpb-adopts-pseudonymisation-guidelines-and-paves-way-improve-cooperation_en) |
| **UK ICO anonymisation guidance** (2025-03-28) | People in the UK | The "motivated intruder" test: could a competent person with the internet, and now generative AI tools, re-identify someone? | [ICO](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/data-sharing/anonymisation/how-do-we-ensure-anonymisation-is-effective) |
| **FTC Act section 5** (United States) | Any claim we make about the data | Calling data "anonymous" when it is not is deceptive. The FTC's view: hashed or pseudonymous identifiers are not anonymous, and data is anonymous only when it can never be tied back to a person. Cases cited: Nomi (2015), BetterHelp | [FTC, July 2024](https://ftc.gov/policy/advocacy-research/tech-at-ftc/2024/07/no-hashing-still-doesnt-make-your-data-anonymous) |
| **CCPA "deidentified"**, Cal. Civ. Code 1798.140(m) | People in California | Outside the law only if the business takes reasonable measures against re-identification and contractually binds recipients to the same restrictions. A public commitment not to re-identify also appears in summaries but was not confirmed in the enacted text | [Civil Code 1798.140](https://california.public.law/codes/ca_civ_code_section_1798.140) (secondary text) |
| **California Delete Act** | A business selling personal information of people it has no direct relationship with | Register as a data broker and, from 2026-08-01, pull and process deletion requests from the state's DROP platform at least every 45 days; reported fines USD 200 per request per day of non-compliance. Whether truly deidentified data falls outside was not confirmed | [CalPrivacy](https://privacy.ca.gov/drop-for-data-brokers/process-drop-requests/), [Fenwick](https://www.fenwick.com/insights/publication/dont-drop-ball-upcoming-changes-california-delete-act-five-key-steps-companies) |
| **HIPAA**, 45 CFR 164.514(b) | Only health data from a covered entity or its business associate | Two ways: Safe Harbor (remove 18 listed identifiers, dates except year among them) or Expert Determination (a qualified statistician documents that the risk is very small) | [HHS guidance](https://www.hhs.gov/hipaa/for-professionals/special-topics/de-identification/index.html) |

**Where the risk lands in practice:** on whoever sells or publishes the data and makes the claim. A
scrubbing vendor carries contract risk (indemnities and caps it negotiates) and, under GDPR, processor
liability. In our model we are the seller, so the risk is ours whoever runs the scrub (ADR 0026).

**Famous failures to learn from:** the Netflix Prize ratings were re-identified by linking them to
public IMDb reviews (Narayanan and Shmatikov, IEEE Symposium on Security and Privacy, 2008; cited from
memory, not re-read). Names were never in that data; the risk came from what remained.

## 2. What they have to prove

Across these regimes and the two standards written for it, [NIST SP 800-188](https://csrc.nist.gov/pubs/sp/800/188/final)
(2023) and [ISO/IEC 27559:2022](https://www.iso.org/standard/71677.html), the evidence comes down to six
things. The third column is Refinery's position on 2026-11-22.

| # | Proof | Expected evidence | Refinery today |
|---|---|---|---|
| 1 | **Direct identifiers are found** | Recall and precision per type, on labeled test sets, with the method written down | Have: recall 0.843 and precision 0.930 for the chosen setting, leaving out Nemotron train records (0.866 and 0.941 over all scored records) ([methodology report](../docs/reports/2026-11-22-pii-redaction-methodology.md)). Gap: the 0.99 bar is not met; the gate records instead of holding |
| 2 | **What is left cannot single a person out, link records or support inference** | A risk assessment of quasi-identifiers (job title plus city plus a rare event, a small company's only accountant), with a measured or argued risk level; a motivated-intruder test, including one run with an LLM | **Missing.** Nothing measures re-identification risk from what remains |
| 3 | **The key is gone or out of the recipient's reach** | Mapping destroyed or held apart under access control; recipients cannot obtain it | **Gap now:** the per-supplier surrogate secret never expires. Planned fix: a run-scoped mapping destroyed after each run, in the consistent-surrogates plan that follows this note |
| 4 | **Recipients are bound not to re-identify** | License terms forbidding re-identification and linkage, with audit and termination rights | Planned in the rights ledger ([ADR 0023](decisions/0023-rights-ledger.md)); clause not yet written |
| 5 | **The process is governed** | Written method, an independent reviewer or review board, re-assessment when data or recipients change, an incident plan | Partly: method and reports exist. Gap: no independent review yet |
| 6 | **Claims match the evidence** | Public and contract wording says "de-identified" with its limits, never "anonymous" without proof | Check the home page and data cards before the first sale |

For training data there is a seventh, specific to Refinery: models trained on the data must not repeat
identifiers. The memorization test in [ADR 0024](decisions/0024-selling-and-hosting-models.md) covers it.

## 3. What this means for the plan

- **Proof 2 is the largest gap**, and it is the one a buyer's counsel will ask about first. It needs
  its own change: a quasi-identifier inventory per dataset type, a re-identification test on the PoC
  data (including an LLM acting as the motivated intruder), and a stated risk threshold.
- **Proof 3 is fixed by the planned consistent-surrogates change** (not yet written), which is why its run-scoped mapping matters legally, not only for data
  quality: after SRB, a recipient who cannot reach the key has the strongest case that the data is not
  personal data for them.
- **The outside review** is the evidence for proof 5 and the closest equivalent to
  HIPAA's Expert Determination for non-health data. No published price was found; get quotes.
- **Questions for counsel** (added to the decision log): does data cleaned this way fall outside the
  Delete Act; what license clause satisfies the CCPA's recipient duty; and how SRB applies when the
  buyer is a model developer with web-scale data to link against.
