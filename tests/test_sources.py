"""Every source against mocked API responses: no network, no BigQuery."""
import datetime as dt
import json

import pytest

from bullion import sources  # noqa: F401
from bullion.bq import with_meta
from bullion.http import ApiError
from bullion.source import SOURCES
from bullion.sources import bing, clarity, meta_organic, tiktok_ads, tiktok_organic, tiktok_shop, vendor_export


def by_name(tables):
    return {t.name: t for t in tables}


def check_schema(table):
    cols = {c for c, _ in table.schema}
    for r in table.rows:
        extra = set(r) - cols
        assert not extra, f"{table.name}: row has columns not in schema: {extra}"
    if table.partition_field:
        assert table.partition_field in cols


def test_every_source_registered():
    assert {"meta_organic", "clarity", "bing", "tiktok_ads", "tiktok_organic", "tiktok_shop",
            "vendor_export"} <= set(SOURCES)


def test_clarity(make_ctx, monkeypatch):
    calls = []

    def fake(method, url, params=None, headers=None, **kw):
        calls.append(params)
        dim = params.get("dimension1")
        info = {"totalSessionCount": "120", "pagesPerSessionPercentage": 1.5}
        if dim:
            info[dim] = "/pdp" if dim == "URL" else "Mobile"
        return [{"metricName": "Traffic", "information": [info]}]

    monkeypatch.setattr(clarity, "request_json", fake)
    ctx = make_ctx("clarity", {"token_secret": "clarity-token-acme"}, secrets={"clarity-token-acme": "t"})
    (t,) = SOURCES["clarity"]().fetch(ctx)
    assert len(calls) == 3  # stays well under Clarity's 10 requests a day
    assert t.partitions == ["2026-12-13"]
    assert {r["dimension"] for r in t.rows} == {"", "URL", "Device"}
    assert any(r["dimension_value"] == "/pdp" and r["value"] == 120.0 for r in t.rows)
    check_schema(t)


def test_bing(make_ctx, monkeypatch):
    def fake(method, url, params=None, **kw):
        if url.endswith("GetRankAndTrafficStats"):
            return {"d": [{"Clicks": 3, "Impressions": 40, "Date": "/Date(1765612800000-0800)/"}]}
        return {"d": [{"Query": "sleep gummies", "Clicks": 2, "Impressions": 30, "AvgClickPosition": 4.1,
                       "AvgImpressionPosition": 6.2, "Date": "/Date(1765612800000-0800)/"}]}

    monkeypatch.setattr(bing, "request_json", fake)
    ctx = make_ctx("bing", {"site_url": "https://acme.com/"}, secrets={"bing-webmaster-api-key": "k"})
    t = by_name(SOURCES["bing"]().fetch(ctx))
    assert t["bing_traffic_daily"].rows == [{"date": "2025-12-13", "clicks": 3, "impressions": 40}]
    assert t["bing_queries"].rows[0]["query"] == "sleep gummies"
    assert t["bing_pages"].rows[0]["page"] == "sleep gummies"
    for table in t.values():
        check_schema(table)
        assert table.partition_field is None  # full history every call: replace whole


def test_bing_date_parsing():
    assert bing.parse_date("/Date(1399014000000-0700)/") == "2014-05-02"
    assert bing.parse_date("nonsense") is None


def test_tiktok_ads_pages_and_chunks(make_ctx, monkeypatch):
    seen = []

    def fake(method, url, params=None, headers=None, retry_if=None, **kw):
        seen.append((params["start_date"], params["page"]))
        assert json.loads(params["dimensions"]) == ["campaign_id", "stat_time_day"]
        total = 2
        return {"code": 0, "data": {"page_info": {"total_page": total}, "list": [
            {"dimensions": {"campaign_id": 1, "stat_time_day": f"{params['start_date']} 00:00:00"},
             "metrics": {"campaign_name": "Prospecting", "spend": "10.5", "impressions": "1000",
                         "clicks": "20", "conversion": "2"}}]}}

    monkeypatch.setattr(tiktok_ads, "request_json", fake)
    ctx = make_ctx("tiktok_ads", {"advertiser_id": "123", "token_secret": "tt"}, secrets={"tt": "x"})
    (t,) = SOURCES["tiktok_ads"]().fetch(ctx)
    assert seen == [("2026-12-11", 1), ("2026-12-11", 2)]
    assert t.rows[0]["spend"] == 10.5 and t.rows[0]["date"] == "2026-12-11"
    assert t.partitions == ["2026-12-11", "2026-12-12", "2026-12-13"]
    check_schema(t)


def test_tiktok_ads_api_error(make_ctx, monkeypatch):
    monkeypatch.setattr(tiktok_ads, "request_json", lambda *a, **k: {"code": 40001, "message": "bad token"})
    ctx = make_ctx("tiktok_ads", {"advertiser_id": "123", "token_secret": "tt"}, secrets={"tt": "x"})
    with pytest.raises(ApiError):
        SOURCES["tiktok_ads"]().fetch(ctx)


def test_tiktok_ads_requires_ids(make_ctx):
    ctx = make_ctx("tiktok_ads", {"advertiser_id": "REPLACE_ME", "token_secret": "tt"})
    with pytest.raises(ValueError, match="advertiser_id"):
        SOURCES["tiktok_ads"]().fetch(ctx)


def test_tiktok_organic(make_ctx, monkeypatch):
    now = int(dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc).timestamp())
    old = int(dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    pages = iter([
        {"videos": [{"item_id": "v1", "create_time": now, "video_views": 500, "likes": 40}],
         "has_more": True, "cursor": "c2"},
        {"videos": [{"item_id": "v0", "create_time": old, "video_views": 9}], "has_more": True, "cursor": "c3"},
    ])

    def fake(path, params, token):
        if path == "business/get/":
            return {"metrics": [{"date": "2026-12-12", "followers_count": 1000, "video_views": 300}]}
        return next(pages)

    monkeypatch.setattr(tiktok_organic, "tiktok_get", fake)
    refreshed = []
    monkeypatch.setattr(tiktok_organic, "refresher",
                        lambda app_id, secret: lambda rt: (refreshed.append(rt) or ("fresh", rt)))
    ctx = make_ctx("tiktok_organic", {"business_id": "b1", "app_id": "a1", "app_secret_secret": "as",
                                      "refresh_token_secret": "rt"}, secrets={"as": "x", "rt": "r1"})
    t = by_name(SOURCES["tiktok_organic"]().fetch(ctx))
    assert {(r["metric"], r["value"]) for r in t["account_daily"].rows} == {("followers_count", 1000.0),
                                                                           ("video_views", 300.0)}
    assert [r["video_id"] for r in t["videos"].rows] == ["v1"]  # stops at videos older than 90 days
    assert refreshed == ["r1"]  # access token renewed from the stored refresh token
    for table in t.values():
        check_schema(table)


def test_tiktok_shop_signature_is_stable():
    sig = tiktok_shop.sign("/x/y", {"b": "2", "a": "1", "sign": "ignored", "access_token": "ignored"}, "{}", "s3cret")
    assert sig == tiktok_shop.sign("/x/y", {"a": "1", "b": "2"}, "{}", "s3cret")
    assert len(sig) == 64


def test_tiktok_shop(make_ctx, monkeypatch):
    created = int(dt.datetime(2026, 12, 12, 15, tzinfo=dt.timezone.utc).timestamp())
    responses = iter([
        {"code": 0, "data": {"orders": [{"order_id": "o1", "create_time": created, "creator_username": "sam"}],
                             "next_page_token": "p2"}},
        {"code": 0, "data": {"orders": [], "next_page_token": ""}},
    ])
    sent = []

    def fake(method, url, params=None, data=None, headers=None, **kw):
        sent.append(params)
        assert "x-tts-access-token" in headers
        return next(responses)

    monkeypatch.setattr(tiktok_shop, "request_json", fake)
    monkeypatch.setattr(tiktok_shop, "refresher", lambda key, secret: lambda rt: ("tok", rt))
    ctx = make_ctx("tiktok_shop", {"app_key_secret": "k", "app_secret_secret": "s", "refresh_token_secret": "t",
                                   "shop_cipher": "cph"}, secrets={"k": "key", "s": "secret", "t": "rtok"})
    (t,) = SOURCES["tiktok_shop"]().fetch(ctx)
    assert t.rows[0]["order_id"] == "o1" and t.rows[0]["date"] == "2026-12-12"
    assert sent[1]["page_token"] == "p2" and all("sign" in p for p in sent)
    check_schema(t)


def test_meta_organic_skips_retired_metrics(make_ctx, monkeypatch):
    today = dt.date(2026, 12, 14)

    def fake(method, url, params=None, retry_if=None, **kw):
        metric = params.get("metric")
        if params.get("fields") == "access_token":
            return {"access_token": "page-token"}
        if metric == "page_video_views":
            raise ApiError("bad", 400, {"error": {"code": 100, "message": "retired"}})
        if url.endswith("/posts"):
            return {"data": [{"id": "p1", "created_time": "2026-12-12T10:00:00+0000", "message": "hi"},
                             {"id": "old", "created_time": "2020-01-01T00:00:00+0000"}]}
        if url.endswith("/media"):
            return {"data": [{"id": "m1", "timestamp": "2026-12-12T10:00:00+0000", "media_product_type": "REELS"}]}
        if url.endswith("/stories"):
            return {"data": []}
        if params.get("metric_type") == "total_value":
            return {"data": [{"name": metric, "total_value": {"value": 5}}]}
        if params.get("period") == "day":
            return {"data": [{"name": metric, "values": [
                {"value": {"paid": 2, "organic": 8} if metric == "page_media_view" else 10,
                 "end_time": (today - dt.timedelta(days=i)).isoformat() + "T08:00:00+0000"} for i in range(6)]}]}
        return {"data": [{"name": metric, "values": [{"value": 3}]}]}

    monkeypatch.setattr(meta_organic, "request_json", fake)
    ctx = make_ctx("meta_organic", {"fb_page_id": "123", "ig_user_id": "456"},
                   secrets={"meta-system-user-token": "tok"})
    t = by_name(SOURCES["meta_organic"]().fetch(ctx))
    assert set(t) == {"fb_page_insights_daily", "fb_posts", "fb_post_insights", "ig_account_insights_daily",
                      "ig_account_breakdowns_daily", "ig_audience", "ig_media", "ig_media_insights", "ig_comments"}
    assert t["fb_posts"].rows[0]["created_time"] == "2026-12-12T10:00:00+00:00"  # BigQuery-friendly offset
    fb = t["fb_page_insights_daily"]
    assert {r["date"] for r in fb.rows} == {"2026-12-11", "2026-12-12", "2026-12-13"}
    assert "page_video_views" not in {r["metric"] for r in fb.rows}
    assert {r["breakdown"] for r in fb.rows if r["metric"] == "page_media_view"} == {"paid", "organic"}
    assert [p["post_id"] for p in t["fb_posts"].rows] == ["p1"]
    for table in t.values():
        check_schema(table)


def test_meta_organic_facebook_only(make_ctx, monkeypatch):
    monkeypatch.setattr(meta_organic, "request_json",
                        lambda *a, params=None, **k: {"access_token": "pt"} if params.get("fields") == "access_token"
                        else {"data": []})
    ctx = make_ctx("meta_organic", {"fb_page_id": "123"}, secrets={"meta-system-user-token": "tok"})
    names = {t.name for t in SOURCES["meta_organic"]().fetch(ctx)}
    assert names == {"fb_page_insights_daily", "fb_posts", "fb_post_insights"}


def test_vendor_export(make_ctx, monkeypatch):
    files = [("acme/reviews/2026-12.csv", "Review ID,Star Rating,Body\n1,5,Great\n2,2,\"Meh, ok\"\n"),
             ("acme/reviews/extra.json", json.dumps([{"Review ID": 3, "Star Rating": 4, "tags": ["a"]}]))]
    monkeypatch.setattr(vendor_export.VendorExport, "list_files", lambda self, uri: iter(files))
    ctx = make_ctx("reviews", {"source": "vendor_export", "gcs_uri": "gs://b/acme/reviews/*"})
    (t,) = SOURCES["vendor_export"]().fetch(ctx)
    assert t.name == "reviews" and t.partition_field is None
    assert {"review_id", "star_rating", "body", "tags", "_file", "_row"} <= {c for c, _ in t.schema}
    assert t.rows[1]["body"] == "Meh, ok" and t.rows[2]["tags"] == '["a"]'
    check_schema(t)


def test_vendor_export_nothing_dropped_yet(make_ctx, monkeypatch):
    monkeypatch.setattr(vendor_export.VendorExport, "list_files", lambda self, uri: iter([]))
    ctx = make_ctx("salience", {"source": "vendor_export", "gcs_uri": "gs://b/acme/salience/*.csv"})
    assert SOURCES["vendor_export"]().fetch(ctx) == []


def test_vendor_export_uri():
    assert vendor_export.split_uri("gs://bucket/a/b/*.csv") == ("bucket", "a/b/", "a/b/*.csv")
    with pytest.raises(ValueError):
        vendor_export.split_uri("s3://nope")


def test_with_meta_adds_columns():
    from bullion.source import TableData
    t = with_meta(TableData("x", [("date", "DATE")], [{"date": "2026-12-13"}], "date"), "acme", "2026-12-14T00:00:00Z")
    assert ("client_id", "STRING") in t.schema and t.rows[0]["client_id"] == "acme"
    assert t.partition_list() == ["2026-12-13"]


class FakeResp:
    def __init__(self, rows, status=200):
        self.status_code, self._rows, self.text = status, rows, ""

    def json(self):
        return {"rows": self._rows}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeHttp:
    def __init__(self):
        self.bodies = []

    def post(self, url, json=None, timeout=None):
        self.bodies.append((url, json))
        if json["dimensions"] == ["date"]:
            return FakeResp([{"keys": ["2026-12-12"], "clicks": 5, "impressions": 100, "ctr": 0.05, "position": 8.2}])
        return FakeResp([{"keys": ["sleep gummies", "https://sleepeq.co/"], "clicks": 2, "impressions": 30,
                          "ctr": 0.07, "position": 4.0}])


def test_gsc_api(make_ctx):
    from bullion.sources import gsc_api
    src = SOURCES["gsc_api"]()
    src.http = FakeHttp()
    ctx = make_ctx("gsc", {"source": "gsc_api", "site_url": "https://sleepeq.co/"})
    t = by_name(src.fetch(ctx))
    assert t["gsc_site_daily"].rows[0]["clicks"] == 5
    assert len(t["gsc_query_page_daily"].rows) == 3  # one request per day in the window
    assert "https%3A%2F%2Fsleepeq.co%2F" in src.http.bodies[0][0]
    assert all(b["type"] == "web" for _, b in src.http.bodies)
    for table in t.values():
        check_schema(table)


def test_meta_ads(make_ctx, monkeypatch):
    calls = []

    def fake(method, url, params=None, retry_if=None, **kw):
        calls.append((url, params))
        if url.endswith("/insights") and "breakdowns" in params:
            if params["breakdowns"] == "impression_device":
                raise ApiError("bad", 400, {"error": {"code": 100, "message": "nope"}})
            dims = params["breakdowns"].split(",")
            return {"data": [dict({d: f"{d}-x" for d in dims}, date_start="2026-12-12", ad_id="a1", spend="5",
                                  actions=[{"action_type": "omni_purchase", "value": "1"}])]}
        if url.endswith("/insights"):
            return {"data": [{"date_start": "2026-12-12", "ad_id": "a1", "ad_name": "Hook A", "campaign_id": "c1",
                              "spend": "10.5", "impressions": "1000", "inline_link_clicks": "20",
                              "actions": [{"action_type": "omni_purchase", "value": "2", "7d_click": "2"},
                                          {"action_type": "link_click", "value": "20"}],
                              "action_values": [{"action_type": "omni_purchase", "value": "84"}],
                              "purchase_roas": [{"action_type": "omni_purchase", "value": "8"}],
                              "video_play_actions": [{"action_type": "video_view", "value": "300"}]}]}
        if url.endswith("/ads"):
            return {"data": [{"id": "a1", "name": "Hook A", "creative": {"id": "cr1"},
                              "created_time": "2026-12-01T10:00:00-0800"}]}
        if url.endswith("/adcreatives"):
            return {"data": [{"id": "cr1", "body": "Sleep better", "object_story_spec":
                              {"link_data": {"link": "https://sleepeq.co/x"}}}]}
        if url.endswith("/adsets"):
            return {"data": [{"id": "s1", "targeting": {"age_min": 25}}]}
        return {"data": [{"id": "c1", "name": "Prospecting"}]}

    monkeypatch.setattr(meta_organic, "request_json", fake)
    ctx = make_ctx("meta_ads", {"account_id": "123"}, secrets={"meta-system-user-token": "tok"})
    t = by_name(SOURCES["meta_ads"]().fetch(ctx))
    ins = t["ad_insights_daily"]
    row = ins.rows[0]
    assert row["spend"] == 10.5 and row["purchases"] == 2 and row["purchase_value"] == 84 and row["video_plays"] == 300
    assert len(ins.partitions) >= 28  # always re-pulls the attribution window
    assert {r["kind"] for r in t["ad_actions_daily"].rows} == {"count", "value"}
    assert {r["breakdown"] for r in t["ad_breakdowns_daily"].rows} == {"age_gender", "country", "placement"}
    assert t["ads"].rows[0]["creative_id"] == "cr1" and t["ads"].rows[0]["created_time"].endswith("-08:00")
    assert t["creatives"].rows[0]["link_url_resolved"] == "https://sleepeq.co/x"
    assert all(u.split("/v")[-1].split("/")[1] == "act_123" for u, _ in calls)
    for table in t.values():
        check_schema(table)
