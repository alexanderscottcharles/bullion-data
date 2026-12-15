"""Meta ads (Facebook + Instagram + Messenger + Audience Network), from the Marketing API.

Replaces Google's Facebook Ads transfer: more detail, and no 60-day re-sign-in. It uses
the same Business Manager system user token as meta_organic, which needs ads_read; assign
each client's ad account to that system user.

What lands (dataset <slug>_meta_ads):
  campaigns, adsets, ads, creatives   - current settings + creative copy and media links
                                         (replaced whole each run; include paused/archived;
                                         Meta won't list deleted ones, but their results stay
                                         in the insights tables with their names)
  ad_insights_daily                   - one row per ad per day: spend, reach, clicks,
                                         video watch, quality rankings, purchases, revenue
  ad_actions_daily                    - every action Meta reports (purchase, add_to_cart,
                                         lead, link_click, video views...) per ad per day,
                                         with count and value per attribution window
  ad_breakdowns_daily                 - per ad per day, split by age+gender, country,
                                         platform+placement, and device
Conversions keep changing for up to 28 days, so each run re-pulls at least the last 28.

Settings: account_id ("act_123..." or digits). Optional: token_secret (else the project's
Meta system user token), attribution_windows (default ["7d_click", "1d_view"]).
"""
from __future__ import annotations

import datetime as dt
import json
import logging

from ..source import Context, Source, TableData, register
from .meta_organic import Unavailable, graph, paged, ts

log = logging.getLogger(__name__)

RESTATEMENT_DAYS = 28
CHUNK_DAYS = 30
PURCHASE_TYPES = ("omni_purchase", "purchase", "offsite_conversion.fb_pixel_purchase")
_BASE = ["ACTIVE", "PAUSED", "ARCHIVED", "IN_PROCESS", "WITH_ISSUES"]
STATUSES = {  # each list endpoint accepts its own statuses; deleted objects aren't allowed
    "campaigns": _BASE,
    "adsets": _BASE + ["CAMPAIGN_PAUSED"],
    "ads": _BASE + ["CAMPAIGN_PAUSED", "ADSET_PAUSED", "PENDING_REVIEW", "DISAPPROVED",
                    "PREAPPROVED", "PENDING_BILLING_INFO"],
}

CAMPAIGN_FIELDS = ("id,name,objective,status,effective_status,buying_type,bid_strategy,daily_budget,"
                   "lifetime_budget,budget_remaining,special_ad_categories,start_time,stop_time,"
                   "created_time,updated_time")
ADSET_FIELDS = ("id,name,campaign_id,status,effective_status,optimization_goal,billing_event,bid_strategy,"
                "bid_amount,daily_budget,lifetime_budget,destination_type,promoted_object,targeting,"
                "start_time,end_time,created_time,updated_time")
AD_FIELDS = "id,name,adset_id,campaign_id,status,effective_status,creative{id},created_time,updated_time"
CREATIVE_FIELDS = ("id,name,title,body,call_to_action_type,object_type,image_url,thumbnail_url,video_id,"
                   "link_url,instagram_permalink_url,effective_object_story_id,effective_instagram_media_id,"
                   "object_story_spec,asset_feed_spec")

INSIGHT_FIELDS = ["date_start", "account_currency", "campaign_id", "campaign_name", "adset_id", "adset_name",
                  "ad_id", "ad_name", "objective", "optimization_goal", "spend", "impressions", "reach",
                  "frequency", "clicks", "unique_clicks", "inline_link_clicks", "unique_inline_link_clicks",
                  "outbound_clicks", "cpm", "cpc", "ctr", "quality_ranking", "engagement_rate_ranking",
                  "conversion_rate_ranking", "actions", "action_values", "cost_per_action_type",
                  "purchase_roas", "video_play_actions", "video_thruplay_watched_actions",
                  "video_p25_watched_actions", "video_p50_watched_actions", "video_p75_watched_actions",
                  "video_p100_watched_actions", "video_avg_time_watched_actions"]
BREAKDOWN_FIELDS = ["date_start", "ad_id", "spend", "impressions", "reach", "clicks", "inline_link_clicks",
                    "actions", "action_values"]
BREAKDOWNS = {
    "age_gender": ["age", "gender"],
    "country": ["country"],
    "placement": ["publisher_platform", "platform_position"],
    "device": ["impression_device"],
}
VIDEO_FIELDS = {"video_play_actions": "video_plays", "video_thruplay_watched_actions": "video_thruplays",
                "video_p25_watched_actions": "video_p25", "video_p50_watched_actions": "video_p50",
                "video_p75_watched_actions": "video_p75", "video_p100_watched_actions": "video_p100",
                "video_avg_time_watched_actions": "video_avg_watch_seconds"}

S, F, D, T, I = "STRING", "FLOAT64", "DATE", "TIMESTAMP", "INT64"
INSIGHTS_SCHEMA = (
    [("date", D), ("currency", S), ("campaign_id", S), ("campaign_name", S), ("adset_id", S),
     ("adset_name", S), ("ad_id", S), ("ad_name", S), ("objective", S), ("optimization_goal", S),
     ("spend", F), ("impressions", I), ("reach", I), ("frequency", F), ("clicks", I), ("unique_clicks", I),
     ("link_clicks", I), ("unique_link_clicks", I), ("outbound_clicks", I), ("cpm", F), ("cpc", F), ("ctr", F),
     ("quality_ranking", S), ("engagement_rate_ranking", S), ("conversion_rate_ranking", S),
     ("purchases", F), ("purchase_value", F), ("add_to_cart", F), ("initiate_checkout", F),
     ("landing_page_views", F), ("purchase_roas", F)]
    + [(v, F) for v in VIDEO_FIELDS.values()])
ACTIONS_SCHEMA = [("date", D), ("ad_id", S), ("kind", S), ("action_type", S), ("value", F),
                  ("value_7d_click", F), ("value_1d_click", F), ("value_1d_view", F), ("value_28d_click", F)]
BREAKDOWN_SCHEMA = [("date", D), ("ad_id", S), ("breakdown", S), ("value_1", S), ("value_2", S),
                    ("spend", F), ("impressions", I), ("reach", I), ("clicks", I), ("link_clicks", I),
                    ("purchases", F), ("purchase_value", F)]


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _i(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _first(actions, types):
    """Value of the first action type present (Meta reports purchases under several names)."""
    by_type = {a.get("action_type"): a.get("value") for a in actions or []}
    for t in types:
        if t in by_type:
            return _f(by_type[t])
    return None


def _sum(actions):
    vals = [_f(a.get("value")) for a in actions or []]
    vals = [v for v in vals if v is not None]
    return sum(vals) if vals else None


def chunks(since: dt.date, until: dt.date):
    start = since
    while start <= until:
        end = min(until, start + dt.timedelta(days=CHUNK_DAYS - 1))
        yield start, end
        start = end + dt.timedelta(days=1)


def _json(v):
    return json.dumps(v, sort_keys=True) if v is not None else None


@register("meta_ads")
class MetaAds(Source):
    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("account_id")
        token = ctx.secret("token_secret", ctx.project.default_secrets.get("meta_organic"))
        acct = str(ctx.settings["account_id"]).strip()
        acct = acct if acct.startswith("act_") else f"act_{acct}"
        windows = ctx.settings.get("attribution_windows") or ["7d_click", "1d_view"]
        since = min(ctx.since, ctx.until - dt.timedelta(days=RESTATEMENT_DAYS - 1))
        days = [(since + dt.timedelta(days=n)).isoformat() for n in range((ctx.until - since).days + 1)]

        insights, actions, breakdowns = [], [], []
        for start, end in chunks(since, ctx.until):
            base = {"level": "ad", "time_increment": 1, "limit": 500,
                    "time_range": json.dumps({"since": start.isoformat(), "until": end.isoformat()}),
                    "action_attribution_windows": json.dumps(windows), "use_unified_attribution_setting": "true"}
            for r in paged(f"{acct}/insights", dict(base, fields=",".join(INSIGHT_FIELDS)), token):
                insights.append(self._insight_row(r))
                actions += self._action_rows(r)
            for name, dims in BREAKDOWNS.items():
                try:
                    for r in paged(f"{acct}/insights", dict(base, fields=",".join(BREAKDOWN_FIELDS),
                                                            breakdowns=",".join(dims)), token):
                        breakdowns.append(self._breakdown_row(r, name, dims))
                except Unavailable as e:
                    log.warning("[%s] meta_ads breakdown %s unavailable: %s", ctx.client.slug, name, e)

        def listing(edge, fields):
            """Everything not deleted; if Meta rejects the status filter, fall back to its default."""
            try:
                return list(paged(f"{acct}/{edge}", {"fields": fields, "limit": 200,
                                                      "effective_status": json.dumps(STATUSES[edge])}, token))
            except Unavailable as e:
                log.warning("[%s] meta_ads %s status filter rejected (%s); using Meta's default", ctx.client.slug, edge, e)
                return list(paged(f"{acct}/{edge}", {"fields": fields, "limit": 200}, token))

        campaigns = [self._flat(c, ["special_ad_categories"]) for c in listing("campaigns", CAMPAIGN_FIELDS)]
        adsets = [self._flat(a, ["promoted_object", "targeting"]) for a in listing("adsets", ADSET_FIELDS)]
        ads = []
        for a in listing("ads", AD_FIELDS):
            creative = (a.pop("creative", None) or {}).get("id")
            ads.append(dict(self._flat(a, []), creative_id=creative))
        creatives = [self._creative_row(c) for c in
                     paged(f"{acct}/adcreatives", {"fields": CREATIVE_FIELDS, "limit": 100}, token)]

        snap = lambda cols: [(c, T if c.endswith("_time") else S) for c in cols]
        return [
            TableData("ad_insights_daily", INSIGHTS_SCHEMA, insights, "date", days),
            TableData("ad_actions_daily", ACTIONS_SCHEMA, actions, "date", days),
            TableData("ad_breakdowns_daily", BREAKDOWN_SCHEMA, breakdowns, "date", days),
            TableData("campaigns", snap(CAMPAIGN_FIELDS.split(",")), campaigns),
            TableData("adsets", snap(ADSET_FIELDS.split(",")), adsets),
            TableData("ads", snap(["id", "name", "adset_id", "campaign_id", "status", "effective_status",
                                   "created_time", "updated_time", "creative_id"]), ads),
            TableData("creatives", [(c, S) for c in CREATIVE_FIELDS.split(",")] + [("link_url_resolved", S)],
                      creatives),
        ]

    @staticmethod
    def _flat(obj, json_fields):
        out = {}
        for k, v in obj.items():
            if k in json_fields or isinstance(v, (dict, list)):
                out[k] = _json(v)
            elif k.endswith("_time"):
                out[k] = ts(v)
            else:
                out[k] = None if v is None else str(v)
        return out

    @staticmethod
    def _creative_row(c):
        spec = c.get("object_story_spec") or {}
        link = (spec.get("link_data") or {}).get("link") or \
               (((spec.get("video_data") or {}).get("call_to_action") or {}).get("value") or {}).get("link")
        row = {k: (_json(v) if isinstance(v, (dict, list)) else (None if v is None else str(v)))
               for k, v in c.items()}
        row["link_url_resolved"] = c.get("link_url") or link
        return row

    @staticmethod
    def _insight_row(r):
        acts, vals = r.get("actions"), r.get("action_values")
        row = {
            "date": r["date_start"], "currency": r.get("account_currency"),
            "campaign_id": r.get("campaign_id"), "campaign_name": r.get("campaign_name"),
            "adset_id": r.get("adset_id"), "adset_name": r.get("adset_name"),
            "ad_id": r.get("ad_id"), "ad_name": r.get("ad_name"),
            "objective": r.get("objective"), "optimization_goal": r.get("optimization_goal"),
            "spend": _f(r.get("spend")), "impressions": _i(r.get("impressions")), "reach": _i(r.get("reach")),
            "frequency": _f(r.get("frequency")), "clicks": _i(r.get("clicks")),
            "unique_clicks": _i(r.get("unique_clicks")), "link_clicks": _i(r.get("inline_link_clicks")),
            "unique_link_clicks": _i(r.get("unique_inline_link_clicks")),
            "outbound_clicks": _i(_sum(r.get("outbound_clicks"))),
            "cpm": _f(r.get("cpm")), "cpc": _f(r.get("cpc")), "ctr": _f(r.get("ctr")),
            "quality_ranking": r.get("quality_ranking"), "engagement_rate_ranking": r.get("engagement_rate_ranking"),
            "conversion_rate_ranking": r.get("conversion_rate_ranking"),
            "purchases": _first(acts, PURCHASE_TYPES), "purchase_value": _first(vals, PURCHASE_TYPES),
            "add_to_cart": _first(acts, ("omni_add_to_cart", "add_to_cart", "offsite_conversion.fb_pixel_add_to_cart")),
            "initiate_checkout": _first(acts, ("omni_initiated_checkout", "initiate_checkout",
                                               "offsite_conversion.fb_pixel_initiate_checkout")),
            "landing_page_views": _first(acts, ("landing_page_view",)),
            "purchase_roas": _first(r.get("purchase_roas"), PURCHASE_TYPES),
        }
        for field, col in VIDEO_FIELDS.items():
            row[col] = _sum(r.get(field))
        return row

    @staticmethod
    def _action_rows(r):
        rows = []
        for kind, field in (("count", "actions"), ("value", "action_values"), ("cost_per", "cost_per_action_type")):
            for a in r.get(field) or []:
                rows.append({"date": r["date_start"], "ad_id": r.get("ad_id"), "kind": kind,
                             "action_type": a.get("action_type"), "value": _f(a.get("value")),
                             "value_7d_click": _f(a.get("7d_click")), "value_1d_click": _f(a.get("1d_click")),
                             "value_1d_view": _f(a.get("1d_view")), "value_28d_click": _f(a.get("28d_click"))})
        return rows

    @staticmethod
    def _breakdown_row(r, name, dims):
        return {"date": r["date_start"], "ad_id": r.get("ad_id"), "breakdown": name,
                "value_1": r.get(dims[0]), "value_2": r.get(dims[1]) if len(dims) > 1 else None,
                "spend": _f(r.get("spend")), "impressions": _i(r.get("impressions")), "reach": _i(r.get("reach")),
                "clicks": _i(r.get("clicks")), "link_clicks": _i(r.get("inline_link_clicks")),
                "purchases": _first(r.get("actions"), PURCHASE_TYPES),
                "purchase_value": _first(r.get("action_values"), PURCHASE_TYPES)}
