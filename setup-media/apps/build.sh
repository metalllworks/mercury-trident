#!/bin/bash
# Builds the Windows .exe and macOS .dmg launchers for Cinnabar, EarCandy and EyeCandy into $1.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; OUT="${1:?output dir}"; B=$(mktemp -d); mkdir -p "$OUT"
BASE=https://cinnabr.github.io
while IFS='|' read -r name id path; do
  url="$BASE/$path"
  python3 -I -c "from PIL import Image; Image.open('$HERE/$id.png').save('$B/$id.ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
  printf '1 ICON "%s"\n' "$B/$id.ico" > "$B/$id.rc"; x86_64-w64-mingw32-windres "$B/$id.rc" -O coff -o "$B/$id.o"
  x86_64-w64-mingw32-gcc -O2 -municode -mwindows -static -Wall -DAPP_NAME="L\"$name\"" -DAPP_URL="L\"$url\"" -o "$OUT/$name.exe" "$HERE/launcher.c" "$B/$id.o" -lshell32
  x86_64-w64-mingw32-strip "$OUT/$name.exe"
  A="$B/dmg-$id/$name.app/Contents"; mkdir -p "$A/MacOS" "$A/Resources"
  install -m755 "$HERE/launcher.sh" "$A/MacOS/launcher"; printf '%s' "$url" > "$A/Resources/url"
  python3 -I -c "from PIL import Image; Image.open('$HERE/$id.png').save('$A/Resources/icon.icns')"
  cat > "$A/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
	<key>CFBundleName</key><string>$name</string>
	<key>CFBundleDisplayName</key><string>$name</string>
	<key>CFBundleIdentifier</key><string>io.github.cinnabr.$id</string>
	<key>CFBundleVersion</key><string>1.0.0</string>
	<key>CFBundleShortVersionString</key><string>1.0</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleExecutable</key><string>launcher</string>
	<key>CFBundleIconFile</key><string>icon</string>
	<key>LSMinimumSystemVersion</key><string>10.13</string>
</dict></plist>
P
  ln -s /Applications "$B/dmg-$id/Applications"
  xorriso -as mkisofs -quiet -R -V "$name" -o "$OUT/$name.dmg" "$B/dmg-$id" 2>/dev/null
done <<L
Cinnabar|cinnabar|index.html
EarCandy|earcandy|earcandy.html?app
EyeCandy|eyecandy|eyecandy.html
L
rm -rf "$B"; ls -la "$OUT"
