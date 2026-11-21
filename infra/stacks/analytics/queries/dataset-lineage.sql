-- Datasets, the ledger and run history in one statement: for every published version, which
-- supplier runs its records came from and how many model and human judgments stand behind them.
SELECT d.dataset_type,
       d.version,
       s.name                               AS supplier,
       l.supplier_id,
       l.run_id,
       r.status                             AS run_status,
       count(DISTINCT d.metadata.record_id) AS records,
       count_if(l.source = 'model')         AS model_judgments,
       count_if(l.source = 'human')         AS human_judgments
FROM dataset_records d
JOIN ledger l ON l.record_id = d.metadata.record_id
LEFT JOIN runs r ON r.run_id = l.run_id
LEFT JOIN suppliers s ON s.supplier_id = l.supplier_id
GROUP BY d.dataset_type, d.version, s.name, l.supplier_id, l.run_id, r.status
ORDER BY d.dataset_type, d.version, records DESC
