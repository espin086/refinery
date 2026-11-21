-- Per supplier: runs, records, last run, and how many grants are still usable.
WITH g AS (
  SELECT supplier_id,
         count_if(NOT revoked AND (ends IS NULL OR ends >= cast(current_date AS varchar))) AS active_grants
  FROM grants
  GROUP BY supplier_id
)
SELECT s.name                           AS supplier,
       s.supplier_id,
       count(r.run_id)                  AS runs,
       count_if(r.status = 'published') AS published_runs,
       sum(r.records)                   AS records,
       max(r.created)                   AS last_run,
       coalesce(max(g.active_grants), 0) AS active_grants
FROM suppliers s
LEFT JOIN runs r ON r.supplier_id = s.supplier_id
LEFT JOIN g ON g.supplier_id = s.supplier_id
GROUP BY s.name, s.supplier_id
ORDER BY last_run DESC
