"""Load the source registry (config/sources.yaml)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = REPO_ROOT / "config" / "sources.yaml"

METHODS = {"socrata", "openleg", "legiscan", "manual", "foil"}
CADENCES = {"daily", "weekly", "bimonthly", "yearly"}


@dataclass
class Source:
    id: str
    title: str
    method: str
    cadence: str
    area: list[str] = field(default_factory=list)
    layer: str = ""
    options: dict[str, Any] = field(default_factory=dict)

    def get(self, name: str, default: Any = None) -> Any:
        return self.options.get(name, default)

    @property
    def automated(self) -> bool:
        return self.method in {"socrata", "openleg", "legiscan"}


def load_registry(path: Path | str | None = None) -> dict[str, Source]:
    path = Path(path or os.environ.get("PANOPTICON_SOURCES", DEFAULT_REGISTRY))
    data = yaml.safe_load(path.read_text())
    sources: dict[str, Source] = {}
    for sid, raw in (data.get("sources") or {}).items():
        raw = dict(raw)
        src = Source(
            id=sid,
            title=raw.pop("title"),
            method=raw.pop("method"),
            cadence=raw.pop("cadence"),
            area=raw.pop("area", []),
            layer=raw.pop("layer", ""),
            options=raw,
        )
        if src.method not in METHODS:
            raise ValueError(f"{sid}: unknown method {src.method!r}")
        if src.cadence not in CADENCES:
            raise ValueError(f"{sid}: unknown cadence {src.cadence!r}")
        if src.method == "socrata" and not (src.get("domain") and src.get("dataset")):
            raise ValueError(f"{sid}: socrata sources need domain and dataset")
        sources[sid] = src
    return sources


def data_dir() -> Path:
    return Path(os.environ.get("PANOPTICON_DATA", REPO_ROOT / "data"))
