"""Bing Webmaster Tools: search clicks and impressions (Bing feeds ChatGPT search, so it
matters for GEO as well as SEO).

Auth: one API key (Bing Webmaster > Settings > API Access) covers every verified site.
These calls return Bing's full available history every time, so each run replaces the
tables whole. Query and page stats come in weekly buckets.

VERIFY: Microsoft retired the SOAP and POX protocols on Aug 31, 2026 in favor of REST.
This uses the JSON endpoint; if it stops answering, set BING_API_BASE to the REST base
URL from https://learn.microsoft.com/bingwebmaster/ and check the method names.
"""
from __future__ import annotations

import datetime as dt
import os
import re

from ..http import request_json
from ..source import Context, Source, TableData, register

BASE = os.environ.get("BING_API_BASE", "https://ssl.bing.com/webmaster/api.svc/json")
DATE_RE = re.compile(r"/Date\((-?\d+)([+-]\d{4})?\)/")


def parse_date(value) -> str | None:
    """Bing returns '/Date(1399014000000-0700)/'; keep the site-local calendar day."""
    m = DATE_RE.search(str(value or ""))
    if not m:
        return None
    ms, offset = int(m.group(1)), m.group(2)
    t = dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc)
    if offset:
        sign = 1 if offset[0] == "+" else -1
        t += sign * dt.timedelta(hours=int(offset[1:3]), minutes=int(offset[3:5]))
    return t.date().isoformat()


@register("bing")
class Bing(Source):
    def call(self, method, site, key):
        return request_json("GET", f"{BASE}/{method}", params={"siteUrl": site, "apikey": key}).get("d") or []

    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("site_url")
        site = ctx.settings["site_url"]
        key = ctx.secret("api_key_secret", ctx.project.default_secrets.get("bing"))

        traffic = [{"date": parse_date(r.get("Date")), "clicks": r.get("Clicks"),
                    "impressions": r.get("Impressions")} for r in self.call("GetRankAndTrafficStats", site, key)]

        def stats(method, label):
            return [{"week_ending": parse_date(r.get("Date")), label: r.get("Query"),
                     "clicks": r.get("Clicks"), "impressions": r.get("Impressions"),
                     "avg_click_position": r.get("AvgClickPosition"),
                     "avg_impression_position": r.get("AvgImpressionPosition")}
                    for r in self.call(method, site, key)]

        qschema = lambda label: [("week_ending", "DATE"), (label, "STRING"), ("clicks", "INT64"),
                                 ("impressions", "INT64"), ("avg_click_position", "FLOAT64"),
                                 ("avg_impression_position", "FLOAT64")]
        return [
            TableData("bing_traffic_daily", [("date", "DATE"), ("clicks", "INT64"), ("impressions", "INT64")],
                      [r for r in traffic if r["date"]]),
            TableData("bing_queries", qschema("query"), stats("GetQueryStats", "query")),
            TableData("bing_pages", qschema("page"), stats("GetPageStats", "page")),
        ]
