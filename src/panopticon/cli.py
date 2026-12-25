"""pan-opticon command line.

    panopticon sources [--layer bills] [--automated]
    panopticon pull dos_all_filings openleg_bills [--max-pages N]
    panopticon pull --cadence daily
    panopticon ingest [SOURCE ...]
    panopticon changes --since 2026-12-14 [--source openleg_bills]
"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime

import click

from .collectors import COLLECTORS, MissingCredential
from .config import data_dir, load_registry
from .db.records import open_store
from .storage import RawStore


def _db_target() -> str:
    return os.environ.get("PANOPTICON_DB") or str(data_dir() / "records.sqlite")


@click.group()
def main() -> None:
    """Collect NY public records for Nassau, Suffolk, Kings and Queens."""


@main.command()
@click.option("--layer", help="companies, bills, lobbying, campaign_finance, contracts, property")
@click.option("--automated/--all", default=False, help="Only sources with a collector.")
def sources(layer: str | None, automated: bool) -> None:
    """List the source registry."""
    for src in load_registry().values():
        if layer and src.layer != layer:
            continue
        if automated and not src.automated:
            continue
        flag = "auto" if src.automated else src.method
        click.echo(f"{src.id:34} {flag:8} {src.cadence:9} {','.join(src.area):28} {src.title}")


@main.command()
@click.argument("source_ids", nargs=-1)
@click.option("--cadence", help="Pull every automated source with this cadence.")
@click.option("--max-pages", type=int, help="Stop after N pages (testing). The watermark is not advanced.")
@click.option("--page-size", type=int, help="Rows per page for Socrata sources (default 50000).")
def pull(source_ids: tuple[str, ...], cadence: str | None, max_pages: int | None, page_size: int | None) -> None:
    """Pull sources into dated raw snapshots."""
    registry = load_registry()
    targets = list(source_ids)
    if cadence:
        # Sources marked `ingest: false` have no loader yet; pull them only by name.
        targets += [
            s.id
            for s in registry.values()
            if s.cadence == cadence and s.automated and s.get("ingest", True) is not False
        ]
    if not targets:
        raise click.UsageError("name at least one source or use --cadence")
    store = RawStore()
    failed = False
    for sid in targets:
        src = registry.get(sid)
        if src is None:
            raise click.UsageError(f"unknown source {sid}")
        collector_cls = COLLECTORS.get(src.method)
        if collector_cls is None:
            click.echo(f"{sid}: method {src.method} has no collector; skipped", err=True)
            continue
        if page_size:
            src.options["page_size"] = page_size
        try:
            snaps = collector_cls(src, store).run(max_pages=max_pages)
        except MissingCredential as exc:
            click.echo(str(exc), err=True)
            failed = True
            continue
        except Exception as exc:  # noqa: BLE001 - keep going; report at the end
            click.echo(f"{sid}: FAILED {exc}", err=True)
            failed = True
            continue
        rows = sum(s.rows or 0 for s in snaps)
        click.echo(f"{sid}: {len(snaps)} file(s), {rows} row(s)")
    if failed:
        sys.exit(1)


@main.command()
@click.argument("source_ids", nargs=-1)
@click.option("--baseline", is_flag=True, help="First full load: store records without adding them to the change list.")
def ingest(source_ids: tuple[str, ...], baseline: bool) -> None:
    """Load new raw snapshots into the record store and change list."""
    registry = load_registry()
    store = RawStore()
    db = open_store(_db_target())
    for sid in source_ids or [s.id for s in registry.values() if s.automated]:
        if registry[sid].get("ingest", True) is False:
            click.echo(f"{sid}: skipped (ingest: false in sources.yaml; needs its own loader)", err=True)
            continue
        for snap, total, new, changed in db.ingest_pending(store, registry[sid], baseline):
            click.echo(f"{sid}: {snap.path}: {total} records, {new} new, {changed} changed")


@main.command()
@click.option("--since", default=lambda: datetime.now(UTC).date().isoformat(), show_default="today (UTC)")
@click.option("--source", "sources_", multiple=True)
def changes(since: str, sources_: tuple[str, ...]) -> None:
    """Print the change list as JSON lines (what the local model reads)."""
    db = open_store(_db_target())
    for item in db.changes_since(since, list(sources_) or None):
        click.echo(json.dumps(item, sort_keys=True))


if __name__ == "__main__":
    main()
