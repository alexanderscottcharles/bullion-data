-- Website traffic and GA4-tracked purchases by day (property timezone).
SELECT
  PARSE_DATE('%Y%m%d', event_date) AS date,
  COUNT(DISTINCT CONCAT(user_pseudo_id, CAST(
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS STRING))) AS sessions,
  COUNT(DISTINCT user_pseudo_id) AS users,
  COUNTIF(event_name = 'purchase') AS purchases,
  SUM(IF(event_name = 'purchase', ecommerce.purchase_revenue, 0)) AS revenue
FROM `${ga4:}events_*`
-- digits-only suffixes skip events_intraday_*; 25 months keeps scans bounded
WHERE _TABLE_SUFFIX BETWEEN FORMAT_DATE('%Y%m%d', DATE_SUB(CURRENT_DATE('${tz}'), INTERVAL 25 MONTH))
                        AND FORMAT_DATE('%Y%m%d', CURRENT_DATE('${tz}'))
GROUP BY date
