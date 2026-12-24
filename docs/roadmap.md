# Roadmap

Order follows the plan: statewide and NYC bulk layers first (they define the
entities everything joins to), Long Island last (FOIL and PDF parsing).

## Week 1: state backbone and NYC layer

- [x] Source registry for every source in the plan (`config/sources.yaml`)
- [x] Raw snapshot store with manifest and watermarks
- [x] Socrata collector (data.ny.gov, NYC Open Data), incremental on `:updated_at`
- [x] Open Legislation bill-updates collector
- [x] LegiScan dataset collector (re-downloads only when the hash changes)
- [x] Record store and daily change list
- [x] Name, address and bill-number normalization with tests
- [ ] Get keys: Open Legislation, LegiScan, Socrata app token; request a Legistar token by email
- [x] Network access to data.ny.gov, NYC Open Data, Open Legislation, LegiScan (environment `pan-opticon`)
- [x] Confirm columns on each Socrata dataset and set `key` fields (all but eLobbyist done 2026-12-14)
- [x] Live smoke test: 1,000 rows from each Socrata source pulled, ingested, change list produced
- [ ] Pick a record key for eLobbyist
- [x] Full first pull (2026-12-21): Active Corporations 4.30M rows and All Filings 21.25M rows (21.21M unique), both loaded into the record store
- [ ] Ethics lobbying: ~178M rows per its metadata; 57.1M pulled (page 5,714, checkpoint saved) before stopping for disk space. Finish on a host with room, or pull only the columns the loader needs
- [ ] Ethics lobbying loader: collapse the cross-product rows into filings, subjects, parties lobbied, expenses and bill numbers (`focus_identifying_number`)
- [x] Postgres record store (COPY + set-based merge) and a Docker Compose stack for one machine (docs/pc-setup.md)
- [ ] Set up on the PC (C:\Automation) and run the first full loads there
- [ ] Add ids for the other five Ethics Commission datasets, the DOS status and name history datasets, and ACRIS References, Remarks and code tables
- [ ] First full pulls: DOS All Filings, Active Corporations, Ethics lobbying, ACRIS (Kings, Queens), eLobbyist
- [ ] Board of Elections bulk files: record the zip URLs, add a file collector
- [ ] NYC: PLUTO, DOF assessment, rolling sales, CFB, Checkbook NYC collectors
- [ ] **Send FOIL requests** (drafts in `pan-opticon-foil`); they take weeks

## Week 2: entity resolution

- [ ] Loaders from the record store into `schema.sql` tables
- [ ] DOS entity table with `match_key` blocking
- [ ] Rules: lobbying client → entity, ACRIS party → entity, vendor → entity, donor/employer → entity
- [ ] Bill ← lobbying via `find_bill_numbers`; bill → official via sponsor ids
- [ ] Test on a handful of known companies; measure precision by hand
- [ ] Review queue for fuzzy links below a score threshold

## Weeks 2–4: Long Island

- [ ] NYS tax parcels for Suffolk
- [ ] Decide on the $500/yr Suffolk AREIS license
- [ ] Read the Suffolk Clerk Use and Dissemination Agreement before any bulk use
- [ ] Nassau Agenda Center RSS + PDF packet parser
- [ ] Suffolk resolution search + PDF parser
- [ ] Nassau open checkbook
- [ ] Load FOIL responses as they arrive

## Then

- [ ] Bills-to-Company heatmap: sponsor → lobbying clients naming the bill → their donations to the sponsor → their contracts and property
- [ ] Daily job runner (cron or a scheduler on a host with storage; not GitHub Actions, which would need the data in git)
- [ ] Public view with source and date on every fact; dispute process
- [ ] Lawyer review (FCRA) before any public launch or paid product
