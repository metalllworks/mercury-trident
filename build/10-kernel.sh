#!/bin/bash
# Builds the Hermes kernel from kernel.org source into .deb packages in $OUT. Runs on Debian 13 as root.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; W=${MERCURY_WORK:-/work}/kernel; OUT=${MERCURY_WORK:-/work}/out/kernel
V=6.18.62; S="$W/linux-$V"; mkdir -p "$W" "$OUT"; cd "$W"
[ -f linux-$V.tar.xz ] || curl -fsSLO https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$V.tar.xz
[ -d pristine ] || { mkdir pristine; tar xf linux-$V.tar.xz -C pristine; }
if [ "${1:-}" = fresh ] || [ ! -d "$S" ]; then rm -rf "$S"; tar xf linux-$V.tar.xz; fi
python3 "$REPO/hermes/integrate.py" "$S"
cd "$S"
export KBUILD_BUILD_USER=hermes KBUILD_BUILD_HOST=metalworks KBUILD_BUILD_VERSION="1-Hermes-1.0-Trident" KBUILD_BUILD_TIMESTAMP="2026-11-07"
cp "$REPO/hermes/config.driver-base" .config
scripts/kconfig/merge_config.sh -m .config "$REPO/hermes/config.fragment"
make -s olddefconfig
for want in CONFIG_HERMES=y CONFIG_DRM_PANIC=y CONFIG_DRM_SIMPLEDRM=y CONFIG_EFI_STUB=y CONFIG_PANIC_TIMEOUT=120 'CONFIG_DRM_PANIC_SCREEN="wsod"' CONFIG_FONT_TER16x32=y; do
  grep -qx "$want" .config || { echo "config check failed: $want" >&2; exit 1; }; done
[ "${1:-}" = config-only ] && { echo config ok; exit 0; }
make -j"$(nproc)" KDEB_PKGVERSION=1.0.0-1 KDEB_SOURCENAME=hermes bindeb-pkg
mv -f ../linux-image-*hermes*.deb ../linux-headers-*hermes*.deb "$OUT"/ 2>/dev/null || true
diff -ruN --exclude='*.o' "$W/pristine/linux-$V/arch/x86/entry/syscalls" arch/x86/entry/syscalls > "$OUT/hermes-integration.diff" || true
echo "HERMES KERNEL BUILT"; ls -la "$OUT"
