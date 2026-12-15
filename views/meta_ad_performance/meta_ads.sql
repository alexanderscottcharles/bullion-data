-- One row per Meta ad per day with its creative: the place to ask "which ads work?"
-- hook_rate = 3-second plays / impressions; hold_rate = thruplays / 3-second plays.
WITH creative AS (
  SELECT a.id AS ad_id, a.effective_status AS ad_status, a.creative_id,
         c.title AS headline, c.body AS primary_text, c.call_to_action_type AS call_to_action,
         c.object_type AS creative_type, c.thumbnail_url, c.image_url, c.video_id,
         c.link_url_resolved AS landing_url, c.instagram_permalink_url
  FROM ${meta_ads:ads} a
  LEFT JOIN ${meta_ads:creatives} c ON c.id = a.creative_id
)
SELECT
  i.date, i.campaign_id, i.campaign_name, i.adset_id, i.adset_name, i.ad_id, i.ad_name,
  i.objective, i.optimization_goal, cr.ad_status, cr.creative_type, cr.headline, cr.primary_text,
  cr.call_to_action, cr.landing_url, cr.thumbnail_url, cr.instagram_permalink_url,
  i.spend, i.impressions, i.reach, i.frequency, i.link_clicks, i.outbound_clicks,
  i.landing_page_views, i.add_to_cart, i.initiate_checkout, i.purchases, i.purchase_value,
  SAFE_DIVIDE(i.purchase_value, i.spend) AS roas,
  SAFE_DIVIDE(i.spend, i.purchases) AS cost_per_purchase,
  SAFE_DIVIDE(i.link_clicks, i.impressions) AS link_ctr,
  SAFE_DIVIDE(i.spend * 1000, i.impressions) AS cpm,
  i.video_plays, i.video_thruplays, i.video_p25, i.video_p50, i.video_p75, i.video_p100,
  i.video_avg_watch_seconds,
  SAFE_DIVIDE(i.video_plays, i.impressions) AS hook_rate,
  SAFE_DIVIDE(i.video_thruplays, i.video_plays) AS hold_rate,
  i.quality_ranking, i.engagement_rate_ranking, i.conversion_rate_ranking
FROM ${meta_ads:ad_insights_daily} i
LEFT JOIN creative cr USING (ad_id)
