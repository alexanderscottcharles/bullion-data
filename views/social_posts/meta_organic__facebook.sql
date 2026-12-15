-- Every recent Facebook Page post with its latest lifetime stats.
WITH latest AS (
  SELECT * FROM ${meta_organic:fb_posts}
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:fb_posts})
), stats AS (
  SELECT post_id,
         MAX(IF(metric = 'post_total_media_view_unique' AND breakdown = '', value, NULL)) AS viewers,
         MAX(IF(metric = 'post_media_view' AND breakdown = '', value, NULL)) AS views,
         MAX(IF(metric = 'post_clicks' AND breakdown = '', value, NULL)) AS clicks
  FROM ${meta_organic:fb_post_insights}
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:fb_post_insights})
  GROUP BY post_id
)
SELECT 'facebook' AS platform, p.post_id, p.created_time AS posted_at, p.status_type AS post_type,
       p.message AS caption, p.permalink_url AS url, s.views, s.viewers,
       CAST(NULL AS FLOAT64) AS likes, CAST(NULL AS FLOAT64) AS comments,
       CAST(p.shares AS FLOAT64) AS shares, CAST(NULL AS FLOAT64) AS saves, s.clicks,
       CAST(NULL AS FLOAT64) AS follows, CAST(NULL AS FLOAT64) AS profile_visits, CAST(NULL AS FLOAT64) AS avg_watch_seconds, CAST(NULL AS FLOAT64) AS skip_rate
FROM latest p LEFT JOIN stats s USING (post_id)
