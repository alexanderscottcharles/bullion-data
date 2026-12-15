"""Renewing access tokens that expire (TikTok organic: 24 hours; TikTok Shop: about 7 days).

Each such source stores a *refresh token* in Secret Manager. Every run trades it for a
fresh access token; when the provider hands back a new refresh token, it's saved as a
new secret version so the next run uses it. The job's service account needs Secret
Version Adder (setup_project.sh grants it).

Locally, if the refresh token comes from an environment variable, the new one is
printed instead of saved: store it with `gcloud secrets versions add`.
"""
from __future__ import annotations

import logging
import os

from .secrets import env_name, get_secret

log = logging.getLogger(__name__)


def save_refresh_token(secret_name: str, project_id: str, value: str) -> None:
    get_secret.cache_clear()
    if os.environ.get(env_name(secret_name)):
        log.warning("New refresh token for %s; store it: printf %%s 'NEW' | gcloud secrets versions add %s "
                    "--data-file=-  (value starts %s...)", secret_name, secret_name, value[:6])
        return
    from google.cloud import secretmanager

    client = secretmanager.SecretManagerServiceClient()
    client.add_secret_version(parent=f"projects/{project_id}/secrets/{secret_name}",
                              payload={"data": value.encode("utf-8")})
    log.info("Saved rotated refresh token to %s", secret_name)


def renew(ctx, refresh: callable) -> str:
    """refresh(refresh_token) -> (access_token, new_refresh_token or None). Returns the access token."""
    secret_name = ctx.settings.get("refresh_token_secret")
    if not secret_name:
        raise ValueError(f"[{ctx.client.slug}] {ctx.key}: set refresh_token_secret in clients/{ctx.client.slug}.yaml "
                         f"(get it with setup/tiktok_auth.py)")
    current = ctx.secret("refresh_token_secret")
    access, new_refresh = refresh(current)
    if new_refresh and new_refresh != current:
        save_refresh_token(secret_name, ctx.project.project_id, new_refresh)
    return access
