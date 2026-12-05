#!/usr/bin/env bash
# Screen and upload to Supabase. Used by the scheduler.
#
#   scripts/run.sh weekly   re-download all financial statements, rebuild the
#                           ticker universe, screen, upload       (hours)
#   scripts/run.sh daily    reuse last week's statements, fetch only the latest
#                           closing prices, screen, upload        (minutes)
#
# The daily run falls back to a weekly run if there is no universe yet.
# A lock stops two runs overlapping (a daily run waits for a long weekly one).
set -euo pipefail
cd "$(dirname "$0")/.."

MODE="${1:-daily}"
STAMP="$(date +%Y%m%d)"
UNIVERSE=results/universe.txt
mkdir -p results cache results/logs
LOG="results/logs/${MODE}_$(date +%Y%m%d_%H%M).log"
exec > >(tee -a "$LOG") 2>&1

[ -s con_string_supabase.txt ] || { echo "con_string_supabase.txt missing or empty (see con_string_supabase.txt.example)"; exit 1; }

exec 9>results/.run.lock
flock 9

if [ "$MODE" = daily ] && [ ! -s "$UNIVERSE" ]; then
  echo "No $UNIVERSE yet: running the weekly full run instead."
  MODE=weekly
fi

echo "== $(date -Is) $MODE run"
docker compose build -q

OUT="results/screen_${STAMP}_${MODE}.csv"
case "$MODE" in
  weekly)
    mapfile -t ARGS < <(grep -v '^\s*#' scripts/markets.conf | grep -v '^\s*$' | xargs -n1)
    docker compose run --rm -T screener "${ARGS[@]}" \
      --max-age-days 6 --workers 3 --universe-out "$UNIVERSE" --out "$OUT" --top 20
    ;;
  daily)
    docker compose run --rm -T screener --tickers-file "$UNIVERSE" \
      --prices-only --workers 8 --out "$OUT" --top 20
    ;;
  *) echo "usage: $0 daily|weekly"; exit 2 ;;
esac

docker compose run --rm -T upload "$OUT"

# Keep two weeks of CSVs and logs.
find results -maxdepth 1 -name 'screen_*.csv' -mtime +14 -delete
find results/logs -name '*.log' -mtime +14 -delete
echo "== $(date -Is) done"
