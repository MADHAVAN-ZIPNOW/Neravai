-- Stage timings from job_events. Change the interval in WINDOW (first CTE) to pick the period to measure.
-- Run:  docker compose exec -T postgres psql -U lawyerai -d lawyerai < backend/app/tools/stage_timings.sql

-- 1. Where the time goes: one row per stage, slowest total first.
WITH window_events AS (
    SELECT * FROM job_events WHERE created_at >= now() - interval '24 hours'   -- WINDOW
)
SELECT stage,
       count(*) FILTER (WHERE status = 'DONE' AND duration_ms IS NOT NULL)                         AS runs,
       round((avg(duration_ms) FILTER (WHERE status = 'DONE'))::numeric / 1000, 2)                 AS avg_s,
       round((percentile_cont(0.5)  WITHIN GROUP (ORDER BY duration_ms)
              FILTER (WHERE status = 'DONE'))::numeric / 1000, 2)                                  AS p50_s,
       round((percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)
              FILTER (WHERE status = 'DONE'))::numeric / 1000, 2)                                  AS p95_s,
       round((sum(duration_ms) FILTER (WHERE status = 'DONE'))::numeric / 60000, 1)                AS total_min,
       count(*) FILTER (WHERE status = 'FAILED')                                                   AS failures,
       count(*) FILTER (WHERE status = 'RETRY')                                                    AS retries
FROM window_events
GROUP BY stage
ORDER BY sum(duration_ms) FILTER (WHERE status = 'DONE') DESC NULLS LAST;

-- 2. Queue wait: time between the last event of the previous stage and this stage starting.
--    Near zero on one queue; grows when a stage's queue has more jobs than workers.
WITH ordered AS (
    SELECT job_id, stage, status, created_at,
           lag(created_at) OVER (PARTITION BY job_id ORDER BY id) AS previous_at
    FROM job_events WHERE created_at >= now() - interval '24 hours'            -- WINDOW
)
SELECT stage,
       count(*)                                                                                    AS starts,
       round(avg(extract(epoch FROM created_at - previous_at))::numeric, 2)                        AS avg_wait_s,
       round((percentile_cont(0.95) WITHIN GROUP
              (ORDER BY extract(epoch FROM created_at - previous_at)))::numeric, 2)                AS p95_wait_s
FROM ordered
WHERE status = 'STARTED' AND previous_at IS NOT NULL
GROUP BY stage
ORDER BY avg_wait_s DESC;

-- 3. Throughput of finished jobs in the window: documents, pages, chunks, embeddings per minute.
WITH finished AS (
    SELECT j.id, j.created_at, j.completed_at, j.document_version_id
    FROM ingestion_jobs j
    WHERE j.completed_at >= now() - interval '24 hours'                        -- WINDOW
      AND j.status IN ('COMPLETED', 'COMPLETED_WITH_WARNINGS')
), totals AS (
    SELECT count(*)                                                                    AS documents,
           coalesce(sum(v.page_count), 0)                                              AS pages,
           coalesce(sum((SELECT count(*) FROM document_chunks c
                         WHERE c.document_version_id = f.document_version_id)), 0)     AS chunks,
           coalesce(sum((SELECT count(c.embedding) FROM document_chunks c
                         WHERE c.document_version_id = f.document_version_id)), 0)     AS embeddings,
           extract(epoch FROM max(f.completed_at) - min(f.created_at)) / 60.0          AS wall_min
    FROM finished f LEFT JOIN document_versions v ON v.id = f.document_version_id
)
SELECT documents, pages, chunks, embeddings, round(wall_min::numeric, 1) AS wall_min,
       round((documents  / nullif(wall_min, 0))::numeric, 2) AS docs_per_min,
       round((pages      / nullif(wall_min, 0))::numeric, 2) AS pages_per_min,
       round((chunks     / nullif(wall_min, 0))::numeric, 2) AS chunks_per_min,
       round((embeddings / nullif(wall_min, 0))::numeric, 2) AS embeddings_per_min
FROM totals;

-- 4. End-to-end time per job (p50 / p95 seconds).
SELECT count(*) AS jobs,
       round((percentile_cont(0.5)  WITHIN GROUP (ORDER BY extract(epoch FROM completed_at - created_at)))::numeric, 1) AS p50_s,
       round((percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM completed_at - created_at)))::numeric, 1) AS p95_s
FROM ingestion_jobs
WHERE completed_at >= now() - interval '24 hours' AND status IN ('COMPLETED', 'COMPLETED_WITH_WARNINGS');   -- WINDOW
