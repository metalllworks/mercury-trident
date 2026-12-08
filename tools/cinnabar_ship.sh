#!/bin/bash
# Copies the Cinnabar web app to ~/Desktop/cinnabar with fresh ?v= stamps so browsers drop cached JS/CSS, plus the database update.
set -e; cd "$(dirname "$0")/.."; W=vendor/quicksilver/cinnabar/web; OUT="${1:-$HOME/Desktop/cinnabar}"; V=$(date +%Y%m%d%H%M)
python3 - "$W" "$V" <<'PY'
import re, sys, pathlib
w, v = pathlib.Path(sys.argv[1]), sys.argv[2]
for p in w.glob("*.html"):
    s = p.read_text(); n = re.sub(r'((?:src|href)="(?!https?:|//)[^"?#]+\.(?:js|css))(?:\?v=\d+)?"', rf'\1?v={v}"', s)
    if n != s: p.write_text(n)
PY
mkdir -p "$OUT"
rsync -a --delete --exclude '*.sql' --exclude '*.zip' --exclude /db "$W"/ "$OUT"/
rsync -a --delete --exclude test vendor/quicksilver/cinnabar/db/ "$OUT/db/"
tools/cinnabar_sql.sh "$OUT/cinnabar-1.3.0.sql"; sed -e '1s/.*/-- Class games for Cinnabar. Run once, before cinnabar-1.3.0.sql. If it says games are already set up, skip it./' -e "s/Cesium is already installed on this Cinnabar server/Games are already set up on this server. Skip this file./" vendor/quicksilver/cinnabar/db/cesium.sql > "$OUT/games.sql"; rm -f "$OUT/cesium.sql"; [ -f out/delete-all-users.sql ] && cp out/delete-all-users.sql "$OUT/"
(cd "$OUT" && rm -f cinnabar-1.3.0.zip && python3 -c "import zipfile,pathlib;z=zipfile.ZipFile('cinnabar-1.3.0.zip','w',zipfile.ZIP_DEFLATED);[z.write(p) for p in sorted(pathlib.Path('.').rglob('*')) if p.is_file() and p.suffix not in ('.sql','.zip') and p.parts[0] != 'db']")
echo "shipped $V to $OUT"
cp LICENSE "$OUT/LICENSE"
