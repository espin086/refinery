-- Runs a person has to look at: held by the recall gate, failed, no grant, or failed integrity.
SELECT r.created,
       r.status,
       s.name AS supplier,
       r.run_id,
       r.dataset_type,
       r.records,
       json_extract_scalar(r.stats_json, '$.held_reason') AS held_reason,
       json_extract_scalar(r.stats_json, '$.error')       AS error
FROM runs r
LEFT JOIN suppliers s ON s.supplier_id = r.supplier_id
WHERE r.status IN ('held', 'failed', 'no-grant', 'integrity-failed')
ORDER BY r.created DESC
