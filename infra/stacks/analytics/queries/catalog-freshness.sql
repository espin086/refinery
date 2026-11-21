-- When the control snapshot was last refreshed. Run `refinery analytics sync` if it is old.
SELECT max(snapshot_at) AS snapshot_at,
       count(*)         AS runs_in_snapshot
FROM runs
