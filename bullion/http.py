"""One HTTP helper with retries, shared by every source."""
from __future__ import annotations

import logging
import time

import requests

log = logging.getLogger(__name__)


class ApiError(RuntimeError):
    def __init__(self, message, status=None, body=None):
        super().__init__(message)
        self.status = status
        self.body = body


def request_json(method, url, *, params=None, json=None, headers=None, data=None,
                 retries=5, timeout=60, retry_if=None):
    """Return parsed JSON. Retries 429 and 5xx with backoff; `retry_if(body)` can flag
    API-level rate limits that come back as HTTP 200 or 400."""
    for attempt in range(retries + 1):
        resp = requests.request(method, url, params=params, json=json, headers=headers,
                                data=data, timeout=timeout)
        try:
            body = resp.json()
        except ValueError:
            body = {"_raw": resp.text}
        transient = resp.status_code == 429 or resp.status_code >= 500 or (retry_if and retry_if(body))
        if transient and attempt < retries:
            wait = min(300, 10 * 2 ** attempt)
            log.warning("transient error %s from %s, retrying in %ss", resp.status_code, url, wait)
            time.sleep(wait)
            continue
        if not resp.ok:
            raise ApiError(f"{method} {url} -> {resp.status_code}: {resp.text[:500]}", resp.status_code, body)
        return body
    raise ApiError(f"{method} {url}: gave up after {retries} retries")
