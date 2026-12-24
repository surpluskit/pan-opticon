"""PostgreSQL record store: same contract as the SQLite one, built for volume.

Each snapshot page is COPYed into a temporary staging table and merged with
set-based SQL, so a 50,000-row page is a handful of statements rather than
50,000 round trips. Payloads are JSONB, which Postgres compresses on its own
(TOAST) and which can be queried in place: payload->>'dos_id'.

Select it with PANOPTICON_DB=postgresql://user:pass@host:5432/panopticon
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import psycopg

from ..config import Source
from ..storage import RawStore, Snapshot, utcnow
from .records import content_hash, default_key, record_key, records_in

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    source      TEXT NOT NULL,
    record_key  TEXT NOT NULL,
    row_hash    TEXT NOT NULL,
    payload     JSONB NOT NULL,
    first_seen  TIMESTAMPTZ NOT NULL,
    last_seen   TIMESTAMPTZ NOT NULL,
    snapshot    TEXT NOT NULL,
    PRIMARY KEY (source, record_key)
);
CREATE TABLE IF NOT EXISTS changes (
    id          BIGSERIAL PRIMARY KEY,
    source      TEXT NOT NULL,
    record_key  TEXT NOT NULL,
    change      TEXT NOT NULL CHECK (change IN ('new', 'changed')),
    seen_at     TIMESTAMPTZ NOT NULL,
    snapshot    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS changes_seen ON changes (seen_at);
CREATE TABLE IF NOT EXISTS ingested_snapshots (
    path        TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL,
    records     INTEGER NOT NULL
);
"""


class PgRecordStore:
    def __init__(self, url: str):
        self.conn = psycopg.connect(url, autocommit=False)
        with self.conn.transaction():
            self.conn.execute(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def ingest_snapshot(self, source: Source, content: bytes, snap: Snapshot, baseline: bool) -> tuple[int, int, int]:
        keys = default_key(source)
        staged: dict[str, tuple[str, str]] = {}
        total = 0
        for rec in records_in(source, content, snap.path):
            total += 1
            h = content_hash(rec)
            # Last row wins when a page repeats a key, as in the SQLite store.
            staged[record_key(rec, keys, h)] = (h, json.dumps(rec, default=str))

        cur = self.conn.cursor()
        cur.execute(
            "CREATE TEMP TABLE stage (record_key TEXT PRIMARY KEY, row_hash TEXT, payload JSONB) ON COMMIT DROP"
        )
        with cur.copy("COPY stage (record_key, row_hash, payload) FROM STDIN") as copy:
            for k, (h, payload) in staged.items():
                copy.write_row((k, h, payload))

        params = {"src": source.id, "seen": snap.fetched_at, "snap": snap.path}
        if not baseline:
            cur.execute(
                """
                INSERT INTO changes (source, record_key, change, seen_at, snapshot)
                SELECT %(src)s, s.record_key,
                       CASE WHEN r.record_key IS NULL THEN 'new' ELSE 'changed' END,
                       %(seen)s, %(snap)s
                FROM stage s
                LEFT JOIN records r ON r.source = %(src)s AND r.record_key = s.record_key
                WHERE r.record_key IS NULL OR r.row_hash <> s.row_hash
                ORDER BY s.record_key
                """,
                params,
            )
        cur.execute(
            """
            SELECT count(*) FILTER (WHERE r.record_key IS NULL),
                   count(*) FILTER (WHERE r.record_key IS NOT NULL AND r.row_hash <> s.row_hash)
            FROM stage s
            LEFT JOIN records r ON r.source = %(src)s AND r.record_key = s.record_key
            """,
            params,
        )
        new, changed = cur.fetchone()
        cur.execute(
            """
            INSERT INTO records AS r (source, record_key, row_hash, payload, first_seen, last_seen, snapshot)
            SELECT %(src)s, record_key, row_hash, payload, %(seen)s, %(seen)s, %(snap)s FROM stage
            ON CONFLICT (source, record_key) DO UPDATE SET
                last_seen = excluded.last_seen,
                row_hash  = CASE WHEN r.row_hash <> excluded.row_hash THEN excluded.row_hash ELSE r.row_hash END,
                payload   = CASE WHEN r.row_hash <> excluded.row_hash THEN excluded.payload ELSE r.payload END,
                snapshot  = CASE WHEN r.row_hash <> excluded.row_hash THEN excluded.snapshot ELSE r.snapshot END
            """,
            params,
        )
        return total, new, changed

    def ingest_pending(
        self, store: RawStore, source: Source, baseline: bool = False
    ) -> list[tuple[Snapshot, int, int, int]]:
        done = {
            r[0]
            for r in self.conn.execute("SELECT path FROM ingested_snapshots WHERE source = %s", (source.id,))
        }
        self.conn.commit()
        results = []
        for snap in store.manifest(source.id):
            if snap.path in done:
                continue
            content = (store.root / snap.path).read_bytes()
            with self.conn.transaction():
                total, new, changed = self.ingest_snapshot(source, content, snap, baseline)
                self.conn.execute(
                    "INSERT INTO ingested_snapshots VALUES (%s, %s, %s, %s, %s)",
                    (snap.path, source.id, snap.sha256, utcnow(), total),
                )
            results.append((snap, total, new, changed))
        return results

    def changes_since(self, since: str, sources: list[str] | None = None) -> Iterator[dict]:
        sql = (
            "SELECT c.source, c.record_key, c.change, c.seen_at, c.snapshot, r.payload "
            "FROM changes c JOIN records r ON r.source = c.source AND r.record_key = c.record_key "
            "WHERE c.seen_at >= %s"
        )
        params: list = [since]
        if sources:
            sql += " AND c.source = ANY(%s)"
            params.append(sources)
        sql += " ORDER BY c.seen_at, c.id"
        with self.conn.cursor(name="changes") as cur:  # server-side cursor: streams large lists
            cur.execute(sql, params)
            for source, key, change, seen_at, snapshot, payload in cur:
                yield {
                    "source": source,
                    "record_key": key,
                    "change": change,
                    "seen_at": seen_at.isoformat(),
                    "snapshot": snapshot,
                    "record": payload,
                }
        self.conn.commit()
