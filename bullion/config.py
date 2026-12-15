"""Load project.yaml and clients/*.yaml.

A client's sources are keyed by name (ga4, shopify, tiktok_ads, ...). Each source
lands in its own dataset, <slug>_<source key>, except GA4, which names its own.
A source block may set `source:` to reuse another implementation; e.g.
`subscriptions: {source: vendor_export, ...}` loads files into <slug>_subscriptions.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")


@dataclass
class Project:
    project_id: str
    location: str
    region: str
    default_secrets: dict = field(default_factory=dict)
    lookback_days: int = 7


@dataclass
class Client:
    slug: str
    name: str
    timezone: str
    chatbot: dict
    sources: dict  # source key -> settings dict

    def dataset_for(self, key: str) -> str:
        settings = self.sources.get(key) or {}
        if settings.get("dataset"):  # a product that names its own dataset (Search Console)
            return settings["dataset"]
        if key == "ga4":
            return f"analytics_{settings['property_id']}"
        return f"{self.slug}_{key}"

    @property
    def ai_dataset(self) -> str:
        return f"{self.slug}_ai"

    def impl_for(self, key: str) -> str:
        """Which implementation handles this source key (defaults to the key itself)."""
        return (self.sources.get(key) or {}).get("source", key)

    def settings(self, key: str) -> dict:
        return dict(self.sources.get(key) or {})


def load_project(root: Path = ROOT) -> Project:
    with open(root / "project.yaml") as f:
        data = yaml.safe_load(f)
    return Project(**data)


def load_clients(root: Path = ROOT, only: str | None = None) -> list[Client]:
    clients = []
    for path in sorted((root / "clients").glob("*.yaml")):
        if path.name.startswith("_"):
            continue  # templates
        with open(path) as f:
            data = yaml.safe_load(f)
        slug = data.get("slug", "")
        if not SLUG_RE.match(slug):
            raise ValueError(f"{path.name}: slug '{slug}' must be lowercase letters, digits, underscores")
        if path.stem != slug:
            raise ValueError(f"{path.name}: file name must match slug '{slug}'")
        if only and slug != only:
            continue
        clients.append(Client(
            slug=slug,
            name=data.get("name", slug),
            timezone=data.get("timezone", "UTC"),
            chatbot=data.get("chatbot") or {},
            sources={k: (v or {}) for k, v in (data.get("sources") or {}).items()},
        ))
    if only and not clients:
        raise ValueError(f"No client with slug '{only}' in clients/")
    return clients


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"1", "true", "yes"}
