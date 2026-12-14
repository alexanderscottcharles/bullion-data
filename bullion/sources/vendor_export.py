"""Load a vendor's CSV or JSON exports from Cloud Storage.

The stopgap for any source without an API connection yet (subscriptions and reviews
until a vendor is picked; Salience until we know its export). Drop export files in the
client's folder, e.g. gs://bullion-data-drops/sleepeq/reviews/, and each nightly run
reloads every file there into one table named after the source key.

Settings: gcs_uri (a gs:// path; may end in a * pattern like /*.csv).
Every column arrives as text with a snake_case name; the curated views cast what they need.
When a real vendor is chosen, write a dedicated source and point the YAML at it.
"""
from __future__ import annotations

import csv
import fnmatch
import io
import json
import re

from ..source import Context, Source, TableData, register


def snake(name: str) -> str:
    s = re.sub(r"[^0-9a-zA-Z]+", "_", str(name)).strip("_").lower()
    return ("c_" + s) if (not s or s[0].isdigit()) else s


def parse(name: str, text: str) -> list[dict]:
    if name.endswith(".json"):
        data = json.loads(text)
        return data if isinstance(data, list) else data.get("data", [data])
    if name.endswith(".jsonl") or name.endswith(".ndjson"):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return list(csv.DictReader(io.StringIO(text)))


def to_rows(records: list[dict], file_name: str) -> list[dict]:
    rows = []
    for i, rec in enumerate(records):
        row = {snake(k): (json.dumps(v) if isinstance(v, (dict, list)) else (None if v is None else str(v)))
               for k, v in rec.items()}
        row["_file"], row["_row"] = file_name, i
        rows.append(row)
    return rows


def split_uri(uri: str):
    m = re.match(r"gs://([^/]+)/(.*)", uri)
    if not m:
        raise ValueError(f"gcs_uri must look like gs://bucket/path/*.csv, got {uri}")
    bucket, path = m.groups()
    prefix = path.split("*")[0]
    return bucket, prefix, path


@register("vendor_export")
class VendorExport(Source):
    def list_files(self, uri):
        from google.cloud import storage
        bucket, prefix, pattern = split_uri(uri)
        client = storage.Client()
        for blob in client.list_blobs(bucket, prefix=prefix):
            if fnmatch.fnmatch(blob.name, pattern) and not blob.name.endswith("/"):
                yield blob.name, blob.download_as_text()

    def fetch(self, ctx: Context) -> list[TableData]:
        ctx.require("gcs_uri")
        rows = []
        for name, text in self.list_files(ctx.settings["gcs_uri"]):
            rows += to_rows(parse(name, text), name)
        if not rows:
            return []  # nothing dropped yet; leave the table as it is
        cols = sorted({k for r in rows for k in r} - {"_file", "_row"})
        schema = [(c, "STRING") for c in cols] + [("_file", "STRING"), ("_row", "INT64")]
        return [TableData(ctx.key, schema, rows)]
