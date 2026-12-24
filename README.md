# pan-opticon

A transparency system on how businesses and individuals deal with New York
state and local government, starting with **Nassau, Suffolk, Kings and Queens**.

It collects public records in three families and joins them:

- **Property**: deeds, mortgages and parties (ACRIS for Kings and Queens; county clerks for Nassau and Suffolk)
- **Companies and state filings**: every NYS DOS entity filing, UCC, assumed names
- **Bills**: state bills (Open Legislation, LegiScan), NYC Council (Legistar), Nassau and Suffolk legislatures, tracked from introduction to signing or veto

plus the records that connect them: lobbying, campaign finance and government contracts.

The full plan is in the Claude Doc
[NY public data collection plan](https://claude.ai/artifact/8uw8ju8aFwGKgwgNXmi6qG).
FOIL requests are drafted and tracked in the private repository
`surpluskit/pan-opticon-foil`.

## How it works

```
sources.yaml ─► collectors ─► data/raw/<source>/<date>/…  (dated, never rewritten)
                                   │
                                   ▼
                         data/records.sqlite  ─► change list (JSON lines)
                                   │
                                   ▼
                 entity resolution ─► joined model (src/panopticon/db/schema.sql)
```

1. **Collect.** Each source in [`config/sources.yaml`](config/sources.yaml) has a method:
   `socrata` (data.ny.gov, NYC Open Data), `openleg`, `legiscan` are automated;
   `manual` and `foil` sources are listed so the registry is the coverage checklist.
   Pulls are incremental and stored raw with a manifest (URL, time, SHA-256, rows).
2. **Track changes.** Snapshots load into a record store; every new or changed
   record lands in the change list, which is what the downstream model reads.
3. **Join.** The DOS ID is the master key for companies and the official is the
   second hub. Names and addresses are normalized in
   [`normalize/names.py`](src/panopticon/normalize/names.py); bill numbers are
   pulled out of lobbying subjects by [`normalize/bills.py`](src/panopticon/normalize/bills.py).
   Every link records whether it is exact, fuzzy or inferred.

## Quick start

```bash
pip install -e '.[dev]'
cp .env.example .env            # add OPENLEG_API_KEY, LEGISCAN_API_KEY (both free)
set -a; . ./.env; set +a

panopticon sources              # the registry, all 4 counties
panopticon pull dos_active_corporations --max-pages 1   # smoke test
panopticon pull --cadence daily # everything automated that refreshes daily
panopticon ingest
panopticon changes --since 2026-12-14
```

`--max-pages` is for testing and does not advance the watermark. The first full
ACRIS pull is tens of millions of rows; run it once, off-hours.

## Running it for real

The full data set needs its own machine. [docs/pc-setup.md](docs/pc-setup.md)
sets it up on a Windows PC (ARM included) with Docker: Postgres, a snapshots
folder and a daily refresh. Set `PANOPTICON_DB=postgresql://...` to use
Postgres outside Docker; without it the record store is a local SQLite file.

## Ground rules

See [docs/legal.md](docs/legal.md). In short: use bulk copies, never scrape
county search sites; keep dated snapshots; credit LegiScan (CC BY 4.0); focus on
public roles; label every inferred link; never put collected data, keys or
FOIL correspondence in this repository (it is public).

## Status

See [docs/roadmap.md](docs/roadmap.md).
