"""Organic Facebook Page + Instagram, from Meta's Graph API.

Google's Facebook Ads connector covers ads only; this covers the rest.
Auth: one Business Manager *system user* token (doesn't expire) with pages_show_list,
pages_read_engagement, read_insights, instagram_basic, instagram_manage_insights,
instagram_manage_comments (comment text) and ads_read (meta_ads uses the same token).
Assign each client's Page, Instagram account and ad account to that system user.

Instagram tables: account metrics daily (+ split by content type and followers vs not),
audience demographics, every post/reel/story from the last 180 days re-snapshotted daily
with ~15 metrics each, and comment text (no usernames) on the last 30 days of posts.
Stories vanish after 24 hours, so their only record is what the nightly run catches.

Metric tables are long format (metric, breakdown, value): when Meta retires a metric,
it's logged and skipped instead of breaking the run or the schema.
"""
from __future__ import annotations

import datetime as dt
import logging
import os

from ..http import ApiError, request_json
from ..source import Context, Source, TableData, register

log = logging.getLogger(__name__)

GRAPH = f"https://graph.facebook.com/{os.environ.get('META_GRAPH_VERSION', 'v26.0')}"
POST_WINDOW_DAYS = 180       # posts/media re-snapshotted each run; override with post_window_days
COMMENT_WINDOW_DAYS = 30     # comment text pulled for media this recent

# Meta renames these often; check https://developers.facebook.com/docs/graph-api/changelog
FB_PAGE_METRICS = ["page_total_media_view_unique", "page_media_view", "page_follows",
                   "page_daily_follows_unique", "page_daily_unfollows_unique",
                   "page_post_engagements", "page_video_views"]
FB_POST_METRICS = ["post_total_media_view_unique", "post_media_view",
                   "post_reactions_by_type_total", "post_clicks"]
IG_DAILY_METRICS = ["reach", "follower_count"]
IG_TOTAL_VALUE_METRICS = ["views", "accounts_engaged", "total_interactions", "likes", "comments",
                          "shares", "saves", "replies", "profile_links_taps"]
IG_BREAKDOWN_METRICS = {  # daily totals split by content type / followers vs not
    "views": ["media_product_type", "follow_type"],
    "reach": ["media_product_type", "follow_type"],
    "total_interactions": ["media_product_type"],
}
IG_AUDIENCE = [  # (metric, timeframe or None) x breakdowns age, gender, country, city
    ("follower_demographics", None),
    ("engaged_audience_demographics", "this_month"),   # Meta allows this_week / this_month only
    ("reached_audience_demographics", "this_month"),
]
_COMMON = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
           "profile_visits", "profile_activity", "follows", "reposts",
           "total_views", "total_likes", "total_comments"]
# Only exist when the post was shared to Facebook too; asked for separately so a miss
# doesn't make every other metric fall back to one call each.
IG_CROSSPOST_METRICS = ["facebook_views", "crossposted_views"]
IG_MEDIA_METRICS = {
    "FEED": _COMMON,
    "REELS": _COMMON + ["ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate"],
    "STORY": ["views", "reach", "replies", "shares", "total_interactions", "navigation",
              "profile_visits", "profile_activity", "follows"],
}
RETRYABLE = {1, 2, 4, 17, 32, 341, 613, 80000, 80001, 80002, 80003, 80004, 80005, 80014}

S, F, D, T, I = "STRING", "FLOAT64", "DATE", "TIMESTAMP", "INT64"
METRIC_DAILY = lambda id_col: [(id_col, S), ("date", D), ("metric", S), ("breakdown", S), ("value", F)]
METRIC_SNAPSHOT = lambda id_col: [(id_col, S), ("metric", S), ("breakdown", S), ("value", F), ("snapshot_date", D)]


class Unavailable(Exception):
    pass


def _retry(body):
    return isinstance(body, dict) and (body.get("error") or {}).get("code") in RETRYABLE


def graph(path, params, token):
    url = path if path.startswith("http") else f"{GRAPH}/{path}"
    try:
        return request_json("GET", url, params=dict(params, access_token=token), retry_if=_retry)
    except ApiError as e:
        err = (e.body or {}).get("error", {}) if isinstance(e.body, dict) else {}
        if err.get("code") == 100:  # invalid parameter: usually a retired or unsupported metric
            raise Unavailable(err.get("message", str(e)))
        raise


def paged(path, params, token, stop=None):
    data = graph(path, params, token)
    while True:
        for item in data.get("data", []):
            if stop and stop(item):
                return
            yield item
        nxt = (data.get("paging") or {}).get("next")
        if not nxt:
            return
        data = graph(nxt, {}, token)


def flatten(value):
    """Insight values are a number or {breakdown: number}; return [(breakdown, value)]."""
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [("", float(value))]
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append((str(k), float(v)))
            elif isinstance(v, dict):
                out += [(f"{k}.{kk}", float(vv)) for kk, vv in v.items()
                        if isinstance(vv, (int, float)) and not isinstance(vv, bool)]
        return out
    return []


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def day_of(end_time: str) -> dt.date:
    # period=day values are stamped with the END of the day they cover
    return (dt.datetime.fromisoformat(end_time.replace("Z", "+00:00").replace("+0000", "+00:00"))
            - dt.timedelta(days=1)).date()


def ts(value):
    """Meta's '2026-12-01T10:00:00+0000' -> BigQuery-friendly '+00:00' offset."""
    if not value or len(value) < 5:
        return value
    tail = value[-5:]
    if tail[0] in "+-" and tail[1:].isdigit():
        return f"{value[:-5]}{tail[:3]}:{tail[3:]}"
    return value


def unix(d: dt.date) -> int:
    return int(dt.datetime.combine(d, dt.time(), dt.timezone.utc).timestamp())


@register("meta_organic")
class MetaOrganic(Source):
    def fetch(self, ctx: Context) -> list[TableData]:
        token = ctx.secret("token_secret", ctx.project.default_secrets.get("meta_organic"))
        days = [d.isoformat() for d in ctx.days]
        snap = [ctx.today.isoformat()]
        cutoff = ctx.today - dt.timedelta(days=int(ctx.settings.get("post_window_days") or POST_WINDOW_DAYS))
        out = []
        slug = ctx.client.slug

        page_id = ctx.settings.get("fb_page_id")
        if page_id and not str(page_id).startswith("REPLACE_ME"):
            ptoken = graph(page_id, {"fields": "access_token"}, token)["access_token"]
            out.append(TableData("fb_page_insights_daily", METRIC_DAILY("page_id"),
                                 self._fb_daily(slug, page_id, ptoken, ctx), "date", days))
            posts, pins = self._fb_posts(slug, page_id, ptoken, cutoff, ctx.today)
            out.append(TableData("fb_posts", [("page_id", S), ("post_id", S), ("created_time", T),
                                              ("message", S), ("permalink_url", S), ("status_type", S),
                                              ("shares", I), ("snapshot_date", D)],
                                 posts, "snapshot_date", snap))
            out.append(TableData("fb_post_insights", METRIC_SNAPSHOT("post_id"), pins, "snapshot_date", snap))

        ig_id = ctx.settings.get("ig_user_id")
        if ig_id and not str(ig_id).startswith("REPLACE_ME"):
            out.append(TableData("ig_account_insights_daily", METRIC_DAILY("ig_user_id"),
                                 self._ig_daily(slug, ig_id, token, ctx), "date", days))
            out.append(TableData("ig_account_breakdowns_daily",
                                 [("ig_user_id", S), ("date", D), ("metric", S), ("breakdown_type", S),
                                  ("breakdown", S), ("value", F)],
                                 self._ig_breakdowns(slug, ig_id, token, ctx), "date", days))
            out.append(TableData("ig_audience", [("ig_user_id", S), ("metric", S), ("timeframe", S),
                                                 ("breakdown_type", S), ("breakdown", S), ("value", F),
                                                 ("snapshot_date", D)],
                                 self._ig_audience(slug, ig_id, token, ctx.today), "snapshot_date", snap))
            media, mins = self._ig_media(slug, ig_id, token, cutoff, ctx.today)
            out.append(TableData("ig_media", [("ig_user_id", S), ("media_id", S), ("timestamp", T),
                                              ("media_type", S), ("media_product_type", S), ("caption", S),
                                              ("permalink", S), ("like_count", I), ("comments_count", I),
                                              ("thumbnail_url", S), ("snapshot_date", D)], media, "snapshot_date", snap))
            out.append(TableData("ig_media_insights", METRIC_SNAPSHOT("media_id"), mins, "snapshot_date", snap))
            comments = self._ig_comments(slug, media, token, ctx.today)
            out.append(TableData("ig_comments", [("media_id", S), ("comment_id", S), ("timestamp", T),
                                                 ("text", S), ("like_count", I), ("reply_count", I),
                                                 ("snapshot_date", D)], comments, "snapshot_date", snap))

        if not out:
            raise ValueError(f"[{slug}] meta_organic: set fb_page_id and/or ig_user_id")
        return out

    def _fb_daily(self, slug, page_id, ptoken, ctx):
        rows = []
        for metric in FB_PAGE_METRICS:
            try:
                data = graph(f"{page_id}/insights", {"metric": metric, "period": "day",
                                                      "since": unix(ctx.since),
                                                      "until": unix(ctx.until + dt.timedelta(days=1))}, ptoken)
            except Unavailable as e:
                log.warning("[%s] FB page metric %s unavailable: %s", slug, metric, e)
                continue
            for series in data.get("data", []):
                for pt in series.get("values", []):
                    d = day_of(pt["end_time"])
                    if ctx.since <= d <= ctx.until:
                        rows += [{"page_id": page_id, "date": d.isoformat(), "metric": metric,
                                  "breakdown": b, "value": v} for b, v in flatten(pt.get("value"))]
        return rows

    def _fb_posts(self, slug, page_id, ptoken, cutoff, today):
        posts, insights = [], []
        fields = "id,created_time,message,permalink_url,status_type,shares"
        for p in paged(f"{page_id}/posts", {"fields": fields, "limit": 50}, ptoken,
                       stop=lambda it: it["created_time"][:10] < cutoff.isoformat()):
            posts.append({"page_id": page_id, "post_id": p["id"], "created_time": ts(p["created_time"]),
                          "message": p.get("message"), "permalink_url": p.get("permalink_url"),
                          "status_type": p.get("status_type"), "shares": (p.get("shares") or {}).get("count"),
                          "snapshot_date": today.isoformat()})
            for metric in FB_POST_METRICS:
                try:
                    data = graph(f"{p['id']}/insights", {"metric": metric}, ptoken)
                except Unavailable as e:
                    log.warning("[%s] FB post metric %s unavailable: %s", slug, metric, e)
                    continue
                for series in data.get("data", []):
                    for pt in series.get("values", [])[:1]:
                        insights += [{"post_id": p["id"], "metric": metric, "breakdown": b, "value": v,
                                      "snapshot_date": today.isoformat()} for b, v in flatten(pt.get("value"))]
        return posts, insights

    def _ig_daily(self, slug, ig_id, token, ctx):
        rows = []
        for metric in IG_DAILY_METRICS:
            try:
                data = graph(f"{ig_id}/insights", {"metric": metric, "period": "day",
                                                   "since": unix(ctx.since),
                                                   "until": unix(ctx.until + dt.timedelta(days=1))}, token)
            except Unavailable as e:
                log.warning("[%s] IG metric %s unavailable: %s", slug, metric, e)
                continue
            for series in data.get("data", []):
                for pt in series.get("values", []):
                    d = day_of(pt["end_time"])
                    if ctx.since <= d <= ctx.until:
                        rows += [{"ig_user_id": ig_id, "date": d.isoformat(), "metric": metric,
                                  "breakdown": b, "value": v} for b, v in flatten(pt.get("value"))]
        # total_value metrics only answer for a range, so ask one day at a time
        warned = set()
        for d in ctx.days:
            for metric in IG_TOTAL_VALUE_METRICS:
                try:
                    data = graph(f"{ig_id}/insights", {"metric": metric, "period": "day",
                                                       "metric_type": "total_value", "since": unix(d),
                                                       "until": unix(d + dt.timedelta(days=1))}, token)
                except Unavailable as e:
                    if metric not in warned:
                        log.warning("[%s] IG metric %s unavailable: %s", slug, metric, e)
                        warned.add(metric)
                    continue
                for series in data.get("data", []):
                    tv = series.get("total_value") or {}
                    if "value" in tv:
                        rows.append({"ig_user_id": ig_id, "date": d.isoformat(), "metric": metric,
                                     "breakdown": "", "value": float(tv["value"])})
        return rows

    def _ig_media(self, slug, ig_id, token, cutoff, today):
        media, insights = [], []
        fields = ("id,timestamp,media_type,media_product_type,caption,permalink,like_count,comments_count,"
                  "thumbnail_url,media_url,shortcode,is_shared_to_feed")
        items = list(paged(f"{ig_id}/media", {"fields": fields, "limit": 50}, token,
                           stop=lambda it: it["timestamp"][:10] < cutoff.isoformat()))
        try:  # stories expire after 24h and aren't in /media
            items += list(paged(f"{ig_id}/stories", {"fields": fields}, token))
        except Unavailable:
            pass
        for m in items:
            media.append({"ig_user_id": ig_id, "media_id": m["id"], "timestamp": ts(m["timestamp"]),
                          "media_type": m.get("media_type"), "media_product_type": m.get("media_product_type"),
                          "caption": m.get("caption"), "permalink": m.get("permalink"),
                          "like_count": m.get("like_count"), "comments_count": m.get("comments_count"),
                          "thumbnail_url": m.get("thumbnail_url") or (m.get("media_url") if m.get("media_type") == "IMAGE" else None),
                          "snapshot_date": today.isoformat()})
            metrics = IG_MEDIA_METRICS.get(m.get("media_product_type") or "FEED", IG_MEDIA_METRICS["FEED"])
            series_list = self._media_insights(m["id"], metrics, token)
            try:
                series_list += graph(f"{m['id']}/insights", {"metric": ",".join(IG_CROSSPOST_METRICS)},
                                     token).get("data", [])
            except (Unavailable, ApiError):
                pass  # not shared to Facebook
            for series in series_list:
                vals = series.get("values") or [{"value": (series.get("total_value") or {}).get("value")}]
                insights += [{"media_id": m["id"], "metric": series.get("name"), "breakdown": b, "value": v,
                              "snapshot_date": today.isoformat()} for b, v in flatten(vals[0].get("value"))]
                for bd in ((series.get("total_value") or {}).get("breakdowns") or []):  # story navigation
                    for res in bd.get("results") or []:
                        insights.append({"media_id": m["id"], "metric": series.get("name"),
                                         "breakdown": ".".join(map(str, res.get("dimension_values") or [])),
                                         "value": _num(res.get("value")), "snapshot_date": today.isoformat()})
        return media, insights

    @staticmethod
    def _media_insights(media_id, metrics, token):
        """Ask for every metric in one call; if Meta rejects one, fall back to one at a time
        (metrics vary by media type, age and account, and Meta rejects the whole call)."""
        try:
            return graph(f"{media_id}/insights", {"metric": ",".join(metrics)}, token).get("data", [])
        except (Unavailable, ApiError):  # e.g. facebook_views on a reel not crossposted to Facebook
            out = []
            for metric in metrics:
                params = {"metric": metric}
                if metric == "navigation":
                    params["breakdown"] = "story_navigation_action_type"
                try:
                    out += graph(f"{media_id}/insights", params, token).get("data", [])
                except (Unavailable, ApiError):
                    continue
            return out

    def _ig_breakdowns(self, slug, ig_id, token, ctx):
        rows, warned = [], set()
        for d in ctx.days:
            for metric, kinds in IG_BREAKDOWN_METRICS.items():
                for kind in kinds:
                    try:
                        data = graph(f"{ig_id}/insights", {"metric": metric, "period": "day",
                                                           "metric_type": "total_value", "breakdown": kind,
                                                           "since": unix(d), "until": unix(d + dt.timedelta(days=1))},
                                     token)
                    except Unavailable as e:
                        if (metric, kind) not in warned:
                            log.warning("[%s] IG %s by %s unavailable: %s", slug, metric, kind, e)
                            warned.add((metric, kind))
                        continue
                    for series in data.get("data", []):
                        for bd in (series.get("total_value") or {}).get("breakdowns") or []:
                            for res in bd.get("results") or []:
                                rows.append({"ig_user_id": ig_id, "date": d.isoformat(), "metric": metric,
                                             "breakdown_type": kind,
                                             "breakdown": ".".join(map(str, res.get("dimension_values") or [])),
                                             "value": _num(res.get("value"))})
        return rows

    def _ig_audience(self, slug, ig_id, token, today):
        rows = []
        for metric, timeframe in IG_AUDIENCE:
            for kind in ("age", "gender", "country", "city"):
                params = {"metric": metric, "period": "lifetime", "metric_type": "total_value", "breakdown": kind}
                if timeframe:
                    params["timeframe"] = timeframe
                try:
                    data = graph(f"{ig_id}/insights", params, token)
                except Unavailable as e:  # also when the account has under 100 followers
                    log.warning("[%s] IG %s by %s unavailable: %s", slug, metric, kind, e)
                    continue
                for series in data.get("data", []):
                    for bd in (series.get("total_value") or {}).get("breakdowns") or []:
                        for res in bd.get("results") or []:
                            rows.append({"ig_user_id": ig_id, "metric": metric, "timeframe": timeframe or "lifetime",
                                         "breakdown_type": kind,
                                         "breakdown": ".".join(map(str, res.get("dimension_values") or [])),
                                         "value": _num(res.get("value")), "snapshot_date": today.isoformat()})
        return rows

    def _ig_comments(self, slug, media, token, today):
        """Comment text (no usernames) on recent posts: what people say about the content."""
        rows = []
        cutoff = (today - dt.timedelta(days=COMMENT_WINDOW_DAYS)).isoformat()
        for m in media:
            if not m.get("comments_count") or (m.get("timestamp") or "")[:10] < cutoff:
                continue
            try:
                for c in paged(f"{m['media_id']}/comments",
                               {"fields": "id,text,timestamp,like_count,replies.summary(true){id}", "limit": 50}, token):
                    rows.append({"media_id": m["media_id"], "comment_id": c["id"], "timestamp": ts(c.get("timestamp")),
                                 "text": c.get("text"), "like_count": c.get("like_count"),
                                 "reply_count": ((c.get("replies") or {}).get("summary") or {}).get("total_count"),
                                 "snapshot_date": today.isoformat()})
            except Unavailable as e:
                log.warning("[%s] IG comments for %s unavailable: %s", slug, m["media_id"], e)
        return rows
