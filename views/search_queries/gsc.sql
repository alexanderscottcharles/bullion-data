-- Search queries and landing pages, Google, last 90 days, by week.
-- Anonymized queries are excluded by Google's export.
SELECT
  DATE_TRUNC(data_date, WEEK(SATURDAY)) AS week_start,
  'google' AS engine,
  query,
  url AS page,
  SUM(clicks) AS clicks,
  SUM(impressions) AS impressions,
  SAFE_DIVIDE(SUM(sum_position), SUM(impressions)) + 1 AS avg_position
FROM ${gsc:searchdata_url_impression}
WHERE search_type = 'WEB'
  AND data_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY)
  AND query IS NOT NULL AND query != ''
GROUP BY week_start, query, page
