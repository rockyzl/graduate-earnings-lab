-- US Census PSEO public aggregate inputs only. Job-scoped named parameters.
-- Input CTEs stand in for staging tables. Four lookup requests share one left join.
WITH pseoe_co_raw AS (
  SELECT
    NULLIF(parts[OFFSET(0)], '') AS agg_level_pseo,
    NULLIF(parts[OFFSET(1)], '') AS degree_level,
    NULLIF(parts[OFFSET(2)], '') AS cip_level,
    NULLIF(parts[OFFSET(3)], '') AS cipcode,
    NULLIF(parts[OFFSET(4)], '') AS grad_cohort,
    NULLIF(parts[OFFSET(5)], '') AS grad_cohort_years,
    NULLIF(parts[OFFSET(6)], '') AS status_y5_earnings,
    NULLIF(parts[OFFSET(7)], '') AS y5_p25_earnings,
    NULLIF(parts[OFFSET(8)], '') AS y5_p50_earnings,
    NULLIF(parts[OFFSET(9)], '') AS y5_p75_earnings
  FROM (
    SELECT SPLIT(input_row, '|') AS parts
    FROM UNNEST(@input_co) AS batch_text
    CROSS JOIN UNNEST(SPLIT(batch_text, '\n')) AS input_row
  )
),
pseoe_il_raw AS (
  SELECT
    NULLIF(parts[OFFSET(0)], '') AS agg_level_pseo,
    NULLIF(parts[OFFSET(1)], '') AS degree_level,
    NULLIF(parts[OFFSET(2)], '') AS cip_level,
    NULLIF(parts[OFFSET(3)], '') AS cipcode,
    NULLIF(parts[OFFSET(4)], '') AS grad_cohort,
    NULLIF(parts[OFFSET(5)], '') AS grad_cohort_years,
    NULLIF(parts[OFFSET(6)], '') AS status_y5_earnings,
    NULLIF(parts[OFFSET(7)], '') AS y5_p25_earnings,
    NULLIF(parts[OFFSET(8)], '') AS y5_p50_earnings,
    NULLIF(parts[OFFSET(9)], '') AS y5_p75_earnings
  FROM (
    SELECT SPLIT(input_row, '|') AS parts
    FROM UNNEST(@input_il) AS batch_text
    CROSS JOIN UNNEST(SPLIT(batch_text, '\n')) AS input_row
  )
),
cohort_earnings AS (
-- GoogleSQL. Save the result definition as the cohort_earnings view.
-- Source tables supplied as query-scoped CTEs.
WITH source_rows AS (
  SELECT 'CO' AS state, r.* FROM `pseoe_co_raw` AS r
  UNION ALL
  SELECT 'IL' AS state, r.* FROM `pseoe_il_raw` AS r
), typed AS (
  SELECT
    state, cipcode, grad_cohort,
    NULLIF(status_y5_earnings, '') AS source_status,
    CASE WHEN REGEXP_CONTAINS(y5_p25_earnings, r'^[0-9]+$')
      THEN SAFE_CAST(y5_p25_earnings AS INT64) END AS p25,
    CASE WHEN REGEXP_CONTAINS(y5_p50_earnings, r'^[0-9]+$')
      THEN SAFE_CAST(y5_p50_earnings AS INT64) END AS p50,
    CASE WHEN REGEXP_CONTAINS(y5_p75_earnings, r'^[0-9]+$')
      THEN SAFE_CAST(y5_p75_earnings AS INT64) END AS p75
  FROM source_rows
  WHERE agg_level_pseo = '34' AND degree_level = '05' AND cip_level = '2'
    AND grad_cohort_years = '3' AND grad_cohort <> '0000'
    AND REGEXP_CONTAINS(cipcode, r'^[0-9]{2}$')
    AND REGEXP_CONTAINS(grad_cohort, r'^[0-9]{4}$')
), grouped AS (
  SELECT
    state, cipcode, grad_cohort,
    COUNT(*) AS source_count,
    MAX(source_status) AS source_status,
    MAX(p25) AS p25, MAX(p50) AS p50, MAX(p75) AS p75
  FROM typed
  GROUP BY state, cipcode, grad_cohort
), classified AS (
  SELECT *, CASE
    WHEN source_count > 1 THEN 'duplicate'
    WHEN source_status = '-1' THEN 'unavailable'
    WHEN source_status = '5' THEN 'suppressed'
    WHEN source_status = '1' AND p25 <= p50 AND p50 <= p75 THEN 'published'
    WHEN source_status = '1' THEN 'invalid_earnings'
    ELSE 'unknown_status'
  END AS status
  FROM grouped
)
SELECT
  state, cipcode, grad_cohort, 3 AS grad_cohort_years, status,
  CASE WHEN source_count = 1 THEN source_status END AS status_y5_earnings,
  CASE WHEN status = 'published' THEN p25 END AS y5_p25_earnings,
  CASE WHEN status = 'published' THEN p50 END AS y5_p50_earnings,
  CASE WHEN status = 'published' THEN p75 END AS y5_p75_earnings
FROM classified
),
lookup_checks AS (
-- Named GoogleSQL parameters, all STRING: @state, @cipcode, @grad_cohort.
WITH requested AS (
  SELECT @state_0 AS state, @cipcode_0 AS cipcode, @grad_cohort_0 AS grad_cohort
  UNION ALL
  SELECT @state_1 AS state, @cipcode_1 AS cipcode, @grad_cohort_1 AS grad_cohort
  UNION ALL
  SELECT @state_2 AS state, @cipcode_2 AS cipcode, @grad_cohort_2 AS grad_cohort
  UNION ALL
  SELECT @state_3 AS state, @cipcode_3 AS cipcode, @grad_cohort_3 AS grad_cohort
)
SELECT
  q.state, q.cipcode, q.grad_cohort, e.grad_cohort_years,
  COALESCE(e.status, 'not_found') AS status,
  e.status_y5_earnings, e.y5_p25_earnings, e.y5_p50_earnings, e.y5_p75_earnings
FROM requested AS q
LEFT JOIN `cohort_earnings` AS e
  USING (state, cipcode, grad_cohort)
)
SELECT 'audit' AS kind, TO_JSON_STRING(e) AS payload FROM cohort_earnings AS e
UNION ALL
SELECT 'lookup', TO_JSON_STRING(q) FROM lookup_checks AS q
UNION ALL
SELECT 'source', TO_JSON_STRING(STRUCT('CO' AS state, COUNT(*) AS n)) FROM pseoe_co_raw
UNION ALL
SELECT 'source', TO_JSON_STRING(STRUCT('IL' AS state, COUNT(*) AS n)) FROM pseoe_il_raw
ORDER BY kind, payload;
