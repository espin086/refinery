-- Judgments in the label ledger by supplier, run, source (model or human) and tier.
SELECT supplier_id,
       run_id,
       source,
       tier,
       count(*)                  AS judgments,
       count(DISTINCT record_id) AS records,
       min("at")                 AS first_judgment,
       max("at")                 AS last_judgment
FROM ledger
GROUP BY supplier_id, run_id, source, tier
ORDER BY last_judgment DESC
