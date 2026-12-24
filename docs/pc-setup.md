# Running pan-opticon on a Windows PC

The full data set is large (company filings alone are ~21M rows; state
lobbying is ~178M) and refreshes daily, so it needs a machine with disk to
spare. This guide sets it up on a Windows PC, including Windows on ARM
(Surface/Snapdragon): Docker Desktop supports it and both images used here
(`postgres:16`, `python:3.12-slim`) have ARM64 builds.

What you get:

- **Postgres** in Docker, listening on this PC only (`127.0.0.1:5432`)
- **Raw snapshots** (dated, gzipped, never rewritten) in a folder you choose
- **A pipeline container** that pulls every daily source, loads it into
  Postgres and sleeps until the next day

## 1. Install

1. Install **Git for Windows** and **Docker Desktop** (choose the ARM64
   installer on a Snapdragon PC; keep the WSL 2 backend).
2. In Docker Desktop → Settings → Resources, give Docker at least 8 GB of
   memory, more if you can (Postgres uses it for caching). If C: is not the
   big drive, move Docker's disk image there too (Resources → Advanced →
   Disk image location): the Postgres database lives inside it.

## 2. Get the code

In PowerShell:

```powershell
cd C:\Automation
git clone https://github.com/surpluskit/pan-opticon.git
cd pan-opticon
git checkout claude/serene-cannon-86o0ds   # until this branch is merged
copy .env.example .env
notepad .env
```

In `.env` set at least:

| Setting | Value |
|---|---|
| `POSTGRES_PASSWORD` | a long random password |
| `PANOPTICON_DATA_DIR` | where raw snapshots go, e.g. `C:/Automation/pan-opticon-data` (forward slashes) |
| `PG_SHARED_BUFFERS` / `PG_CACHE_SIZE` | ~25% / ~75% of the memory you gave Docker |
| `OPENLEG_API_KEY`, `LEGISCAN_API_KEY` | free keys, for the bill sources (optional at first) |

`.env` is ignored by git; never commit it.

## 3. Start the database and check

```powershell
docker compose up -d db
docker compose run --rm pipeline panopticon sources
```

## 4. First full load (once, a few hours)

The first pull of each source downloads everything; later runs only fetch
what changed. `--baseline` loads a first pull without listing every row on
the change list.

```powershell
docker compose run --rm pipeline panopticon pull dos_active_corporations dos_all_filings
docker compose run --rm pipeline panopticon ingest --baseline dos_active_corporations dos_all_filings

docker compose run --rm pipeline panopticon pull acris_master acris_legals acris_parties nyc_elobbyist
docker compose run --rm pipeline panopticon ingest --baseline acris_master acris_legals acris_parties nyc_elobbyist
```

Rough sizes from the first run (Dec 2026): Active Corporations 4.3M rows
(~15 min to pull, ~6 min to load, ~4 GB in Postgres); All Filings 21.2M rows
(~1.5 h to pull, 1.1 GB of snapshots). A pull that is interrupted resumes from
its last page when you run it again.

**State lobbying** (`ethics_lobbying_bimonthly`, ~178M rows, ~8 GB of
snapshots) is skipped by `ingest` until it has its own loader; pull it only
when you want the raw files.

## 5. Daily refresh

```powershell
docker compose up -d pipeline
docker compose logs -f pipeline      # watch it
```

It runs at `DAILY_AT_UTC` (default 10:00 UTC), and restarts with Docker
Desktop. Turn on Docker Desktop → Settings → General → "Start Docker Desktop
when you sign in" so it survives reboots.

## Using the data

- Change list for a day: `docker compose run --rm pipeline panopticon changes --since 2026-12-24`
- SQL: any Postgres client at `localhost:5432`, database `panopticon`, user
  `panopticon`. Records are JSONB:

  ```sql
  SELECT payload->>'current_entity_name', payload->>'county'
  FROM records
  WHERE source = 'dos_active_corporations' AND payload->>'county' IN ('Nassau', 'Suffolk', 'Kings', 'Queens')
  LIMIT 20;
  ```

## Backups

Raw snapshots are the source of truth: everything in Postgres can be rebuilt
from them with `ingest`. Back up `PANOPTICON_DATA_DIR` (and the `.env`) to an
external drive or cloud storage. For the database itself:

```powershell
docker compose exec db pg_dump -U panopticon -Fc panopticon > C:\Automation\panopticon.dump
```
