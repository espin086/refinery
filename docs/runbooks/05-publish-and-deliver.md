# Runbook 05: supplier approval, publish and deliver

```bash
refinery review export --run run_... --out ./review        # send the sample and scorecard to the supplier
refinery review approve --run run_... --by "Supplier contact name"
refinery dataset publish --type support-tickets --version 2026.12.0 --runs run_...,run_...
refinery dataset verify support-tickets@2026.12.0
refinery buyer add "PoC Buyer"
refinery license add --buyer buy_... --type support-tickets --versions '*' --use training
refinery dataset share support-tickets@2026.12.0 --buyer buy_... --days 7
```

`publish` refuses records without supplier approval and refuses to mix suppliers unless every
grant allows pooling. `share` prints a download link; the buyer opens it and downloads each
file, and checksums are in `manifest.json`.
