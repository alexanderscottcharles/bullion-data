-- Organic social account metrics by day: TikTok.
SELECT date, 'tiktok' AS platform, metric, value
FROM ${tiktok_organic:account_daily}
