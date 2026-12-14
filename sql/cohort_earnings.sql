-- GoogleSQL. Save the result definition as the cohort_earnings view.
-- Replace YOUR_PROJECT and YOUR_DATASET with identifiers you control.
WITH source_rows AS (
  SELECT 'CO' AS state, r.* FROM `YOUR_PROJECT.YOUR_DATASET.pseoe_co_raw` AS r
  UNION ALL
  SELECT 'IL' AS state, r.* FROM `YOUR_PROJECT.YOUR_DATASET.pseoe_il_raw` AS r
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
FROM classified;
