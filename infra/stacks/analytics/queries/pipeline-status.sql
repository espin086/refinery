-- Runs, records and characters by status. Refresh first with: refinery analytics sync
SELECT status,
       count(*)     AS runs,
       sum(records) AS records,
       sum(chars)   AS chars,
       max(created) AS latest_run
FROM runs
GROUP BY status
ORDER BY runs DESC
