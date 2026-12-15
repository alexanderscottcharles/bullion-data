#!/usr/bin/env python3
"""What does each client still need? Prints every source, how it gets in, whether its
dataset and tables exist, and the manual step if one is pending.

    python setup/status.py              # all clients
    python setup/status.py sleepeq      # one client
    python setup/status.py --offline    # skip BigQuery checks (just the plan)
"""
from __future__ import annotations

import argparse

from _common import CATALOG, is_placeholder, load_clients, load_project, path_for

MANUAL = {
    "ga4": "GA4 Admin > Product links > BigQuery links > Link to {project}, location {location}, daily export on. "
           "Then put the property ID in clients/{slug}.yaml.",
    "gsc": "Search Console (needs Owner) > Settings > Bulk data export: project {project}, dataset searchconsole_{slug} (type '{slug}' after the fixed searchconsole_ prefix), "
           "location {location}.",
    "meta_ads": "Cloud console > BigQuery > Data transfers > Create > Facebook Ads, target {slug}_meta_ads, "
                "select every object. Calendar reminder: reauthorize every 50 days.",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()
    project = load_project()
    bq = None
    if not args.offline:
        from _common import bq_client
        bq = bq_client(project)

    for c in load_clients(only=args.slug):
        print(f"\n{c.name} ({c.slug})  chatbot: {c.chatbot.get('tool', '?')}  users: {len(c.chatbot.get('users') or [])}")
        for key in c.sources:
            impl = c.impl_for(key)
            how = path_for(key, impl)
            cat = CATALOG.get(key, ("Custom", how))[0]
            placeholders = [k for k, v in c.settings(key).items() if not k.endswith("_secret") and is_placeholder(v)]
            dataset = c.dataset_for(key) if not (key == "ga4" and placeholders) else "analytics_<property id>"
            line = f"  {cat:<22} {key:<16} {how:<9} {dataset:<32}"
            if bq:
                try:
                    tables = [t.table_id for t in bq.list_tables(f"{project.project_id}.{dataset}")]
                    line += f" {len(tables)} tables"
                except Exception:
                    line += " no dataset yet"
            print(line)
            if placeholders:
                print(f"      -> fill in {', '.join(placeholders)} in clients/{c.slug}.yaml")
            if impl == "gsc_api":
                print(f"      -> Search Console > Settings > Users and permissions > Add user: "
                      f"bullion-runner@{project.project_id}.iam.gserviceaccount.com, permission Restricted. "
                      f"Backfill once: python -m bullion.run --client {c.slug} --source gsc --days 480")
            elif key in MANUAL:
                print("      -> " + MANUAL[key].format(project=project.project_id, location=project.location, slug=c.slug))


if __name__ == "__main__":
    main()
