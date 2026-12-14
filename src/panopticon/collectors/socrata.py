"""Socrata (SODA 2.x) collector for data.ny.gov and data.cityofnewyork.us.

Pulls are incremental on the system field :updated_at. The first run pulls
the whole dataset (for ACRIS that is tens of millions of rows; run it once,
off-hours). Each page is stored raw as JSON.
"""

from __future__ import annotations

import json
import os

from ..storage import Snapshot, utcnow
from .base import Collector

PAGE_SIZE = 50_000


class SocrataCollector(Collector):
    def url(self) -> str:
        return f"https://{self.source.get('domain')}/resource/{self.source.get('dataset')}.json"

    def build_where(self, since: str | None) -> str | None:
        clauses = []
        if self.source.get("filter"):
            clauses.append(f"({self.source.get('filter')})")
        if since:
            clauses.append(f":updated_at > '{since}'")
        return " AND ".join(clauses) or None

    def run(self, max_pages: int | None = None) -> list[Snapshot]:
        token = os.environ.get("SOCRATA_APP_TOKEN")
        if token:
            self.session.headers["X-App-Token"] = token

        state = self.store.get_state(self.source.id)
        since = state.get("updated_at")
        where = self.build_where(since)
        run_at = utcnow()
        stamp = run_at.strftime("%H%M%S")

        page_size = int(self.source.get("page_size") or PAGE_SIZE)
        snapshots: list[Snapshot] = []
        newest = since
        offset = 0
        page = 0
        while max_pages is None or page < max_pages:
            params = {
                "$select": ":*, *",
                "$order": ":id",
                "$limit": page_size,
                "$offset": offset,
            }
            if where:
                params["$where"] = where
            resp = self.session.get(self.url(), params=params, timeout=300)
            resp.raise_for_status()
            rows = resp.json()
            if not rows:
                break
            page += 1
            snapshots.append(
                self.store.write(
                    self.source.id,
                    f"{stamp}-page-{page:05d}.json",
                    resp.content,
                    url=self.url(),
                    rows=len(rows),
                    params={k: str(v) for k, v in params.items()},
                    when=run_at,
                )
            )
            for row in rows:
                ts = row.get(":updated_at")
                if ts and (newest is None or ts > newest):
                    newest = ts
            if len(rows) < page_size:
                break
            offset += page_size

        # Only advance the watermark after a complete pull.
        complete = max_pages is None or page < max_pages
        if complete and newest and newest != since:
            self.store.set_state(self.source.id, {**state, "updated_at": newest, "last_run": run_at.isoformat()})
        return snapshots


def rows_from_snapshot(content: bytes) -> list[dict]:
    return json.loads(content)
