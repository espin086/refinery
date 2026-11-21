-- Labeling jobs by tier and status, with how many records went in front of people.
SELECT tier,
       status,
       count(*)                AS jobs,
       sum(records)            AS records,
       count_if(consolidated)  AS consolidated,
       max(created)            AS latest_job
FROM labeling_jobs
GROUP BY tier, status
ORDER BY latest_job DESC
