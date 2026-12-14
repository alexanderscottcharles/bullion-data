-- Organic search clicks and impressions by day: Google web search.
SELECT
  data_date AS date,
  'google' AS engine,
  SUM(clicks) AS clicks,
  SUM(impressions) AS impressions,
  SAFE_DIVIDE(SUM(sum_top_position), SUM(impressions)) + 1 AS avg_position
FROM ${gsc:searchdata_site_impression}
WHERE search_type = 'WEB'
GROUP BY date
