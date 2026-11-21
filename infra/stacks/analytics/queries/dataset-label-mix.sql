-- Label distribution inside each published version. Reads the shards, so it scans the most.
SELECT dataset_type,
       version,
       metadata.label AS label,
       count(*)       AS records
FROM dataset_records
GROUP BY dataset_type, version, metadata.label
ORDER BY dataset_type, version, records DESC
