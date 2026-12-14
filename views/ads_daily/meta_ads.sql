-- Paid ads by day and campaign: Meta (Facebook + Instagram ads).
-- VERIFY: column names follow Google's Facebook Ads transformation docs (CamelCase).
-- Purchases come from AdInsightsActions; check which ActionType your pixel reports.
WITH purchases AS (
  SELECT DateStart, CampaignId,
         SUM(CAST(Value AS FLOAT64)) AS conversions
  FROM ${meta_ads:AdInsightsActions}
  WHERE ActionType IN ('purchase', 'offsite_conversion.fb_pixel_purchase')
  GROUP BY DateStart, CampaignId
)
SELECT
  i.DateStart AS date,
  'meta' AS platform,
  CAST(i.CampaignId AS STRING) AS campaign_id,
  ANY_VALUE(i.CampaignName) AS campaign_name,
  SUM(CAST(i.Spend AS FLOAT64)) AS spend,
  SUM(i.Impressions) AS impressions,
  SUM(i.Clicks) AS clicks,
  ANY_VALUE(p.conversions) AS conversions,
  CAST(NULL AS FLOAT64) AS conversion_value
FROM ${meta_ads:AdInsights} i
LEFT JOIN purchases p ON p.DateStart = i.DateStart AND p.CampaignId = i.CampaignId
GROUP BY date, campaign_id
