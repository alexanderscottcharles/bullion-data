"""TikTok Shop affiliate orders: which creator drove which sale, and the commission.

Shopify covers TikTok Shop *orders*; it doesn't carry creator attribution or commission.
Access needs an app in TikTok Shop Partner Center (US: partner.us.tiktokshop.com) with
affiliate scopes, authorized by the client's shop. Settings: app_key_secret,
app_secret_secret, refresh_token_secret, shop_cipher. Access tokens last about 7 days,
so every run renews one from the stored refresh token (bullion/tokens.py). Get the first
refresh token and the shop_cipher with `python setup/tiktok_auth.py shop <slug>`.

VERIFY before relying on it: TikTok Shop versions its endpoints by date. Set
`orders_path` in the client's YAML to the current "search affiliate orders" path for
sellers from the Partner Center API reference if the default no longer answers. Each
order is stored whole as JSON, plus the few fields the views need.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import time

from ..http import ApiError, request_json
from ..source import Context, Source, TableData, register
from ..tokens import renew

BASE = "https://open-api.tiktokglobalshop.com"
DEFAULT_ORDERS_PATH = "/affiliate_seller/202410/orders/search"  # VERIFY in Partner Center docs
AUTH_BASE = "https://auth.tiktok-shops.com/api/v2/token"


def refresher(app_key: str, app_secret: str):
    def refresh(refresh_token: str):
        body = request_json("GET", f"{AUTH_BASE}/refresh", params={
            "app_key": app_key, "app_secret": app_secret, "refresh_token": refresh_token,
            "grant_type": "refresh_token"})
        if body.get("code") != 0:
            raise ApiError(f"TikTok Shop token refresh failed: {body.get('code')} {body.get('message')}. "
                           f"Run setup/tiktok_auth.py shop again.", body=body)
        data = body.get("data") or {}
        return data["access_token"], data.get("refresh_token")
    return refresh


def sign(path: str, params: dict, body: str, app_secret: str) -> str:
    """TikTok Shop request signature: HMAC-SHA256 over secret + path + sorted params + body + secret."""
    pieces = "".join(f"{k}{params[k]}" for k in sorted(params) if k not in ("sign", "access_token"))
    payload = f"{app_secret}{path}{pieces}{body}{app_secret}"
    return hmac.new(app_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def _find(order: dict, *keys):
    for k in keys:
        if order.get(k) not in (None, ""):
            return order[k]
    return None


@register("tiktok_shop")
class TikTokShop(Source):
    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("shop_cipher")
        app_key = ctx.secret("app_key_secret")
        app_secret = ctx.secret("app_secret_secret")
        token = renew(ctx, refresher(app_key, app_secret))
        path = ctx.settings.get("orders_path", DEFAULT_ORDERS_PATH)

        start = int(dt.datetime.combine(ctx.since, dt.time(), dt.timezone.utc).timestamp())
        end = int(dt.datetime.combine(ctx.until + dt.timedelta(days=1), dt.time(), dt.timezone.utc).timestamp())
        rows, page_token = [], None
        while True:
            params = {"app_key": app_key, "timestamp": str(int(time.time())),
                      "shop_cipher": ctx.settings["shop_cipher"], "page_size": "50"}
            if page_token:
                params["page_token"] = page_token
            body = json.dumps({"create_time_ge": start, "create_time_lt": end}, separators=(",", ":"))
            params["sign"] = sign(path, params, body, app_secret)
            resp = request_json("POST", f"{BASE}{path}", params=params, data=body,
                                headers={"x-tts-access-token": token, "content-type": "application/json"})
            if resp.get("code") != 0:
                raise ApiError(f"TikTok Shop {path}: {resp.get('code')} {resp.get('message')}", body=resp)
            data = resp.get("data") or {}
            for o in data.get("orders") or []:
                created = _find(o, "create_time", "created_at")
                day = (dt.datetime.fromtimestamp(int(created), dt.timezone.utc).date().isoformat()
                       if str(created or "").isdigit() else ctx.until.isoformat())
                rows.append({
                    "date": day,
                    "order_id": str(_find(o, "order_id", "id")),
                    "creator_username": _find(o, "creator_username", "creator_user_name"),
                    "raw_json": json.dumps(o),
                })
            page_token = data.get("next_page_token")
            if not page_token:
                break
        return [TableData("affiliate_orders", [("date", "DATE"), ("order_id", "STRING"),
                                               ("creator_username", "STRING"), ("raw_json", "STRING")],
                          rows, "date", [d.isoformat() for d in ctx.days])]
