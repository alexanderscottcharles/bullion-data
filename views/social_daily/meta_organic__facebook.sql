-- Organic social account metrics by day: Facebook Page. Totals only (no breakdowns).
SELECT date, 'facebook' AS platform, metric, value
FROM ${meta_organic:fb_page_insights_daily}
WHERE breakdown = ''
