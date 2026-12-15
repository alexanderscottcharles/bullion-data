#!/usr/bin/env python3
"""Build each client's curated <slug>_ai views from views/<view>/<source>.sql parts.

    python setup/build_views.py               # all clients
    python setup/build_views.py sleepeq       # one client
    python setup/build_views.py --dry-run     # print the SQL; no BigQuery calls

A part is used when the client has its source (file name before any "__") and every raw
table it reads exists. A view whose parts all fail or are skipped is left out and reported,
so one broken connector never blocks the rest.
"""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

from _common import bq_client, load_clients, load_project

VIEWS_DIR = Path(__file__).resolve().parent.parent / "views"
TOKEN = re.compile(r"\$\{([a-z0-9_]+):([^}]*)\}")
ID_KEYS = ("customer_id", "merchant_id")


@dataclass
class Part:
    view: str
    source: str
    path: Path


def parts() -> dict[str, list[Part]]:
    out = {}
    for d in sorted(p for p in VIEWS_DIR.iterdir() if p.is_dir()):
        out[d.name] = [Part(d.name, f.stem.split("__")[0], f) for f in sorted(d.glob("*.sql"))]
    return out


def render(sql: str, project, client) -> tuple[str, list[str]]:
    """Fill in tokens. Returns the SQL and the raw tables it reads (project.dataset.table;
    a trailing '.' means a whole dataset, for wildcard tables)."""
    for key in ID_KEYS:  # IDs first: they can sit inside a ${source:table} token
        for src, settings in client.sources.items():
            if key in (settings or {}):
                digits = re.sub(r"\D", "", str(settings[key]))
                if "{" + key + "}" in sql and not digits:
                    raise ValueError(f"fill in {key} for {src} in clients/{client.slug}.yaml")
                sql = sql.replace("{" + key + "}", digits)
    sql = sql.replace("${tz}", client.timezone).replace("${slug}", client.slug)
    refs = []

    def sub(m):
        source, table = m.group(1), m.group(2)
        ref = f"{project.project_id}.{client.dataset_for(source)}.{table}"
        refs.append(ref)
        return f"`{ref}`" if table else f"{project.project_id}.{client.dataset_for(source)}."

    sql = TOKEN.sub(sub, sql)
    return sql, refs


def strip_comments(sql: str) -> str:
    return "\n".join(line for line in sql.splitlines() if not line.strip().startswith("--")).strip()


def exists(bq, ref: str) -> bool:
    from google.api_core.exceptions import NotFound
    try:
        if ref.endswith("."):
            bq.get_dataset(ref[:-1])
        else:
            bq.get_table(ref)
        return True
    except NotFound:
        return False


def build_client(project, client, bq, dry_run: bool):
    view_sql, report = {}, []
    for view, plist in parts().items():
        chunks = []
        for part in plist:
            if part.source not in client.sources:
                continue
            try:
                sql, refs = render(part.path.read_text(), project, client)
            except ValueError as e:
                report.append(f"  {view}: skipped {part.path.name} ({e})")
                continue
            if not dry_run:
                missing = [r for r in refs if not exists(bq, r)]
                if missing:
                    report.append(f"  {view}: skipped {part.path.name} (not loaded yet: {', '.join(missing)})")
                    continue
            chunks.append(f"-- part: {part.path.name}\n" + strip_comments(sql))
        if chunks:
            body = "\nUNION ALL\n".join(f"SELECT * FROM (\n{c}\n)" for c in chunks) if len(chunks) > 1 else chunks[0]
            view_sql[view] = f"CREATE OR REPLACE VIEW `{project.project_id}.{client.ai_dataset}.{view}` AS\n{body}"

    if dry_run:
        for sql in view_sql.values():
            print(sql + ";\n")
        return report

    from google.cloud import bigquery
    ds = bigquery.Dataset(f"{project.project_id}.{client.ai_dataset}")
    ds.location = project.location
    ds.description = f"{client.name}: curated views for their chatbot. The only dataset their team can read."
    bq.create_dataset(ds, exists_ok=True)
    for view, sql in view_sql.items():
        try:
            bq.query(sql).result()
            report.append(f"  {view}: ok")
        except Exception as e:  # usually a VERIFY part whose column names differ
            report.append(f"  {view}: FAILED {str(e).splitlines()[0][:300]}")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--client", help="same as the positional slug")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    args.slug = args.slug or args.client
    project = load_project()
    bq = None if args.dry_run else bq_client(project)
    for client in load_clients(only=args.slug):
        print(f"\n== {client.name} ({client.ai_dataset})")
        for line in build_client(project, client, bq, args.dry_run):
            print(line)
    if not args.dry_run:
        print("\nNext: python setup/grant_access.py  (authorizes the views and gives each team access)")


if __name__ == "__main__":
    main()
