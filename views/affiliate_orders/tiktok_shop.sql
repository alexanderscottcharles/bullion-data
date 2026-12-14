-- TikTok Shop orders attributed to affiliate creators. raw_json holds every field
-- TikTok returns (commission, product, content type); query it with JSON_VALUE.
SELECT date, order_id, creator_username, raw_json
FROM ${tiktok_shop:affiliate_orders}
