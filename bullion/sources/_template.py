"""Template for a new source. Copy to bullion/sources/<name>.py, rename, then:

1. Import it in bullion/sources/__init__.py.
2. Add it to bullion/catalog.py with its category and "job".
3. Add a block for it in each client's YAML (clients/<slug>.yaml).
4. Optional: add a curated view in views/ so chatbots can read it.
5. Add a test in tests/ with a mocked API response.

Rules that keep the system simple:
- Return TableData; never write to BigQuery here (the runner does it and adds client_id
  and loaded_at to every row).
- Daily metrics: partition on `date` and list every day in ctx.days as partitions, so a
  re-run replaces those days. Snapshots (posts, products): partition on snapshot_date.
- Read secrets with ctx.secret("..._secret"); never put a secret in YAML or code.
- Prefer long format (metric, value) when the vendor renames metrics often.
"""
from __future__ import annotations

from ..http import request_json
from ..source import Context, Source, TableData, register


@register("example_vendor")  # the name clients/<slug>.yaml uses
class ExampleVendor(Source):
    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("account_id")
        token = ctx.secret("token_secret")
        rows = []
        for day in ctx.days:
            data = request_json("GET", "https://api.example.com/v1/stats",
                                params={"account": ctx.settings["account_id"], "date": day.isoformat()},
                                headers={"Authorization": f"Bearer {token}"})
            rows += [{"date": day.isoformat(), "metric": k, "value": float(v)}
                     for k, v in data.get("totals", {}).items()]
        return [TableData("daily", [("date", "DATE"), ("metric", "STRING"), ("value", "FLOAT64")],
                          rows, "date", [d.isoformat() for d in ctx.days])]
