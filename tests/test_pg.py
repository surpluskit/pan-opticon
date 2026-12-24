"""Postgres record store tests. Run with PANOPTICON_TEST_PG=postgresql://... (a throwaway database)."""

import json
import os
from datetime import UTC, datetime

import pytest

from panopticon.config import Source

PG_URL = os.environ.get("PANOPTICON_TEST_PG")
pytestmark = pytest.mark.skipif(not PG_URL, reason="set PANOPTICON_TEST_PG to run Postgres tests")


@pytest.fixture
def pg():
    import psycopg

    from panopticon.db.pg import PgRecordStore

    with psycopg.connect(PG_URL, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS records, changes, ingested_snapshots")
    db = PgRecordStore(PG_URL)
    yield db
    db.close()


SRC = Source(id="dos", title="dos", method="socrata", cadence="daily",
             options={"domain": "d", "dataset": "x", "key": ["dos_id"]})


def write(store, name, rows, day):
    store.write("dos", name, json.dumps(rows).encode(), url="u", when=datetime(2026, 12, day, tzinfo=UTC))


def test_pg_change_list(store, pg):
    write(store, "p1.json", [{"dos_id": "1", "name": "ACME LLC", ":updated_at": "a"},
                             {"dos_id": "2", "name": "ZENITH INC", ":updated_at": "a"}], 1)
    write(store, "p2.json", [{"dos_id": "1", "name": "ACME LLC", ":updated_at": "b"},
                             {"dos_id": "2", "name": "ZENITH CORP", ":updated_at": "b"},
                             {"dos_id": "3", "name": "NEW CO", ":updated_at": "b"}], 2)
    results = pg.ingest_pending(store, SRC)
    assert [(t, n, c) for _, t, n, c in results] == [(2, 2, 0), (3, 1, 1)]
    assert pg.ingest_pending(store, SRC) == []
    changes = list(pg.changes_since("2026-12-02"))
    assert [(c["record_key"], c["change"]) for c in changes] == [("2", "changed"), ("3", "new")]
    assert changes[0]["record"]["name"] == "ZENITH CORP"
    assert list(pg.changes_since("2026-12-01", ["other"])) == []


def test_pg_baseline_and_repeated_keys(store, pg):
    write(store, "p1.json", [{"dos_id": "1", "v": 1}, {"dos_id": "1", "v": 2}], 1)
    results = pg.ingest_pending(store, SRC, baseline=True)
    assert [(t, n) for _, t, n, _ in results] == [(2, 1)]
    assert list(pg.changes_since("2000-01-01")) == []
    row = pg.conn.execute("SELECT payload->>'v' FROM records WHERE record_key = '1'").fetchone()
    assert row == ("2",)
