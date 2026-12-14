"""Nightly runner: every client x every job-type source.

    python -m bullion.run                         # everything
    python -m bullion.run --client sleepeq        # one client
    python -m bullion.run --source clarity        # one source key, all clients
    python -m bullion.run --dry-run               # fetch and count rows, load nothing
    python -m bullion.run --days 30               # re-pull a longer window (backfill)

One client's or source's failure never stops the rest; the run exits non-zero at the
end so Cloud Run marks it failed and you get the alert.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys

from . import bq as bqmod
from . import sources  # noqa: F401  (registers every source)
from .catalog import path_for
from .config import load_clients, load_project
from .source import SOURCES, Context

log = logging.getLogger("bullion.run")


def plan(clients, only_source=None):
    """Yield (client, key, impl) for every source that the nightly job handles."""
    for c in clients:
        for key in c.sources:
            impl = c.impl_for(key)
            if path_for(key, impl) != "job":
                continue
            if only_source and only_source not in (key, impl):
                continue
            yield c, key, impl


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--client")
    ap.add_argument("--source")
    ap.add_argument("--days", type=int)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    project = load_project()
    clients = load_clients(only=args.client)
    today = dt.date.today()
    until = today - dt.timedelta(days=1)
    since = until - dt.timedelta(days=(args.days or project.lookback_days) - 1)

    bq = None
    if not args.dry_run:
        from google.cloud import bigquery
        bq = bigquery.Client(project=project.project_id, location=project.location)

    failures = []
    for client, key, impl in plan(clients, args.source):
        if impl not in SOURCES:
            log.error("[%s] %s: no source named '%s' in bullion/sources", client.slug, key, impl)
            failures.append(f"{client.slug}/{key}")
            continue
        ctx = Context(project, client, key, client.settings(key), since, until, today)
        try:
            tables = SOURCES[impl]().fetch(ctx)
            dataset = client.dataset_for(key)
            loaded_at = bqmod.now_iso()
            for t in tables:
                t = bqmod.with_meta(t, client.slug, loaded_at)
                if args.dry_run:
                    log.info("[%s] %s.%s: %s rows (dry run)", client.slug, dataset, t.name, len(t.rows))
                else:
                    bqmod.ensure_dataset(bq, project.project_id, dataset, project.location,
                                         f"{client.name}: {key} (raw)")
                    n = bqmod.load(bq, project.project_id, dataset, t)
                    log.info("[%s] %s.%s: loaded %s rows", client.slug, dataset, t.name, n)
        except Exception:
            log.exception("[%s] %s failed", client.slug, key)
            failures.append(f"{client.slug}/{key}")

    if failures:
        log.error("Failed: %s", ", ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
