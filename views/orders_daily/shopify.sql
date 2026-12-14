-- Orders and sales by day (client timezone), all channels that flow through Shopify.
-- VERIFY: the Shopify connector is in Preview; confirm Orders column names with setup/show_columns.py.
SELECT
  DATE(created_at, '${tz}') AS date,
  COUNT(DISTINCT id) AS orders,
  SUM(CAST(total_price AS NUMERIC)) AS gross_sales,
  SUM(CAST(current_total_price AS NUMERIC)) AS net_sales
FROM ${shopify:Orders}
WHERE cancelled_at IS NULL
GROUP BY date
