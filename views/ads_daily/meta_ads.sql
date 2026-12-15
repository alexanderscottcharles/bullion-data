-- Paid ads by day and campaign: Meta (Facebook, Instagram, Messenger, Audience Network).
-- Conversions use the account's attribution setting (default 7-day click, 1-day view).
SELECT
  date,
  'meta' AS platform,
  campaign_id,
  ANY_VALUE(campaign_name) AS campaign_name,
  SUM(spend) AS spend,
  SUM(impressions) AS impressions,
  SUM(link_clicks) AS clicks,
  SUM(purchases) AS conversions,
  SUM(purchase_value) AS conversion_value
FROM ${meta_ads:ad_insights_daily}
GROUP BY date, campaign_id
