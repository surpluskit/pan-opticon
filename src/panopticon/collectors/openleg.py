"""NY Senate Open Legislation API (v3): bill updates feed.

Docs: https://legislation.nysenate.gov/static/docs/html/bills.html
Limits: 10 requests a second, 4 at once. This collector is single-threaded.

Each run asks for bill updates between the last watermark and now, with
detail=true so every item carries the changed fields. The full history
backfill comes from LegiScan; this feed keeps it current.
"""

from __future__ import annotations

from datetime import timedelta

from ..http import RateLimiter
from ..storage import Snapshot, utcnow
from .base import Collector

PAGE_SIZE = 1000
FMT = "%Y-%m-%dT%H:%M:%S"


class OpenLegCollector(Collector):
    limiter = RateLimiter(8)  # stay under the documented 10/s

    def run(self, max_pages: int | None = None) -> list[Snapshot]:
        key = self.env_key()
        base = self.source.get("base_url").rstrip("/")
        state = self.store.get_state(self.source.id)
        run_at = utcnow()
        start = state.get("to") or (run_at - timedelta(days=1)).strftime(FMT)
        end = run_at.strftime(FMT)
        url = f"{base}/bills/updates/{start}/{end}"
        stamp = run_at.strftime("%H%M%S")

        snapshots: list[Snapshot] = []
        offset = 1  # Open Legislation offsets are 1-based
        page = 0
        complete = False
        while max_pages is None or page < max_pages:
            self.limiter.wait()
            params = {"key": key, "detail": "true", "limit": PAGE_SIZE, "offset": offset}
            resp = self.session.get(url, params=params, timeout=120)
            resp.raise_for_status()
            body = resp.json()
            if not body.get("success", True):
                raise RuntimeError(f"openleg error: {body.get('message')}")
            items = (body.get("result") or {}).get("items") or []
            if not items:
                complete = True
                break
            page += 1
            safe_params = {k: str(v) for k, v in params.items() if k != "key"}
            snapshots.append(
                self.store.write(
                    self.source.id,
                    f"{stamp}-updates-{page:05d}.json",
                    resp.content,
                    url=url,
                    rows=len(items),
                    params=safe_params,
                    when=run_at,
                )
            )
            total = body.get("total", 0)
            offset_end = body.get("offsetEnd", offset + len(items) - 1)
            if offset_end >= total:
                complete = True
                break
            offset = offset_end + 1

        if complete:
            self.store.set_state(self.source.id, {**state, "to": end, "last_run": run_at.isoformat()})
        return snapshots


def items_from_snapshot(body: dict) -> list[dict]:
    return (body.get("result") or {}).get("items") or []
