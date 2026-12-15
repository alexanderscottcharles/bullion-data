#!/usr/bin/env python3
"""Create the BigQuery Data Transfer Service transfers for each client. Safe to rerun:
existing transfers (matched by display name) are left alone.

    python setup/create_transfers.py              # all clients
    python setup/create_transfers.py sleepeq      # one client
    python setup/create_transfers.py --dry-run    # print the bq commands only

Created here: Shopify, Klaviyo, Google Ads, Merchant Center.
Meta ads needs an OAuth sign-in, so it's done in the console (python setup/status.py says how).
Google Ads and Merchant Center run as the person who runs this script, so that Google
account needs read access to the client's Ads and Merchant Center accounts.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from _common import is_placeholder, load_clients, load_project

sys.path.insert(0, ".")
from bullion.secrets import get_secret  # noqa: E402

# Each needs the Shopify app scopes listed in Google's Shopify transfer docs.
SHOPIFY_ASSETS = ["Orders", "OrderLineItems", "OrderTransactions", "Refunds", "Returns",
                  "Customers", "Products", "ProductVariants", "Collections", "InventoryItems",
                  "Locations", "FulfillmentOrders", "Fulfillments", "DraftOrders",
                  "SellingPlanGroups", "DiscountsAutomaticBasic", "DiscountsCodeBxgy"]
KLAVIYO_ASSETS = ["Campaigns", "Flows", "Metrics", "Events"]  # VERIFY names in the console's asset list


def transfer_params(project, client, key, settings):
    """Return (data_source, params) or None if this source isn't a transfer we create."""
    if key == "shopify":
        # Shopify Dev Dashboard apps give a client ID + client secret (no static token);
        # the connector exchanges them for short-lived tokens itself.
        if is_placeholder(settings.get("shop_name")) or is_placeholder(settings.get("client_id")):
            return "skip", "fill in shop_name and client_id"
        return "shopify", {
            "assets": SHOPIFY_ASSETS,
            "connector.shopName": settings["shop_name"],
            "connector.authentication.oauth.clientId": settings["client_id"],
            "connector.authentication.oauth.clientSecret": get_secret(settings["client_secret_secret"],
                                                                      project.project_id),
        }
    if key == "klaviyo":
        return "klaviyo", {
            "assets": KLAVIYO_ASSETS,
            "connector.authentication.privateApiKey": get_secret(settings["api_key_secret"], project.project_id),
            "ingestionType": "incremental",
            "writeMode": "WRITE_MODE_UPSERT",
        }
    if key == "google_ads":
        if is_placeholder(settings.get("customer_id")):
            return "skip", "fill in customer_id"
        return "google_ads", {"customer_id": settings["customer_id"].replace("-", "")}
    if key == "merchant_center":
        if is_placeholder(settings.get("merchant_id")):
            return "skip", "fill in merchant_id"
        return "merchant_center", {"merchant_id": str(settings["merchant_id"]), "export_products": "true"}
    return None


def existing_names(project):
    out = subprocess.run(["bq", "ls", "--transfer_config", f"--transfer_location={project.location}",
                          f"--project_id={project.project_id}", "--format=json"],
                         capture_output=True, text=True, check=True).stdout
    return {c.get("displayName") for c in json.loads(out or "[]")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--client", help="same as the positional slug")
    ap.add_argument("--source", help="only this source, e.g. shopify")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    args.slug = args.slug or args.client
    project = load_project()
    have = set() if args.dry_run else existing_names(project)

    for c in load_clients(only=args.slug):
        for key in c.sources:
            if c.impl_for(key) != key or (args.source and key != args.source):
                continue
            try:
                spec = transfer_params(project, c, key, c.settings(key)) if not args.dry_run else \
                    (("dry", {}) if key in {"shopify", "klaviyo", "google_ads", "merchant_center"} else None)
            except Exception as e:  # usually a secret not stored yet
                print(f"[{c.slug}] {key}: skipped, {type(e).__name__}: {e}")
                continue
            if spec is None:
                continue
            data_source, params = spec
            name = f"{c.slug} {key}"
            if data_source == "skip":
                print(f"[{c.slug}] {key}: skipped, {params} in clients/{c.slug}.yaml")
                continue
            if name in have:
                print(f"[{c.slug}] {key}: transfer '{name}' already exists")
                continue
            dataset = c.dataset_for(key)
            cmd_ds = ["bq", f"--location={project.location}", "mk", "-f", "--dataset", f"{project.project_id}:{dataset}"]
            cmd_tx = ["bq", "mk", "--transfer_config", f"--project_id={project.project_id}",
                      f"--target_dataset={dataset}", f"--data_source={data_source if data_source != 'dry' else key}",
                      f"--display_name={name}", "--schedule=every 24 hours", "--params=<secret params>"]
            if args.dry_run:
                print(" ".join(cmd_ds))
                print(" ".join(cmd_tx))
                continue
            subprocess.run(cmd_ds, check=True, capture_output=True)
            cmd_tx[-1] = f"--params={json.dumps(params)}"
            subprocess.run(cmd_tx, check=True)
            print(f"[{c.slug}] {key}: transfer created into {dataset}. Start a backfill in the console for history.")


if __name__ == "__main__":
    main()
