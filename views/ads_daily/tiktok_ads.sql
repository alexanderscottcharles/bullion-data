-- Paid ads by day and campaign: TikTok.
SELECT
  date,
  'tiktok' AS platform,
  campaign_id,
  campaign_name,
  spend,
  impressions,
  clicks,
  conversions,
  CAST(NULL AS FLOAT64) AS conversion_value
FROM ${tiktok_ads:campaign_daily}
