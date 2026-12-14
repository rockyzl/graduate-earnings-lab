-- Named GoogleSQL parameters, all STRING: @state, @cipcode, @grad_cohort.
WITH requested AS (
  SELECT @state AS state, @cipcode AS cipcode, @grad_cohort AS grad_cohort
)
SELECT
  q.state, q.cipcode, q.grad_cohort, e.grad_cohort_years,
  COALESCE(e.status, 'not_found') AS status,
  e.status_y5_earnings, e.y5_p25_earnings, e.y5_p50_earnings, e.y5_p75_earnings
FROM requested AS q
LEFT JOIN `YOUR_PROJECT.YOUR_DATASET.cohort_earnings` AS e
  USING (state, cipcode, grad_cohort);
