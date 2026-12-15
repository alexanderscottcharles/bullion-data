-- Meta ad results per day split by who saw them and where:
--   breakdown = 'age_gender' (segment = age, segment_2 = gender), 'country',
--   'placement' (segment = facebook/instagram/..., segment_2 = feed/reels/stories/...), 'device'.
SELECT
  b.date, i.campaign_name, i.adset_name, b.ad_id, i.ad_name, b.breakdown,
  b.value_1 AS segment, b.value_2 AS segment_2,
  b.spend, b.impressions, b.reach, b.link_clicks, b.purchases, b.purchase_value,
  SAFE_DIVIDE(b.purchase_value, b.spend) AS roas
FROM ${meta_ads:ad_breakdowns_daily} b
LEFT JOIN (SELECT DISTINCT date, ad_id, campaign_name, adset_name, ad_name
           FROM ${meta_ads:ad_insights_daily}) i USING (date, ad_id)
