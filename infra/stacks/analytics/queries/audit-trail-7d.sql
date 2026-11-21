-- Audit events of the last seven days, newest first (as of the last sync).
SELECT a."at",
       s.name AS supplier,
       a.action,
       a.actor,
       a.detail_json
FROM audit_events a
LEFT JOIN suppliers s ON s.supplier_id = a.supplier_id
WHERE from_iso8601_timestamp(a."at") > now() - INTERVAL '7' DAY
ORDER BY a."at" DESC
LIMIT 500
