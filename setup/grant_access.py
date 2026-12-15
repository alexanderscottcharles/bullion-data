#!/usr/bin/env python3
"""Give each client's team access to their own data, and only their own.

For each client:
1. Authorizes the <slug>_ai dataset on each of the client's raw datasets, so the curated
   views can read raw tables the team itself can't open.
2. Gives the users in clients/<slug>.yaml read access (Data Viewer) on <slug>_ai only.
3. Gives those users two project roles: BigQuery Job User (to run queries, billed to
   this project) and MCP Tool User (to call Google's BigQuery MCP endpoint).

    python setup/grant_access.py              # all clients
    python setup/grant_access.py sleepeq      # one client
    python setup/grant_access.py --dry-run    # print what would change

Also set a per-user daily query cap (console: IAM & Admin > Quotas, "Query usage per day
per user"), so one runaway chatbot question can't run up the bill.
"""
from __future__ import annotations

import argparse
import subprocess

from _common import bq_client, is_placeholder, load_clients, load_project

PROJECT_ROLES = ["roles/bigquery.jobUser", "roles/mcp.toolUser"]


def authorize_ai_dataset(bq, project, client, dry_run):
    if not dry_run:
        from google.api_core.exceptions import NotFound
        from google.cloud.bigquery import AccessEntry

    ai_ref = {"projectId": project.project_id, "datasetId": client.ai_dataset}
    for key in client.sources:
        if key == "ga4" and is_placeholder(client.sources["ga4"].get("property_id")):
            continue
        raw = f"{project.project_id}.{client.dataset_for(key)}"
        if dry_run:
            print(f"  authorize {client.ai_dataset} views on {raw}")
            continue
        try:
            ds = bq.get_dataset(raw)
        except NotFound:
            print(f"  {raw}: not created yet, skipped (rerun after it loads)")
            continue
        entry = AccessEntry(None, "dataset", {"dataset": ai_ref, "targetTypes": ["VIEWS"]})
        if any(e.entity_type == "dataset" and (e.entity_id or {}).get("dataset", {}).get("datasetId") == client.ai_dataset
               for e in ds.access_entries):
            continue
        ds.access_entries = list(ds.access_entries) + [entry]
        bq.update_dataset(ds, ["access_entries"])
        print(f"  authorized {client.ai_dataset} on {raw}")


def grant_users(bq, project, client, dry_run):
    users = [u for u in (client.chatbot.get("users") or []) if "REPLACE_ME" not in u]
    if not users:
        print(f"  no users in clients/{client.slug}.yaml yet")
        return
    ai = f"{project.project_id}.{client.ai_dataset}"
    if not dry_run:
        from google.cloud.bigquery import AccessEntry
        ds = bq.get_dataset(ai)
        current = {(e.entity_type, e.entity_id) for e in ds.access_entries}
        new = []
        for u in users:
            kind, email = u.split(":", 1)
            entity = "groupByEmail" if kind == "group" else "userByEmail"
            if (entity, email) not in current:
                new.append(AccessEntry("READER", entity, email))
        if new:
            ds.access_entries = list(ds.access_entries) + new
            bq.update_dataset(ds, ["access_entries"])
    for u in users:
        print(f"  {u}: Data Viewer on {client.ai_dataset}")
        for role in PROJECT_ROLES:
            cmd = ["gcloud", "projects", "add-iam-policy-binding", project.project_id,
                   f"--member={u}", f"--role={role}", "--condition=None"]
            if dry_run:
                print("   ", " ".join(cmd))
            else:
                subprocess.run(cmd, check=True, capture_output=True)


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
        print(f"\n== {client.name}")
        authorize_ai_dataset(bq, project, client, args.dry_run)
        grant_users(bq, project, client, args.dry_run)


if __name__ == "__main__":
    main()
