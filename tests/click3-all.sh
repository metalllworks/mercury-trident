#!/bin/bash
# Inside the test VM, as the desktop user: runs tests/click3.py on every Trident app. Reports go to $1 (default /mnt/xfer/click3).
O=${1:-/mnt/xfer/click3}; mkdir -p "$O"; R=$(cd "$(dirname "$0")/.." && pwd)
python3 - "$R" <<'P' | while IFS='|' read -r exe mod; do
import sys
src = open(sys.argv[1] + "/tools/gen_launchers.py").read(); ns = {}
exec(src[src.index('S = "trident.apps.small"'):src.index("\nmime = []")], ns)
for exe, _n, mod, *_ in ns["APPS"]: print(f"{exe}|{mod}")
P
  echo "== $exe"; TRIDENT_APP=$exe timeout 600 python3 "$R/tests/click3.py" "$O/$exe.json" $mod > "$O/$exe.log" 2>&1 || echo "exit $? for $exe" >> "$O/$exe.log"
done
echo ALLDONE > "$O/done"
