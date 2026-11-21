-- How often people agree with the model on the records they verified, by run, task and tier.
WITH m AS (
  SELECT supplier_id, run_id, record_id, task, value, confidence
  FROM ledger
  WHERE source = 'model'
),
h AS (
  SELECT supplier_id, run_id, record_id, task, value, tier
  FROM ledger
  WHERE source = 'human'
)
SELECT h.supplier_id,
       h.run_id,
       h.task,
       h.tier,
       count(*)                                   AS verified,
       avg(IF(m.value = h.value, 1.0, 0.0))       AS agreement,
       avg(m.confidence)                          AS avg_model_confidence
FROM h
JOIN m
  ON m.supplier_id = h.supplier_id
 AND m.run_id = h.run_id
 AND m.record_id = h.record_id
 AND m.task = h.task
GROUP BY h.supplier_id, h.run_id, h.task, h.tier
ORDER BY agreement
