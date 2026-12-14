"""The contract every custom source follows.

A source is a class registered with @register("name"). Its fetch(ctx) returns a list
of TableData; the runner adds client_id and loaded_at, then loads each table into the
client's dataset. Sources never talk to BigQuery themselves, so they're easy to test.

To add a source: copy bullion/sources/_template.py, register it, add it to a client's
YAML, and import it in bullion/sources/__init__.py.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from .config import Client, Project
from .secrets import get_secret

SOURCES: dict[str, type["Source"]] = {}


def register(name: str):
    def wrap(cls):
        cls.name = name
        SOURCES[name] = cls
        return cls
    return wrap


@dataclass
class TableData:
    """One table's worth of rows from one run.

    partition_field: DATE column the table is partitioned on. Each run overwrites
        exactly the partitions listed in `partitions` (default: every date present in
        the rows), so re-running a day replaces it instead of duplicating it.
        None = small reference table, replaced whole on every run.
    """
    name: str
    schema: list[tuple[str, str]]
    rows: list[dict]
    partition_field: str | None = None
    partitions: list[str] | None = None

    def partition_list(self) -> list[str]:
        if not self.partition_field:
            return []
        if self.partitions is not None:
            return self.partitions
        return sorted({r[self.partition_field] for r in self.rows if r.get(self.partition_field)})


@dataclass
class Context:
    project: Project
    client: Client
    key: str                 # source key in the client's YAML, e.g. "subscriptions"
    settings: dict
    since: dt.date           # first day to pull (inclusive)
    until: dt.date           # last day to pull (inclusive), normally yesterday
    today: dt.date
    extra: dict = field(default_factory=dict)

    @property
    def days(self) -> list[dt.date]:
        n = (self.until - self.since).days + 1
        return [self.since + dt.timedelta(days=i) for i in range(n)]

    def secret(self, setting_key: str, default_name: str | None = None) -> str:
        """Read the secret named by settings[setting_key], or the project default."""
        name = self.settings.get(setting_key) or default_name
        if not name:
            raise ValueError(f"[{self.client.slug}] {self.key}: '{setting_key}' is not set in clients/{self.client.slug}.yaml")
        return get_secret(name, self.project.project_id)

    def require(self, *keys: str) -> None:
        missing = [k for k in keys if not self.settings.get(k) or str(self.settings.get(k)).startswith("REPLACE_ME")]
        if missing:
            raise ValueError(f"[{self.client.slug}] {self.key}: set {', '.join(missing)} in clients/{self.client.slug}.yaml")


class Source:
    name = "base"

    def fetch(self, ctx: Context) -> list[TableData]:  # pragma: no cover - interface
        raise NotImplementedError
