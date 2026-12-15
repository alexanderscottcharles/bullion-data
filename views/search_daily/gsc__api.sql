-- Organic search clicks and impressions by day: Google web search, from the Search Console API
-- (used when the client's gsc block says `source: gsc_api`).
SELECT
  date,
  'google' AS engine,
  clicks,
  impressions,
  position AS avg_position
FROM ${gsc:gsc_site_daily}
