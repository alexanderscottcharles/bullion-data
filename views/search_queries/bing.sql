-- Search queries, Bing, by week. Bing reports queries and pages separately, so page is NULL.
SELECT
  DATE_SUB(week_ending, INTERVAL 6 DAY) AS week_start,
  'bing' AS engine,
  query,
  CAST(NULL AS STRING) AS page,
  clicks,
  impressions,
  avg_impression_position AS avg_position
FROM ${bing:bing_queries}
WHERE week_ending >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY)
