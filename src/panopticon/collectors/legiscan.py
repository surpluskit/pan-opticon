"""LegiScan datasets: weekly ZIP snapshot per NY session (backfill source).

Data is CC BY 4.0: credit LegiScan wherever it is shown.
A session's ZIP is only downloaded again when its dataset_hash changes.
"""

from __future__ import annotations

import base64
import io
import json
import zipfile

from ..storage import Snapshot, utcnow
from .base import Collector


class LegiScanCollector(Collector):
    def call(self, op: str, **params) -> dict:
        params = {"key": self.env_key(), "op": op, **params}
        resp = self.session.get(self.source.get("base_url"), params=params, timeout=300)
        resp.raise_for_status()
        body = resp.json()
        if body.get("status") != "OK":
            raise RuntimeError(f"legiscan {op} failed: {body.get('alert') or body}")
        return body

    def run(self, max_pages: int | None = None) -> list[Snapshot]:
        state = self.store.get_state(self.source.id)
        hashes: dict[str, str] = dict(state.get("dataset_hash", {}))
        listing = self.call("getDatasetList", state=self.source.get("state", "NY"))
        run_at = utcnow()

        snapshots: list[Snapshot] = []
        for ds in listing.get("datasetlist", []):
            if max_pages is not None and len(snapshots) >= max_pages:
                break
            sid = str(ds["session_id"])
            if hashes.get(sid) == ds.get("dataset_hash"):
                continue
            body = self.call("getDataset", id=ds["session_id"], access_key=ds["access_key"])
            content = base64.b64decode(body["dataset"]["zip"])
            snapshots.append(
                self.store.write(
                    self.source.id,
                    f"session-{sid}-{ds.get('dataset_hash', 'nohash')}.zip",
                    content,
                    url=self.source.get("base_url"),
                    params={"op": "getDataset", "id": sid},
                    when=run_at,
                )
            )
            hashes[sid] = ds.get("dataset_hash")
            self.store.set_state(self.source.id, {**state, "dataset_hash": hashes, "last_run": run_at.isoformat()})
        return snapshots


def bills_from_zip(content: bytes) -> list[dict]:
    """Return the bill objects inside a LegiScan dataset ZIP."""
    bills = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        for name in zf.namelist():
            if "/bill/" in name and name.endswith(".json"):
                obj = json.loads(zf.read(name))
                bills.append(obj.get("bill", obj))
    return bills
