# Tasks

One pull request for the implementation (`.claude/rules/one-pr-per-spec.md`), after this
plan merges. Tests named here are the proof. Every task that creates AWS resources names how
they are destroyed.

## 0. Plan

- [x] 0.1 Issue [#10](https://github.com/espin086/refinery/issues/10), this change folder,
      ADRs 0022 to 0024, C4 and `project.md` updates.
- [ ] 0.2 Owner answers the open questions in `design.md` (question 4 answered 2026-11-21).
- [ ] 0.3 Counsel reviews the channel list and terms before a real grant uses a model channel.
- [ ] 0.4 Planning PR merged by the maintainer.

## 1. Rights on grants

- [ ] 1.1 `core/rights.py`: channel terms model, `effective`, `may_license`, the affected-set
      computation. Proof: `tests/core/test_rights.py` (known answers for one supplier, pooled
      suppliers, `data` without `labeled-data`, a missing channel, a denied buyer, exclusivity, earliest end, strictest
      `on_end`, revenue share by record count).
- [ ] 1.2 Grant item gains `rights`; `refinery grant add --channel`; migration of `training`
      to `data`, `labeled-data` and `train`; change 0001's governance, dataset-export, training-jobs and
      cost-controls text amended; CONTRACTS sections 4 and 7. Proof:
      `tests/ops/test_grants_rights.py`, `tests/aws/test_control.py` (old grants still read).
- [ ] 1.3 Re-point `dataset publish`, `dataset share` and `train run` at the channel check.
      Proof: `tests/ops/test_rights_gates.py` (publish refused when a tier is not granted;
      training refused without `train`).

## 2. Assets, licenses and the ledger

- [ ] 2.1 Asset records written at publish and at model release, with lineage. Proof:
      `tests/ops/test_assets.py`.
- [ ] 2.2 `refinery rights check` and `refinery rights impact`. Proof:
      `tests/ops/test_rights_commands.py`, `tests/cli/test_rights_commands.py`.
- [ ] 2.3 Licenses by asset and channel, exclusivity clash, old licenses migrated, and a
      buyer record that can be linked to a supplier (selling a model back to the business
      whose data trained it). Proof: `tests/ops/test_licenses.py`.
- [ ] 2.4 Delivery records on every share; `refinery ledger statement`. Proof:
      `tests/ops/test_ledger_statement.py` (revenue and supplier share known answer).
- [ ] 2.5 Ending a right: daily sweep, affected set, license state changes, a recorded
      notice to each hosted-model buyer, urgent alert and
      runbook `rights-ended-with-live-products`. Proof: `tests/ops/test_rights_ending.py`,
      `tests/infra/test_policies.py` (alarm count stays at most 20). Destroy:
      `refinery infra down ingestion`.
- [ ] 2.6 Analytics tables and saved queries for assets, licenses, deliveries and usage
      ("what can we sell", "what do we owe"). Proof: `tests/infra/test_analytics_stack.py`,
      `tests/core/test_analytics.py`. Destroy: `refinery infra down analytics`.
- [ ] 2.7 Scorecard for labeled versions: share and accuracy per label. Proof:
      `tests/core/test_consolidate_publish_sourcing.py`, `tests/ops/test_pipeline.py`.

## 3. Models as products

- [ ] 3.1 Measure the memorization test on the PoC model and fix its sample size and
      threshold. PoC measure: reproduction rate and detector hits on the PoC Gemma adapter,
      recorded in the PoC report.
- [ ] 3.2 `refinery model release`: rights, base license, memorization test, our recorded
      approval (no supplier approval), immutable
      versioned copy under `model_key`. Proof: `tests/ops/test_model_release.py`,
      `tests/core/test_keys.py`.
- [ ] 3.3 `refinery model share`: weights by signed links against a `model-weights` license.
      Proof: `tests/ops/test_model_share.py`, `tests/handlers/test_link_broker.py`.

## 4. Hosting for buyers

- [ ] 4.1 Spike: import the PoC adapter into Bedrock Custom Model Import and record whether
      Gemma is accepted, the cold start and the rate. Destroy: delete the imported model.
- [ ] 4.2 `HostingBackend` port with both modes; Fireworks adapter extended. Proof:
      `tests/ops/test_hosting_modes.py` (stubbed client).
- [ ] 4.3 `hosting` stack: gateway function URL, reaper, two alarms. Proof:
      `tests/infra/test_hosting_stack.py` (no hourly-billed resource, no S3 permission on
      the gateway), `tests/handlers/test_gateway.py` (unknown key, ended license, rights
      ended, counts written, no prompt text logged, and no provider name, model id, header,
      request id or URL in any success, stream or error response). Destroy: `refinery infra down hosting`.
- [ ] 4.4 `refinery host deploy`, `undeploy`, `key create`, `key revoke`, `usage`; a
      deployment refuses without a covering license; reaper removes unlicensed deployments;
      runbooks `unlicensed-deployment` and `hosted-model-errors`. Proof:
      `tests/ops/test_host_commands.py`. Destroy: `refinery host undeploy`.
- [ ] 4.5 Bedrock adapter, if 4.1 passes. Proof: `tests/ops/test_hosting_bedrock.py`.
      Destroy: `refinery host undeploy`.

## 5. Proof on the PoC data

- [ ] 5.1 `refinery poc run` extended: one supplier grants all channels and one grants
      `data` only; the report shows the second supplier's records blocked from the model
      products, one weights delivery, one hour of hosted use and the statement. PoC measure:
      zero sales through an ungranted channel.

## 6. What each buyer persona was missing

- [ ] 6.1 Fixed held-back test set: `metadata.split` on every line from the record id hash,
      split counts in the manifest, training and evaluation read their own side; CONTRACTS
      section 8. Proof: `tests/core/test_split.py` (stable across versions, known answer),
      `tests/ops/test_pipeline.py`.
- [ ] 6.2 `refinery dataset sample`: fixed sample, rights check, `sample` delivery record.
      Proof: `tests/ops/test_dataset_sample.py` (same records for two buyers, size cap,
      refused without the right).
- [ ] 6.3 `updates_until` on licenses; later versions deliverable until that date; recorded
      notice on a new release. Proof: `tests/ops/test_license_updates.py`.
- [ ] 6.4 Terms templates: `refinery terms add`, `approve`, `withdraw`; model licenses refused
      without an approved template; terms fields on the license. Proof:
      `tests/ops/test_terms_templates.py`.
- [ ] 6.5 Delivery into a buyer's S3 bucket: destination records, a delivery role with
      per-run narrowed credentials and expected bucket owner, copy function, checksum
      verification, `refinery dataset deliver` and `refinery model deliver`. Proof:
      `tests/ops/test_buyer_bucket_delivery.py` (wrong owner refused, checksum mismatch
      fails, no license refused), `tests/infra/test_hosting_stack.py` (the role cannot read
      the quarantine, clean or labeled zones). Destroy: `refinery infra down ingestion`.
- [ ] 6.6 Merged weights: `redistribute_merged` on base models in
      `src/refinery/hosting/models.toml`, `refinery model release --merged`, the form on the
      license. Proof: `tests/ops/test_model_release.py`, `tests/ml/test_merge.py`. Destroy:
      the merge job ends by itself; the reaper stops an overdue one.
- [ ] 6.7 Service level for dedicated hosting: targets and credit on the license, the
      five-minute probe scheduled with the deployment, availability in the statement, the
      `hosted-availability-below-target` alert and runbook. Proof:
      `tests/core/test_service_level.py` (known answers; buyer errors excluded),
      `tests/ops/test_host_commands.py` (no probe without a dedicated deployment). Destroy:
      `refinery host undeploy` removes the probe schedule.
- [ ] 6.8 Buyer usage: the gateway's usage address and `refinery host statement-link` with a
      read-only page from the link broker. Proof: `tests/handlers/test_gateway.py` (one
      buyer never sees another's usage), `tests/handlers/test_link_broker.py`.
