#!/bin/bash
# Builds the one-paste Cinnabar database update (every file here is safe to run again; cesium.sql is separate, run once).
set -e; D="$(dirname "$0")/../vendor/quicksilver/cinnabar/db"; OUT="${1:-/dev/stdout}"
{ echo "-- Cinnabar 1.3.0 database update. Safe to run again. Run games.sql once first if class games were never set up on this server."
  for f in schema signup sync classroom forms suite play ratelimit media music keys admin mfa; do echo; echo "-- ===== db/$f.sql"; cat "$D/$f.sql"; done
  for f in "$D"/fixes/*.sql; do echo; echo "-- ===== db/fixes/$(basename "$f")"; cat "$f"; done
  echo; echo "notify pgrst, 'reload schema';"; } > "$OUT"
