-- Search queries and landing pages, Google, last 90 days, by week, from the Search Console API.
SELECT
  DATE_TRUNC(date, WEEK(SATURDAY)) AS week_start,
  'google' AS engine,
  query,
  page,
  SUM(clicks) AS clicks,
  SUM(impressions) AS impressions,
  SAFE_DIVIDE(SUM(position * impressions), SUM(impressions)) AS avg_position
FROM ${gsc:gsc_query_page_daily}
WHERE date >= DATE_SUB(CURRENT_DATE(), INTERVAL 90 DAY)
GROUP BY week_start, query, page
