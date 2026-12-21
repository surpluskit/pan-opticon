import gzip
import json
from datetime import UTC, datetime

from panopticon.config import Source
from panopticon.db.records import changes_since, connect, ingest_pending


def test_change_list(store, tmp_path):
    src = Source(id="dos", title="dos", method="socrata", cadence="daily",
                 options={"domain": "d", "dataset": "x", "key": ["dos_id"]})
    day1 = datetime(2026, 12, 1, tzinfo=UTC)
    day2 = datetime(2026, 12, 2, tzinfo=UTC)
    store.write("dos", "p1.json", json.dumps([
        {"dos_id": "1", "name": "ACME LLC", ":updated_at": "a"},
        {"dos_id": "2", "name": "ZENITH INC", ":updated_at": "a"},
    ]).encode(), url="u", when=day1)
    store.write("dos", "p2.json", json.dumps([
        {"dos_id": "1", "name": "ACME LLC", ":updated_at": "b"},   # only system field changed
        {"dos_id": "2", "name": "ZENITH CORP", ":updated_at": "b"},  # real change
        {"dos_id": "3", "name": "NEW CO", ":updated_at": "b"},
    ]).encode(), url="u", when=day2)

    conn = connect(tmp_path / "r.sqlite")
    results = ingest_pending(conn, store, src)
    assert [(t, n, c) for _, t, n, c in results] == [(2, 2, 0), (3, 1, 1)]
    assert ingest_pending(conn, store, src) == []  # idempotent

    changes = list(changes_since(conn, "2026-12-02"))
    assert [(c["record_key"], c["change"]) for c in changes] == [("2", "changed"), ("3", "new")]
    assert changes[0]["record"]["name"] == "ZENITH CORP"


def test_baseline_skips_change_list(store, tmp_path):
    src = Source(id="dos", title="dos", method="socrata", cadence="daily",
                 options={"domain": "d", "dataset": "x", "key": ["dos_id"]})
    store.write("dos", "p1.json.gz", gzip.compress(json.dumps([{"dos_id": "1"}]).encode()), url="u",
                when=datetime(2026, 12, 1, tzinfo=UTC))
    conn = connect(tmp_path / "r.sqlite")
    assert [(t, n) for _, t, n, _ in ingest_pending(conn, store, src, baseline=True)] == [(1, 1)]
    assert list(changes_since(conn, "2000-01-01")) == []
    assert conn.execute("SELECT count(*) FROM records").fetchone()[0] == 1
