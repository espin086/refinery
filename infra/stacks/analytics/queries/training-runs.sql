-- Training runs: what ran on what, on Spot or not, and the seconds that were billed.
SELECT trn_id,
       dataset,
       instance,
       spot,
       status,
       training_seconds,
       billable_seconds,
       round(billable_seconds / 3600.0, 2) AS billable_hours
FROM training_runs
ORDER BY trn_id DESC
