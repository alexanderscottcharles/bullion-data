-- Comment text on Instagram posts from the last 30 days (no usernames), latest snapshot.
SELECT 'instagram' AS platform, c.media_id AS post_id, m.permalink AS post_url,
       c.timestamp AS commented_at, c.text, c.like_count, c.reply_count
FROM ${meta_organic:ig_comments} c
LEFT JOIN (SELECT DISTINCT media_id, permalink FROM ${meta_organic:ig_media}) m USING (media_id)
WHERE c.snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:ig_comments})
