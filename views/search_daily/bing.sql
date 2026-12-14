-- Organic search clicks and impressions by day: Bing (also feeds ChatGPT search).
-- Bing reports no daily average position, so it's NULL here.
SELECT
  date,
  'bing' AS engine,
  clicks,
  impressions,
  CAST(NULL AS FLOAT64) AS avg_position
FROM ${bing:bing_traffic_daily}
