# Runbook 06: train Gemma on a published version

```bash
refinery train run --dataset support-tickets@2026.12.0 \
  --base google/gemma-4-E4B-it --instance ml.g5.2xlarge --max-hours 4 --wait
refinery train results trn_...
```

The job runs on spare capacity, saves checkpoints and resumes if interrupted, and stops at
`--max-hours`; the reaper stops anything that outlives its deadline. `results` prints
`evaluation.json`: base and tuned accuracy on held-out Bitext records with known categories.
Nothing keeps running after the job ends.

`--ephemeral` brings the training component up before the job and takes it down after, so
nothing about training exists between runs.

Needs the SageMaker quota from runbook 00 step 4. `--on-demand` uses regular capacity.
