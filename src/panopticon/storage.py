"""Dated raw snapshot store.

Every pull is written unchanged to

    data/raw/<source_id>/<YYYY-MM-DD>/<name>

and described by one line in data/raw/<source_id>/manifest.jsonl. NYC Open
Data does not keep old versions, so these snapshots are the only history we
have; never rewrite them. Per-source watermarks (for incremental pulls) live
in data/state/<source_id>.json.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import data_dir


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class Snapshot:
    source: str
    path: str
    url: str
    fetched_at: str
    sha256: str
    bytes: int
    rows: int | None = None
    params: dict[str, Any] | None = None


class RawStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or data_dir())

    def source_dir(self, source_id: str) -> Path:
        return self.root / "raw" / source_id

    def write(
        self,
        source_id: str,
        name: str,
        content: bytes,
        *,
        url: str,
        rows: int | None = None,
        params: dict[str, Any] | None = None,
        when: datetime | None = None,
    ) -> Snapshot:
        when = when or utcnow()
        day_dir = self.source_dir(source_id) / when.strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        target = day_dir / name
        if target.exists():
            raise FileExistsError(f"snapshot already exists: {target}")
        target.write_bytes(content)
        snap = Snapshot(
            source=source_id,
            path=str(target.relative_to(self.root)),
            url=url,
            fetched_at=when.isoformat(),
            sha256=hashlib.sha256(content).hexdigest(),
            bytes=len(content),
            rows=rows,
            params=params,
        )
        with (self.source_dir(source_id) / "manifest.jsonl").open("a") as fh:
            fh.write(json.dumps(asdict(snap), sort_keys=True) + "\n")
        return snap

    def manifest(self, source_id: str) -> list[Snapshot]:
        path = self.source_dir(source_id) / "manifest.jsonl"
        if not path.exists():
            return []
        return [Snapshot(**json.loads(line)) for line in path.read_text().splitlines() if line]

    # ------------------------------------------------------------ watermarks
    def _state_path(self, source_id: str) -> Path:
        return self.root / "state" / f"{source_id}.json"

    def get_state(self, source_id: str) -> dict[str, Any]:
        path = self._state_path(source_id)
        return json.loads(path.read_text()) if path.exists() else {}

    def set_state(self, source_id: str, state: dict[str, Any]) -> None:
        path = self._state_path(source_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, sort_keys=True))
        tmp.replace(path)
