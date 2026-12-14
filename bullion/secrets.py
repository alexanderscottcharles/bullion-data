"""Read secrets: an environment variable first (handy locally), then Secret Manager."""
from __future__ import annotations

import os
from functools import lru_cache


def env_name(secret_name: str) -> str:
    return secret_name.upper().replace("-", "_")


@lru_cache(maxsize=None)
def get_secret(secret_name: str, project_id: str) -> str:
    value = os.environ.get(env_name(secret_name))
    if value:
        return value
    from google.cloud import secretmanager  # imported lazily so tests don't need it

    client = secretmanager.SecretManagerServiceClient()
    path = f"projects/{project_id}/secrets/{secret_name}/versions/latest"
    return client.access_secret_version(name=path).payload.data.decode("utf-8").strip()
