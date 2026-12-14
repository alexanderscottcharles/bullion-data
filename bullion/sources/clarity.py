"""Microsoft Clarity: daily on-site behavior (sessions, scroll depth, rage and dead clicks).

The Data Export API only returns the last 1-3 days, allows 10 requests per project per
day, and gives aggregates (no session recordings). So history starts the day this runs,
and each run uses 3 requests: site totals, by page URL, by device.
Auth: a project API token (Clarity > Settings > Data Export > Generate new API token).
"""
from __future__ import annotations

import logging

from ..http import request_json
from ..source import Context, Source, TableData, register

log = logging.getLogger(__name__)

URL = "https://www.clarity.ms/export-data/api/v1/project-live-insights"
BREAKDOWNS = [None, "URL", "Device"]  # 3 of the 10 daily requests; keep headroom for retries


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


@register("clarity")
class Clarity(Source):
    def fetch(self, ctx: Context) -> list[TableData]:
        token = ctx.secret("token_secret")
        day = ctx.until.isoformat()  # numOfDays=1 covers the 24 hours before the call
        rows = []
        for dim in BREAKDOWNS:
            params = {"numOfDays": "1"}
            if dim:
                params["dimension1"] = dim
            data = request_json("GET", URL, params=params, retries=1,
                                headers={"Authorization": f"Bearer {token}", "Content-type": "application/json"})
            for block in data if isinstance(data, list) else []:
                metric = block.get("metricName")
                for info in block.get("information") or []:
                    dim_value = str(info.get(dim, "")) if dim else ""
                    for field, raw in info.items():
                        if field == dim:
                            continue
                        value = _num(raw)
                        if value is not None:
                            rows.append({"date": day, "metric": metric, "dimension": dim or "",
                                         "dimension_value": dim_value, "field": field, "value": value})
        return [TableData("clarity_daily", [("date", "DATE"), ("metric", "STRING"), ("dimension", "STRING"),
                                            ("dimension_value", "STRING"), ("field", "STRING"),
                                            ("value", "FLOAT64")], rows, "date", [day])]
