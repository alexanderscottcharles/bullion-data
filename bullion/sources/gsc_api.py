"""Search Console via its API: the fallback when the bulk export won't set up, and the
way to backfill history (the API goes back 16 months; the bulk export starts the day
it's switched on).

Access: add the job's service account,
    bullion-runner@<project>.iam.gserviceaccount.com
as a user (Restricted is enough) on the client's Search Console property.
No secrets: the job signs in as that service account.

Use it in clients/<slug>.yaml:
    gsc:
      source: gsc_api
      site_url: https://example.com/      # exactly as the property is named; sc-domain:example.com for domain properties
Backfill once with:  python -m bullion.run --client <slug> --source gsc --days 480
"""
from __future__ import annotations

import logging
import urllib.parse

from ..source import Context, Source, TableData, register

log = logging.getLogger(__name__)

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
API = "https://searchconsole.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"
ROW_LIMIT = 25000


def session(project_id: str):
    """An authorized session with the Search Console scope.

    Cloud Run's built-in credentials only carry the cloud-platform scope, which Search
    Console rejects, so the job mints a token for its own service account with the
    right scope (needs Token Creator on itself; setup_project.sh grants it).
    """
    import google.auth
    from google.auth import impersonated_credentials
    from google.auth.transport.requests import AuthorizedSession

    source, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    target = f"bullion-runner@{project_id}.iam.gserviceaccount.com"
    creds = impersonated_credentials.Credentials(source_credentials=source, target_principal=target,
                                                 target_scopes=[SCOPE], lifetime=3600)
    return AuthorizedSession(creds)


def query(http, site: str, body: dict) -> list[dict]:
    """Every row for one request, following startRow paging."""
    url = API.format(site=urllib.parse.quote(site, safe=""))
    rows, start = [], 0
    while True:
        resp = http.post(url, json=dict(body, rowLimit=ROW_LIMIT, startRow=start), timeout=120)
        if resp.status_code == 403:
            raise PermissionError(f"Search Console refused access to {site}: add the bullion-runner service "
                                  f"account as a user on that property. ({resp.text[:300]})")
        resp.raise_for_status()
        batch = resp.json().get("rows", [])
        rows += batch
        if len(batch) < ROW_LIMIT:
            return rows
        start += ROW_LIMIT


@register("gsc_api")
class SearchConsoleApi(Source):
    http = None  # tests inject a fake

    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("site_url")
        site = ctx.settings["site_url"]
        http = self.http or session(ctx.project.project_id)
        days = [d.isoformat() for d in ctx.days]
        base = {"startDate": days[0], "endDate": days[-1], "type": "web", "dataState": "final"}

        site_rows = [{"date": r["keys"][0], "clicks": r.get("clicks"), "impressions": r.get("impressions"),
                      "ctr": r.get("ctr"), "position": r.get("position")}
                     for r in query(http, site, dict(base, dimensions=["date"]))]

        detail = []
        for day in days:  # one day per request keeps each under the row cap for most sites
            for r in query(http, site, dict(base, startDate=day, endDate=day, dimensions=["query", "page"])):
                q, page = r["keys"]
                detail.append({"date": day, "query": q, "page": page, "clicks": r.get("clicks"),
                               "impressions": r.get("impressions"), "ctr": r.get("ctr"),
                               "position": r.get("position")})

        metrics = [("clicks", "FLOAT64"), ("impressions", "FLOAT64"), ("ctr", "FLOAT64"), ("position", "FLOAT64")]
        return [
            TableData("gsc_site_daily", [("date", "DATE")] + metrics, site_rows, "date", days),
            TableData("gsc_query_page_daily", [("date", "DATE"), ("query", "STRING"), ("page", "STRING")] + metrics,
                      detail, "date", days),
        ]
