#!/bin/bash
# Builds what appears when the ISO is opened in Windows or Linux: a .exe, a .deb, a .flatpak bundle and a .flatpakref.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; WORK=${MERCURY_WORK:-/work}; OUT=$WORK/out/setup; B=$WORK/setup-build; rm -rf "$OUT" "$B"; mkdir -p "$OUT" "$B"
export DEBIAN_FRONTEND=noninteractive; apt-get install -y -qq --no-install-recommends gcc-mingw-w64-x86-64 binutils-mingw-w64-x86-64 icoutils flatpak flatpak-builder zip >/dev/null 2>&1
cp "$REPO"/setup-media/README.txt "$REPO"/setup-media/autorun.inf "$OUT/"
# Windows
python3 -I -c "from PIL import Image; Image.open('$REPO/assets/generated/mercury-256.png').save('$B/mercury.ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
printf '1 ICON "%s"\n1 24 "%s"\n' "$B/mercury.ico" "$REPO/setup-media/windows/mercury-setup.manifest" > "$B/res.rc"
x86_64-w64-mingw32-windres "$B/res.rc" -O coff -o "$B/res.o"
x86_64-w64-mingw32-gcc -O2 -municode -mwindows -static -Wall -Wno-format -o "$OUT/Mercury Setup.exe" "$REPO/setup-media/windows/mercury-setup.c" "$B/res.o" -I"$REPO/setup-media/windows" -lcomctl32 -lcomdlg32 -lgdi32 -lole32 -lvirtdisk -lwinhttp -lbcrypt
x86_64-w64-mingw32-strip "$OUT/Mercury Setup.exe"; ls -la "$OUT/Mercury Setup.exe" | cut -c24-
# macOS app bundle (makes a Mercury USB from a Mac), plus a zip of it that keeps the executable bit.
cp -r "$REPO/setup-media/macos/Mercury Setup.app" "$OUT/"; mkdir -p "$OUT/Mercury Setup.app/Contents/Resources"; chmod 755 "$OUT/Mercury Setup.app/Contents/MacOS/mercury-setup"
python3 -I -c "from PIL import Image; Image.open('$REPO/assets/generated/mercury-256.png').save('$OUT/Mercury Setup.app/Contents/Resources/mercury.icns')"
(cd "$OUT" && rm -f "Mercury Setup - macOS.zip" && zip -qry "Mercury Setup - macOS.zip" "Mercury Setup.app") && ls -la "$OUT/Mercury Setup - macOS.zip" | cut -c24-
# The same app as a .dmg. Debian has no HFS+ tools, so it's an ISO 9660 image with Rock Ridge (keeps the executable bit), which macOS mounts like any .dmg.
mkdir -p "$B/dmg"; cp -a "$OUT/Mercury Setup.app" "$B/dmg/"; ln -s /Applications "$B/dmg/Applications"
DMG="$OUT/Mercury Setup - macOS.dmg"; rm -f "$DMG"; xorriso -as mkisofs -quiet -R -V "Mercury Setup" -o "$DMG" "$B/dmg"; ls -la "$DMG" | cut -c24-
# Debian package
D=$B/deb; mkdir -p "$D/DEBIAN" "$D/usr/bin" "$D/usr/share/applications" "$D/usr/share/icons/hicolor/128x128/apps"
install -m755 "$REPO/setup-media/linux/mercury-media-creator" "$D/usr/bin/"; install -m644 "$REPO/setup-media/linux/mercury-media-creator.desktop" "$D/usr/share/applications/"; install -m644 "$REPO/assets/generated/mercury-128.png" "$D/usr/share/icons/hicolor/128x128/apps/io.github.metalworks.MercuryMediaCreator.png"
cat > "$D/DEBIAN/control" <<C
Package: mercury-media-creator
Version: 1.0.0
Section: admin
Priority: optional
Architecture: all
Depends: python3, python3-gi, gir1.2-gtk-3.0, udisks2
Maintainer: Metalworks
Description: Mercury Setup: installs Mercury 1 Trident on a drive of its own, or makes a Mercury USB
 Writes Mercury Setup to the drive you choose (never the running system), verifies it, and restarts into setup.
C
dpkg-deb --root-owner-group -b "$D" "$OUT/Install Mercury - Linux.deb" >/dev/null; ls -la "$OUT/Install Mercury - Linux.deb" | cut -c24-
# Flatpak bundle. A .flatpakref must point at a hosted repository, so it's written only when one is configured.
export HOME=$WORK/flatpak-home XDG_DATA_HOME=$WORK/flatpak-home/.local/share; mkdir -p "$HOME"
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user -y --noninteractive flathub org.gnome.Platform//48 org.gnome.Sdk//48 >/dev/null 2>&1 || { echo "flatpak runtime download failed" >&2; exit 1; }
cd "$REPO/setup-media"; flatpak-builder --user --force-clean --disable-rofiles-fuse --state-dir="$B/fb-state" --repo="$WORK/out/flatpak-repo" "$B/fb" io.github.metalworks.MercuryMediaCreator.yml >"$B/fb.log" 2>&1 || { tail -20 "$B/fb.log" >&2; exit 1; }
flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo "$WORK/out/flatpak-repo" "$OUT/Install Mercury - Linux.flatpak" io.github.metalworks.MercuryMediaCreator; ls -la "$OUT/Install Mercury - Linux.flatpak" | cut -c24-
URL=${MERCURY_FLATPAK_REPO_URL:-}
if [ -n "$URL" ]; then
  printf '[Flatpak Ref]\nName=io.github.metalworks.MercuryMediaCreator\nBranch=master\nTitle=Mercury Media Creator\nUrl=%s\nRuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo\nIsRuntime=false\n' "$URL" > "$OUT/Install Mercury - Linux.flatpakref"
else
  echo "NOTE: no MERCURY_FLATPAK_REPO_URL: .flatpakref needs a hosted repository. Publish $WORK/out/flatpak-repo, then set it."
fi
echo SETUP_MEDIA_OK; ls -la "$OUT" | cut -c24-
