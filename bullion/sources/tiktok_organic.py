"""Organic TikTok: account metrics by day, plus every recent video with its lifetime stats.

Uses the TikTok API for Business Accounts API (v1.3), which only covers Business and
Creator accounts. Auth: a TikTok Accounts access token for the client's business account.
TikTok doesn't return the current day, so the window ends yesterday.

VERIFY on first run: field names below follow TikTok's Accounts API docs as published
by several connectors; if TikTok rejects one, remove it from the lists. Note that a
video promoted with Spark Ads reports organic + paid views combined.
"""
from __future__ import annotations

import datetime as dt
import json
import logging

from ..source import Context, Source, TableData, register
from .tiktok_ads import tiktok_get

log = logging.getLogger(__name__)

ACCOUNT_FIELDS = ["followers_count", "video_views", "profile_views", "likes", "comments", "shares"]
VIDEO_FIELDS = ["item_id", "create_time", "caption", "share_url", "video_duration", "video_views",
                "likes", "comments", "shares", "reach", "average_time_watched", "total_time_watched"]
VIDEO_WINDOW_DAYS = 90
MAX_RANGE_DAYS = 30


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


@register("tiktok_organic")
class TikTokOrganic(Source):
    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("business_id")
        token = ctx.secret("token_secret")
        biz = ctx.settings["business_id"]
        since = max(ctx.since, ctx.until - dt.timedelta(days=MAX_RANGE_DAYS - 1))

        data = tiktok_get("business/get/", {
            "business_id": biz, "start_date": since.isoformat(), "end_date": ctx.until.isoformat(),
            "fields": json.dumps(ACCOUNT_FIELDS)}, token)
        daily = []
        for point in data.get("metrics") or []:
            day = str(point.get("date", ""))[:10]
            for field in ACCOUNT_FIELDS:
                v = _f(point.get(field))
                if day and v is not None:
                    daily.append({"business_id": biz, "date": day, "metric": field, "value": v})

        cutoff = int(dt.datetime.combine(ctx.today - dt.timedelta(days=VIDEO_WINDOW_DAYS), dt.time(),
                                         dt.timezone.utc).timestamp())
        videos, cursor = [], None
        while True:
            params = {"business_id": biz, "fields": json.dumps(VIDEO_FIELDS), "max_count": 20}
            if cursor:
                params["cursor"] = cursor
            page = tiktok_get("business/video/list/", params, token)
            batch = page.get("videos") or []
            for v in batch:
                created = int(v.get("create_time") or 0)
                if created and created < cutoff:
                    continue
                videos.append({
                    "business_id": biz, "video_id": str(v.get("item_id")),
                    "created_at": dt.datetime.fromtimestamp(created, dt.timezone.utc).isoformat() if created else None,
                    "caption": v.get("caption"), "share_url": v.get("share_url"),
                    "video_views": _f(v.get("video_views")), "likes": _f(v.get("likes")),
                    "comments": _f(v.get("comments")), "shares": _f(v.get("shares")), "reach": _f(v.get("reach")),
                    "average_time_watched": _f(v.get("average_time_watched")),
                    "stats_json": json.dumps(v), "snapshot_date": ctx.today.isoformat()})
            oldest = min((int(v.get("create_time") or 0) for v in batch), default=0)
            if not page.get("has_more") or not batch or (oldest and oldest < cutoff):
                break
            cursor = page.get("cursor")

        return [
            TableData("account_daily", [("business_id", "STRING"), ("date", "DATE"), ("metric", "STRING"),
                                        ("value", "FLOAT64")], daily, "date",
                      [(since + dt.timedelta(days=i)).isoformat() for i in range((ctx.until - since).days + 1)]),
            TableData("videos", [("business_id", "STRING"), ("video_id", "STRING"), ("created_at", "TIMESTAMP"),
                                 ("caption", "STRING"), ("share_url", "STRING"), ("video_views", "FLOAT64"),
                                 ("likes", "FLOAT64"), ("comments", "FLOAT64"), ("shares", "FLOAT64"),
                                 ("reach", "FLOAT64"), ("average_time_watched", "FLOAT64"), ("stats_json", "STRING"),
                                 ("snapshot_date", "DATE")], videos, "snapshot_date", [ctx.today.isoformat()]),
        ]
