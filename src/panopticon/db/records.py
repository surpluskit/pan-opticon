"""Record store and daily change list.

Raw snapshots are flattened into one SQLite table of records, keyed by
(source, record_key). Each ingest compares a record's content hash with what
was stored and writes a row to `changes` when it is new or different. The
change list is what downstream consumers (the local model, alerts) read.

Record keys come from the source's `key` fields in config/sources.yaml. When
no key is configured the content hash is the key, so an edited record shows
up as a new one; configure keys once the columns are confirmed.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zlib
from collections.abc import Iterable, Iterator
from pathlib import Path

from ..collectors.legiscan import bills_from_zip
from ..collectors.openleg import items_from_snapshot
from ..collectors.socrata import rows_from_snapshot
from ..config import Source
from ..storage import RawStore, Snapshot, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    source      TEXT NOT NULL,
    record_key  TEXT NOT NULL,
    row_hash    TEXT NOT NULL,
    payload     BLOB NOT NULL,      -- zlib-compressed JSON
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    snapshot    TEXT NOT NULL,
    PRIMARY KEY (source, record_key)
);
CREATE TABLE IF NOT EXISTS changes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,
    record_key  TEXT NOT NULL,
    change      TEXT NOT NULL CHECK (change IN ('new', 'changed')),
    seen_at     TEXT NOT NULL,
    snapshot    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS changes_seen ON changes (seen_at);
CREATE TABLE IF NOT EXISTS ingested_snapshots (
    path        TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    records     INTEGER NOT NULL
);
"""

# Socrata system fields change on every re-publish; leave them out of the hash.
IGNORED_FIELDS = {":id", ":created_at", ":updated_at", ":version"}


def pack(record: dict) -> bytes:
    return zlib.compress(json.dumps(record, sort_keys=True, default=str).encode(), 6)


def unpack(payload: bytes | str) -> dict:
    return json.loads(zlib.decompress(payload) if isinstance(payload, bytes) else payload)


def connect(path: Path | str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.executescript(SCHEMA)
    return conn


def content_hash(record: dict) -> str:
    clean = {k: v for k, v in record.items() if k not in IGNORED_FIELDS}
    return hashlib.sha256(json.dumps(clean, sort_keys=True, default=str).encode()).hexdigest()


def _dig(record: dict, dotted: str):
    value = record
    for part in dotted.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def record_key(record: dict, key_fields: list[str], row_hash: str) -> str:
    if key_fields:
        parts = [_dig(record, f) for f in key_fields]
        if all(p not in (None, "") for p in parts):
            return "|".join(str(p) for p in parts)
    return f"hash:{row_hash}"


def records_in(source: Source, content: bytes, name: str) -> Iterator[dict]:
    if source.method == "socrata":
        yield from rows_from_snapshot(content)
    elif source.method == "openleg":
        yield from items_from_snapshot(json.loads(content))
    elif source.method == "legiscan" and name.endswith(".zip"):
        yield from bills_from_zip(content)


def default_key(source: Source) -> list[str]:
    if source.method == "legiscan":
        return ["bill_id"]
    return list(source.get("key") or [])


def ingest_records(
    conn: sqlite3.Connection,
    source: Source,
    records: Iterable[dict],
    snapshot_path: str,
    seen_at: str,
    baseline: bool = False,
) -> tuple[int, int, int]:
    """Upsert records; return (total, new, changed).

    With baseline=True nothing goes to the change list: use it for a source's
    first full load, which would otherwise list every record as new.
    """
    keys = default_key(source)
    total = new = changed = 0
    cur = conn.cursor()
    for rec in records:
        total += 1
        h = content_hash(rec)
        k = record_key(rec, keys, h)
        row = cur.execute(
            "SELECT row_hash FROM records WHERE source = ? AND record_key = ?", (source.id, k)
        ).fetchone()
        if row is None:
            cur.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?)",
                (source.id, k, h, pack(rec), seen_at, seen_at, snapshot_path),
            )
            if not baseline:
                cur.execute(
                    "INSERT INTO changes (source, record_key, change, seen_at, snapshot) VALUES (?, ?, 'new', ?, ?)",
                    (source.id, k, seen_at, snapshot_path),
                )
            new += 1
        elif row[0] != h:
            cur.execute(
                "UPDATE records SET row_hash = ?, payload = ?, last_seen = ?, snapshot = ? "
                "WHERE source = ? AND record_key = ?",
                (h, pack(rec), seen_at, snapshot_path, source.id, k),
            )
            if not baseline:
                cur.execute(
                    "INSERT INTO changes (source, record_key, change, seen_at, snapshot) VALUES (?, ?, 'changed', ?, ?)",
                    (source.id, k, seen_at, snapshot_path),
                )
            changed += 1
        else:
            cur.execute(
                "UPDATE records SET last_seen = ? WHERE source = ? AND record_key = ?", (seen_at, source.id, k)
            )
    return total, new, changed


def ingest_pending(
    conn: sqlite3.Connection, store: RawStore, source: Source, baseline: bool = False
) -> list[tuple[Snapshot, int, int, int]]:
    """Ingest every snapshot of `source` not ingested yet, oldest first."""
    done = {r[0] for r in conn.execute("SELECT path FROM ingested_snapshots WHERE source = ?", (source.id,))}
    results = []
    for snap in store.manifest(source.id):
        if snap.path in done:
            continue
        content = (store.root / snap.path).read_bytes()
        with conn:
            total, new, changed = ingest_records(
                conn, source, records_in(source, content, snap.path), snap.path, snap.fetched_at, baseline
            )
            conn.execute(
                "INSERT INTO ingested_snapshots VALUES (?, ?, ?, ?, ?)",
                (snap.path, source.id, snap.sha256, utcnow().isoformat(), total),
            )
        results.append((snap, total, new, changed))
    return results


def changes_since(conn: sqlite3.Connection, since: str, sources: list[str] | None = None) -> Iterator[dict]:
    sql = (
        "SELECT c.source, c.record_key, c.change, c.seen_at, c.snapshot, r.payload "
        "FROM changes c JOIN records r ON r.source = c.source AND r.record_key = c.record_key "
        "WHERE c.seen_at >= ?"
    )
    params: list = [since]
    if sources:
        sql += f" AND c.source IN ({','.join('?' * len(sources))})"
        params += sources
    sql += " ORDER BY c.seen_at, c.id"
    for source, key, change, seen_at, snapshot, payload in conn.execute(sql, params):
        yield {
            "source": source,
            "record_key": key,
            "change": change,
            "seen_at": seen_at,
            "snapshot": snapshot,
            "record": unpack(payload),
        }


class SqliteRecordStore:
    """The original single-file store: fine for tests and small runs."""

    def __init__(self, path: Path | str):
        self.conn = connect(path)

    def close(self) -> None:
        self.conn.close()

    def ingest_pending(self, store: RawStore, source: Source, baseline: bool = False):
        return ingest_pending(self.conn, store, source, baseline)

    def changes_since(self, since: str, sources: list[str] | None = None) -> Iterator[dict]:
        return changes_since(self.conn, since, sources)


def open_store(target: str | Path):
    """PANOPTICON_DB value -> record store. postgresql:// URLs use Postgres; anything else is a SQLite path."""
    target = str(target)
    if target.startswith(("postgresql://", "postgres://")):
        from .pg import PgRecordStore

        return PgRecordStore(target)
    return SqliteRecordStore(target)
