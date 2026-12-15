"""One-time TikTok sign-in for a client: turns the code TikTok gives you after the client
approves your app into stored tokens, and prints the IDs to put in clients/<slug>.yaml.

    python setup/tiktok_auth.py ads     <slug> <auth_code>
    python setup/tiktok_auth.py organic <slug> <auth_code>
    python setup/tiktok_auth.py shop    <slug> <auth_code>

Get <auth_code> by sending the client the app's authorization link (TikTok developer
portal > your app > Authorization URL / Shop app > Authorize); after they approve, the
redirect URL carries auth_code= (ads/organic) or code= (shop). Codes expire within
minutes, so run this right away. App credentials are read from Secret Manager:
tiktok-business-app-id / tiktok-business-app-secret (ads + organic) and
tiktok-shop-app-key / tiktok-shop-app-secret (shop).
"""
from __future__ import annotations

import json
import subprocess
import sys

sys.path.insert(0, ".")
from bullion.http import request_json  # noqa: E402
from bullion.secrets import get_secret  # noqa: E402
from bullion.sources.tiktok_ads import BASE  # noqa: E402
from setup._common import load_project  # noqa: E402


def store(name: str, value: str, project: str) -> None:
    exists = subprocess.run(["gcloud", "secrets", "describe", name, f"--project={project}"],
                            capture_output=True).returncode == 0
    cmd = (["gcloud", "secrets", "versions", "add", name] if exists
           else ["gcloud", "secrets", "create", name, "--replication-policy=automatic"])
    subprocess.run(cmd + ["--data-file=-", f"--project={project}"], input=value.encode(), check=True,
                   capture_output=True)
    print(f"  stored secret {name}")


def check(body: dict, what: str) -> dict:
    if body.get("code") != 0:
        sys.exit(f"{what} failed: {body.get('code')} {body.get('message')}")
    return body.get("data") or {}


def main(kind: str, slug: str, code: str) -> None:
    project = load_project()
    pid = project.project_id
    if kind in ("ads", "organic"):
        app_id = get_secret("tiktok-business-app-id", pid)
        secret = get_secret("tiktok-business-app-secret", pid)
    if kind == "ads":
        data = check(request_json("POST", f"{BASE}/oauth2/access_token/", json={
            "app_id": app_id, "secret": secret, "auth_code": code}), "Ads sign-in")
        store(f"tiktok-ads-token-{slug}", data["access_token"], pid)
        print("advertiser_id (pick Priority's):", ", ".join(map(str, data.get("advertiser_ids", []))))
    elif kind == "organic":
        data = check(request_json("POST", f"{BASE}/tt_user/oauth2/token/", json={  # VERIFY path
            "client_id": app_id, "client_secret": secret, "grant_type": "authorization_code",
            "auth_code": code}), "Organic sign-in")
        store(f"tiktok-organic-refresh-{slug}", data["refresh_token"], pid)
        print("business_id:", data.get("open_id"), f"\napp_id: {app_id}")
    elif kind == "shop":
        key = get_secret("tiktok-shop-app-key", pid)
        secret = get_secret("tiktok-shop-app-secret", pid)
        data = check(request_json("GET", "https://auth.tiktok-shops.com/api/v2/token/get", params={
            "app_key": key, "app_secret": secret, "auth_code": code, "grant_type": "authorized_code"}),
            "Shop sign-in")
        store(f"tiktok-shop-refresh-{slug}", data["refresh_token"], pid)
        print("Now find shop_cipher: run `python setup/tiktok_auth.py shops " + slug + "`")
    elif kind == "shops":
        from bullion.sources.tiktok_shop import BASE as SHOP_BASE, refresher, sign
        import time
        key = get_secret("tiktok-shop-app-key", pid)
        secret = get_secret("tiktok-shop-app-secret", pid)
        token, _ = refresher(key, secret)(get_secret(f"tiktok-shop-refresh-{slug}", pid))
        path = "/authorization/202309/shops"
        params = {"app_key": key, "timestamp": str(int(time.time()))}
        params["sign"] = sign(path, params, "", secret)
        data = check(request_json("GET", f"{SHOP_BASE}{path}", params=params,
                                  headers={"x-tts-access-token": token}), "List shops")
        print(json.dumps([{k: s.get(k) for k in ("name", "region", "cipher")} for s in data.get("shops", [])],
                         indent=2))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "shops":
        main("shops", sys.argv[2], "")
    elif len(sys.argv) == 4:
        main(*sys.argv[1:])
    else:
        sys.exit(__doc__)
