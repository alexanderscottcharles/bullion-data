-- Who follows, reaches and engages with the Instagram account (latest snapshot).
-- audience = followers (all time) | engaged / reached (last 30 days);
-- breakdown_type = age | gender | country | city. Meta hides this under 100 followers.
SELECT
  REPLACE(REPLACE(metric, '_demographics', ''), '_audience', '') AS audience,
  timeframe, breakdown_type, breakdown AS segment, value AS accounts, snapshot_date
FROM ${meta_organic:ig_audience}
WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM ${meta_organic:ig_audience})
