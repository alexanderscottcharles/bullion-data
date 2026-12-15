-- Every recent Instagram post, reel and story with its latest lifetime stats (organic only;
-- views/likes/comments include paid when Meta reports total_*).
WITH latest AS (
  SELECT * FROM ${meta_organic:ig_media}
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:ig_media})
), stats AS (
  SELECT media_id,
         MAX(IF(metric = 'reach', value, NULL)) AS viewers,
         MAX(IF(metric = 'views', value, NULL)) AS views,
         MAX(IF(metric = 'shares', value, NULL)) AS shares,
         MAX(IF(metric = 'saved', value, NULL)) AS saves,
         MAX(IF(metric = 'follows', value, NULL)) AS follows,
         MAX(IF(metric = 'profile_visits', value, NULL)) AS profile_visits,
         MAX(IF(metric = 'ig_reels_avg_watch_time', value, NULL)) / 1000 AS avg_watch_seconds,
         MAX(IF(metric = 'reels_skip_rate', value, NULL)) AS skip_rate
  FROM ${meta_organic:ig_media_insights}
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:ig_media_insights})
  GROUP BY media_id
)
SELECT 'instagram' AS platform, m.media_id AS post_id, m.timestamp AS posted_at,
       m.media_product_type AS post_type, m.caption, m.permalink AS url, s.views, s.viewers,
       CAST(m.like_count AS FLOAT64) AS likes, CAST(m.comments_count AS FLOAT64) AS comments,
       s.shares, s.saves, CAST(NULL AS FLOAT64) AS clicks,
       s.follows, s.profile_visits, s.avg_watch_seconds, s.skip_rate
FROM latest m LEFT JOIN stats s USING (media_id)
