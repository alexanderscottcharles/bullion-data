-- On-site behavior from Microsoft Clarity, by day: one row per metric, breakdown and field.
-- dimension is '' for site totals, 'URL' for per-page, 'Device' for per-device rows.
SELECT date, metric, dimension, dimension_value, field, value
FROM ${clarity:clarity_daily}
