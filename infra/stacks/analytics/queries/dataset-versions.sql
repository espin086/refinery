-- Published dataset versions: size, label tier and the recall measured before publishing.
SELECT dataset_type,
       version,
       created,
       label_tier,
       records,
       shards,
       bytes,
       cardinality(suppliers) AS suppliers,
       pooled,
       recall_overall,
       duplicate_rate
FROM dataset_versions
ORDER BY created DESC
