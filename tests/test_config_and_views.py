"""Client configs, the runner's plan, and the view builder (dry-run, no BigQuery)."""
import re

import build_views
from bullion.catalog import CATALOG, path_for
from bullion.config import load_clients, load_project
from bullion.run import plan
from bullion.source import SOURCES


def test_real_client_files_load():
    clients = {c.slug: c for c in load_clients()}
    assert {"sleepeq", "priority"} <= set(clients)
    assert clients["sleepeq"].dataset_for("shopify") == "sleepeq_shopify"
    assert clients["sleepeq"].ai_dataset == "sleepeq_ai"


def test_every_client_source_is_known_and_runnable():
    for c in load_clients():
        for key in c.sources:
            impl = c.impl_for(key)
            assert key in CATALOG or impl in SOURCES, f"{c.slug}: unknown source {key}"
            if path_for(key, impl) == "job":
                assert impl in SOURCES, f"{c.slug}/{key}: job source '{impl}' has no code"


def test_plan_only_runs_job_sources():
    keys = {(c.slug, k) for c, k, _ in plan(load_clients())}
    assert ("sleepeq", "clarity") in keys and ("sleepeq", "subscriptions") in keys
    assert ("sleepeq", "shopify") not in keys and ("sleepeq", "ga4") not in keys
    assert ("priority", "tiktok_shop") in keys


def test_every_view_part_names_a_known_source():
    for view, parts in build_views.parts().items():
        assert parts, f"views/{view} has no parts"
        for p in parts:
            assert p.source in CATALOG, f"{p.path}: '{p.source}' isn't in bullion/catalog.py"


def test_render_fills_every_token():
    project = load_project()
    client = next(c for c in load_clients() if c.slug == "priority")
    client.sources["google_ads"]["customer_id"] = "123-456-7890"
    client.sources["merchant_center"]["merchant_id"] = "555"
    client.sources["ga4"]["property_id"] = "999"
    for view, parts in build_views.parts().items():
        for p in parts:
            if p.source not in client.sources:
                continue
            sql, refs = build_views.render(p.path.read_text(), project, client)
            assert "${" not in sql, f"{p.path}: unreplaced token"
            assert "{customer_id}" not in sql and "{merchant_id}" not in sql
            for ref in refs:
                assert ref.startswith("bullion-data.")
    sql, _ = build_views.render((build_views.VIEWS_DIR / "ads_daily/google_ads.sql").read_text(), project, client)
    assert "`bullion-data.priority_google_ads.ads_CampaignBasicStats_1234567890`" in sql
    sql, refs = build_views.render((build_views.VIEWS_DIR / "traffic_daily/ga4.sql").read_text(), project, client)
    assert "`bullion-data.analytics_999.events_*`" in sql and refs == ["bullion-data.analytics_999."]


def test_union_parts_line_up():
    """Parts of the same view must return the same number of columns."""
    def top_level_columns(sql):
        body = build_views.strip_comments(sql)
        # the outer SELECT starts a line (CTE bodies are indented) and runs to the next unindented FROM
        selects = re.findall(r"^SELECT(.*?)^FROM", body, flags=re.S | re.M)
        cols, depth, cur = [], 0, ""
        for ch in selects[-1]:
            depth += ch in "("
            depth -= ch in ")"
            if ch == "," and depth == 0:
                cols.append(cur)
                cur = ""
            else:
                cur += ch
        return len(cols) + 1

    for view, parts in build_views.parts().items():
        counts = {p.path.name: top_level_columns(p.path.read_text()) for p in parts if "SELECT *" not in p.path.read_text()}
        assert len(set(counts.values())) <= 1, f"views/{view}: parts disagree on column count {counts}"


def test_dry_run_builds_a_view_per_category(capsys):
    project = load_project()
    client = next(c for c in load_clients() if c.slug == "priority")
    build_views.build_client(project, client, None, dry_run=True)
    out = capsys.readouterr().out
    for view in ["traffic_daily", "search_daily", "ads_daily", "orders_daily", "social_posts",
                 "affiliate_orders", "ai_visibility", "reviews", "subscriptions"]:
        assert f"priority_ai.{view}`" in out
    assert out.count("-- part:") >= 20
    assert "UNION ALL" in out
