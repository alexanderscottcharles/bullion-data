#!/usr/bin/env python3
"""Print every raw table and its columns for a client, to fix the VERIFY parts in views/.

    python setup/show_columns.py sleepeq                # every source
    python setup/show_columns.py sleepeq shopify        # one source
"""
from __future__ import annotations

import argparse

from _common import bq_client, load_clients, load_project


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("source", nargs="?")
    args = ap.parse_args()
    project = load_project()
    bq = bq_client(project)
    client = load_clients(only=args.slug)[0]
    for key in client.sources:
        if args.source and key != args.source:
            continue
        dataset = client.dataset_for(key)
        print(f"\n### {key}  ({project.project_id}.{dataset})")
        try:
            tables = list(bq.list_tables(f"{project.project_id}.{dataset}"))
        except Exception:
            print("  no dataset yet")
            continue
        if key == "ga4":
            tables = [t for t in tables if not t.table_id.startswith("events_intraday")][-1:]  # one day is enough
        for t in tables:
            table = bq.get_table(t)
            print(f"  {t.table_id}  ({table.num_rows} rows)")
            for f in table.schema:
                print(f"      {f.name:<40} {f.field_type}{' REPEATED' if f.mode == 'REPEATED' else ''}")


if __name__ == "__main__":
    main()
