"""Socrata (SODA 2.x) collector for data.ny.gov and data.cityofnewyork.us.

Pulls are incremental on the system field :updated_at. The first run pulls
the whole dataset (DOS All Filings is ~21M rows; ACRIS is similar).

Paging is keyset on :id (`:id > last`), which stays fast at any depth,
unlike $offset. Progress is checkpointed after every page, so an interrupted
pull resumes where it stopped instead of starting over. Pages are stored as
gzipped JSON.
"""

from __future__ import annotations

import gzip
import json
import os
import time

import requests

from ..storage import Snapshot, utcnow
from .base import Collector

PAGE_SIZE = 50_000


class SocrataCollector(Collector):
    def url(self) -> str:
        return f"https://{self.source.get('domain')}/resource/{self.source.get('dataset')}.json"

    def build_where(self, since: str | None, after_id: str | None = None) -> str | None:
        clauses = []
        if self.source.get("filter"):
            clauses.append(f"({self.source.get('filter')})")
        if since:
            clauses.append(f":updated_at > '{since}'")
        if after_id:
            clauses.append(f":id > '{after_id}'")
        return " AND ".join(clauses) or None

    def _fetch(self, params: dict, attempts: int = 5):
        """GET one page. The session retries status errors; this also retries a
        connection dropped mid-body, which large Socrata pages hit now and then."""
        for attempt in range(1, attempts + 1):
            try:
                resp = self.session.get(self.url(), params=params, timeout=600)
                resp.raise_for_status()
                return resp, resp.json()
            except (requests.ConnectionError, requests.exceptions.ChunkedEncodingError, ValueError):
                if attempt == attempts:
                    raise
                time.sleep(min(60, 5 * 2**attempt))
        raise AssertionError("unreachable")

    def run(self, max_pages: int | None = None) -> list[Snapshot]:
        token = os.environ.get("SOCRATA_APP_TOKEN")
        if token:
            self.session.headers["X-App-Token"] = token

        state = self.store.get_state(self.source.id)
        resume = state.get("resume") or {}
        since = resume.get("since", state.get("updated_at"))
        after_id = resume.get("after_id")
        newest = resume.get("newest", since)
        page = resume.get("pages", 0)
        page_size = int(self.source.get("page_size") or PAGE_SIZE)

        run_at = utcnow()
        stamp = run_at.strftime("%H%M%S")
        snapshots: list[Snapshot] = []
        pages_this_run = 0
        complete = False
        while max_pages is None or pages_this_run < max_pages:
            params = {"$select": ":*, *", "$order": ":id", "$limit": page_size}
            where = self.build_where(since, after_id)
            if where:
                params["$where"] = where
            resp, rows = self._fetch(params)
            if not rows:
                complete = True
                break
            page += 1
            pages_this_run += 1
            snapshots.append(
                self.store.write(
                    self.source.id,
                    f"{stamp}-page-{page:05d}.json.gz",
                    gzip.compress(resp.content),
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
            after_id = rows[-1][":id"]
            if len(rows) < page_size:
                complete = True
                break
            # Checkpoint: a crash or --max-pages stop resumes from here.
            self.store.set_state(
                self.source.id,
                {**state, "resume": {"since": since, "after_id": after_id, "newest": newest, "pages": page}},
            )

        if complete:
            done = {k: v for k, v in state.items() if k != "resume"}
            if newest:
                done["updated_at"] = newest
            done["last_run"] = run_at.isoformat()
            self.store.set_state(self.source.id, done)
        return snapshots


def rows_from_snapshot(content: bytes) -> list[dict]:
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    return json.loads(content)
