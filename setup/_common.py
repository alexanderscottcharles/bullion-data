"""Shared helpers for the setup scripts (run from the repo root: python setup/<script>.py)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bullion.catalog import CATALOG, path_for  # noqa: E402
from bullion.config import load_clients, load_project  # noqa: E402

__all__ = ["CATALOG", "path_for", "load_clients", "load_project", "bq_client", "is_placeholder"]


def bq_client(project):
    from google.cloud import bigquery
    return bigquery.Client(project=project.project_id, location=project.location)


def is_placeholder(value) -> bool:
    return value is None or str(value).startswith("REPLACE_ME") or str(value).strip() == ""
