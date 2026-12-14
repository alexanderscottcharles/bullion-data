"""TikTok ads: daily campaign performance from the TikTok Marketing API (v1.3).

Auth: a long-lived Marketing API access token for the advertiser account
(TikTok for Business developer app, authorized by the client's ad account).
Settings: advertiser_id, token_secret, and optionally `metrics` to add more fields
(e.g. TikTok Shop purchase metrics) without touching code.
"""
from __future__ import annotations

import datetime as dt
import json

from ..http import ApiError, request_json
from ..source import Context, Source, TableData, register

BASE = "https://business-api.tiktok.com/open_api/v1.3"
CORE = ["campaign_name", "spend", "impressions", "clicks", "conversion"]
RATE_LIMIT_CODES = {40100, 40133, 50002}
CHUNK_DAYS = 30


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def tiktok_get(path, params, token):
    body = request_json("GET", f"{BASE}/{path}", params=params, headers={"Access-Token": token},
                        retry_if=lambda b: isinstance(b, dict) and b.get("code") in RATE_LIMIT_CODES)
    if body.get("code") != 0:
        raise ApiError(f"TikTok {path}: {body.get('code')} {body.get('message')}", body=body)
    return body.get("data") or {}


@register("tiktok_ads")
class TikTokAds(Source):
    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("advertiser_id")
        token = ctx.secret("token_secret")
        metrics = CORE + [m for m in ctx.settings.get("metrics", []) if m not in CORE]
        rows = []
        start = ctx.since
        while start <= ctx.until:
            end = min(ctx.until, start + dt.timedelta(days=CHUNK_DAYS - 1))
            page = 1
            while True:
                data = tiktok_get("report/integrated/get/", {
                    "advertiser_id": ctx.settings["advertiser_id"],
                    "report_type": "BASIC",
                    "data_level": "AUCTION_CAMPAIGN",
                    "dimensions": json.dumps(["campaign_id", "stat_time_day"]),
                    "metrics": json.dumps(metrics),
                    "start_date": start.isoformat(),
                    "end_date": end.isoformat(),
                    "page": page,
                    "page_size": 1000,
                }, token)
                for item in data.get("list", []):
                    d, m = item.get("dimensions") or {}, item.get("metrics") or {}
                    rows.append({
                        "date": str(d.get("stat_time_day", ""))[:10],
                        "campaign_id": str(d.get("campaign_id")),
                        "campaign_name": m.get("campaign_name"),
                        "spend": _f(m.get("spend")),
                        "impressions": _f(m.get("impressions")),
                        "clicks": _f(m.get("clicks")),
                        "conversions": _f(m.get("conversion")),
                        "metrics_json": json.dumps(m),
                    })
                info = data.get("page_info") or {}
                if page >= int(info.get("total_page") or 1):
                    break
                page += 1
            start = end + dt.timedelta(days=1)
        return [TableData("campaign_daily", [
            ("date", "DATE"), ("campaign_id", "STRING"), ("campaign_name", "STRING"), ("spend", "FLOAT64"),
            ("impressions", "FLOAT64"), ("clicks", "FLOAT64"), ("conversions", "FLOAT64"),
            ("metrics_json", "STRING")], rows, "date", [d.isoformat() for d in ctx.days])]
