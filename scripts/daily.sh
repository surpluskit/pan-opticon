#!/usr/bin/env bash
# Daily refresh loop: pull every daily source, load new snapshots, sleep until
# the next DAILY_AT_UTC (HH:MM). Weekly and bimonthly sources run on their days.
set -u
at=${DAILY_AT_UTC:-10:00}
log() { echo "[$(date -u +%FT%TZ)] $*"; }
run_once() {
  log "pull daily"
  panopticon pull --cadence daily || log "some daily pulls failed (see above); continuing"
  if [ "$(date -u +%u)" = "7" ]; then
    log "pull weekly"
    panopticon pull --cadence weekly || log "some weekly pulls failed"
  fi
  if [ "$(date -u +%d)" = "01" ] && [ $(( 10#$(date -u +%m) % 2 )) = 1 ]; then
    log "pull bimonthly"
    panopticon pull --cadence bimonthly || log "some bimonthly pulls failed"
  fi
  log "ingest"
  panopticon ingest || log "ingest failed"
  log "done"
}
while true; do
  run_once
  now=$(date -u +%s)
  next=$(date -u -d "today $at" +%s)
  [ "$next" -le "$now" ] && next=$(date -u -d "tomorrow $at" +%s)
  log "sleeping until $(date -u -d @"$next" +%FT%TZ)"
  sleep $(( next - now ))
done
