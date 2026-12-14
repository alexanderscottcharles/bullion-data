-- Organic social account metrics by day: Instagram. Totals only (no breakdowns).
SELECT date, 'instagram' AS platform, metric, value
FROM ${meta_organic:ig_account_insights_daily}
WHERE breakdown = ''
