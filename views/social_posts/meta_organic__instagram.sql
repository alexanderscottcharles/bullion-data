-- Every recent Instagram post, reel and story with its latest lifetime stats.
WITH latest AS (
  SELECT * FROM ${meta_organic:ig_media}
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:ig_media})
), stats AS (
  SELECT media_id,
         MAX(IF(metric = 'reach', value, NULL)) AS viewers,
         MAX(IF(metric = 'views', value, NULL)) AS views,
         MAX(IF(metric = 'shares', value, NULL)) AS shares,
         MAX(IF(metric = 'saved', value, NULL)) AS saves
  FROM ${meta_organic:ig_media_insights}
  WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:ig_media_insights})
  GROUP BY media_id
)
SELECT 'instagram' AS platform, m.media_id AS post_id, m.timestamp AS posted_at,
       m.media_product_type AS post_type, m.caption, m.permalink AS url, s.views, s.viewers,
       CAST(m.like_count AS FLOAT64) AS likes, CAST(m.comments_count AS FLOAT64) AS comments,
       s.shares, s.saves, CAST(NULL AS FLOAT64) AS clicks
FROM latest m LEFT JOIN stats s USING (media_id)
