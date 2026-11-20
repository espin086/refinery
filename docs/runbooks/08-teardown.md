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

Taking `core` down deletes data, so it asks you to type the stage name (or pass
`--confirm <stage>` in a script; `--yes` alone is refused). It first writes a backup of the control
table and the Terraform state to `~/.refinery/backups/`, shows how many objects and rows go, and
refuses while executions, labeling jobs or training jobs are running unless you add
`--stop-running`. A stage marked with `refinery stage protect` refuses until
`refinery stage unprotect` (which asks the same way). `--dry-run` on any of these prints the plan
and changes nothing.

Supplier KMS keys are made by `supplier add`, not Terraform, so `infra down` leaves them. Removing
a supplier disables its key at once and schedules deletion in 30 days:

```bash
refinery supplier remove sup_...          # asks for the stage name and the supplier id
refinery supplier restore sup_...         # inside the 30 days: key back, grants re-enabled
```

The Terraform state bucket from `infra/bootstrap` is left in place; delete it by hand when you are done.
