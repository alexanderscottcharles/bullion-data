-- Product feed health from Google Merchant Center: the latest snapshot of every product.
-- VERIFY: Merchant Center tables are named Products_<merchant id> and partitioned by load day.
SELECT *
FROM ${merchant_center:Products_{merchant_id}}
WHERE _PARTITIONDATE = (SELECT MAX(_PARTITIONDATE) FROM ${merchant_center:Products_{merchant_id}})
