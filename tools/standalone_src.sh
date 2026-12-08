#!/bin/sh
# The source bundle the Standalone apps workflow builds from: the same files the Linux packages ship, plus standalone/.
set -e
R=$(cd "$(dirname "$0")/.." && pwd); T=$(mktemp -d); mkdir -p "$T/app"
cp "$R/trident/trident/apps/finaledit.py" "$R/trident/trident/apps/fe_license.py" "$T/app/"
cp -r "$R/trident/trident" "$T/app/trident"; cp -r "$R/mercury/mercury" "$T/app/mercury"; cp -r "$R/standalone" "$T/standalone"
find "$T" -name __pycache__ -prune -exec rm -rf {} +
tar -C "$T" --owner=0 --group=0 -czf "${1:-$R/out/standalone-src.tar.gz}" app standalone; rm -rf "$T"; echo "${1:-$R/out/standalone-src.tar.gz}"
