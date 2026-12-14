-- Paid ads by day and campaign: Google Ads.
-- VERIFY: table and column names follow the Google Ads connector's ads_* schema; cost is in micros.
SELECT
  s.segments_date AS date,
  'google' AS platform,
  CAST(s.campaign_id AS STRING) AS campaign_id,
  ANY_VALUE(c.campaign_name) AS campaign_name,
  SUM(s.metrics_cost_micros) / 1e6 AS spend,
  SUM(s.metrics_impressions) AS impressions,
  SUM(s.metrics_clicks) AS clicks,
  SUM(s.metrics_conversions) AS conversions,
  SUM(s.metrics_conversions_value) AS conversion_value
FROM ${google_ads:ads_CampaignBasicStats_{customer_id}} s
LEFT JOIN ${google_ads:ads_Campaign_{customer_id}} c USING (campaign_id)
GROUP BY date, campaign_id
