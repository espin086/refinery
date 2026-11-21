# Runbook 05: supplier approval, publish and deliver

```bash
refinery review export --run run_... --out ./review        # send the sample and scorecard to the supplier
refinery review approve --run run_... --by "Supplier contact name"
refinery dataset publish --type support-tickets --version 2026.12.1 --runs run_...,run_...
refinery dataset verify support-tickets@2026.12.1
refinery buyer add "PoC Buyer"
refinery license add --buyer buy_... --type support-tickets --versions '*' --use training
refinery dataset share support-tickets@2026.12.1 --buyer buy_... --days 7
```

Versions are `YYYY.MM.N` with `N` starting at 1 (`2026.12.0` is refused). A published version never
changes: the next publish is `2026.12.2`.

`publish` refuses records without supplier approval and refuses to mix suppliers unless every
grant allows pooling. `share` prints a download link; the buyer opens it and downloads each
file, and checksums are in `manifest.json`.

`dataset verify` re-computes every shard's sha256 against `manifest.json` and exits 1 if one
differs. `dataset share` needs a license for that version (`license add`). A fine-tuning file for
Fireworks comes from `refinery dataset export support-tickets@2026.12.1 --profile fireworks --dest ./export`
(`--profile` here is the export profile, not the AWS profile; the AWS profile is
`refinery --profile NAME dataset export ...`).
