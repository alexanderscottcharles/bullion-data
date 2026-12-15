-- Every recent organic video with its latest lifetime stats: TikTok.
-- Videos boosted with Spark Ads include paid views.
SELECT 'tiktok' AS platform, video_id AS post_id, created_at AS posted_at, 'VIDEO' AS post_type,
       caption, share_url AS url, video_views AS views, reach AS viewers, likes, comments,
       shares, CAST(NULL AS FLOAT64) AS saves, CAST(NULL AS FLOAT64) AS clicks,
       CAST(NULL AS FLOAT64) AS follows, CAST(NULL AS FLOAT64) AS profile_visits, CAST(average_time_watched AS FLOAT64) AS avg_watch_seconds,
       CAST(NULL AS FLOAT64) AS skip_rate
FROM ${tiktok_organic:videos}
WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${tiktok_organic:videos})
