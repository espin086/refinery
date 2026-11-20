# Runbook 08: tear down

```bash
refinery infra down training        # between training runs (or use train run --ephemeral)
refinery infra down labeling        # when no labeling job is running
refinery infra down ingestion       # when no data is coming in
refinery infra down all             # everything except core's data
refinery infra down all --include-data   # everything, buckets emptied and deleted
refinery env delete test1           # a throwaway test stage, data included
```

Every component except `core` can go up and down as often as you like; `infra up` brings it
back with the remembered settings.

Supplier KMS keys are scheduled for deletion (7 days minimum, AWS rule). The Terraform state
bucket from `infra/bootstrap` is left in place; delete it by hand when you are done.
