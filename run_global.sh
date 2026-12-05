#!/usr/bin/env bash
# Screen US, EU, China, emerging markets, Korea, Japan, Canada and Australia,
# then replace the Supabase table with the results.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p results cache

OUT="results/screen_$(date +%Y%m%d).csv"
docker compose build
docker compose run --rm screener \
  --market sp500 sp400 sp600 eu nikkei225 kospi200 tsx asx200 hsi nifty50 \
  --region cn hk in tw br mx za id th my sa \
  --min-mcap 3e8 --limit 250 \
  --out "$OUT" \
  "$@"
docker compose run --rm upload "$OUT"
