#!/bin/bash
# Builds the Hermes kernel for arm64 (cross-compiled) into .deb packages in $OUT. The driver base is Debian's own
# arm64 kernel configuration (it covers the ARM Chromebooks and generic UEFI ARM machines), with Hermes on top.
# Runs on Debian 13 as root. Usage: 10-kernel-arm64.sh DEBIAN_ARM64_CONFIG
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; BASECFG=$1; W=${MERCURY_WORK:-/work}/kernel; OUT=${MERCURY_WORK:-/work}/out/kernel-arm64
V=6.18.62; S="$W/linux-$V-arm64"; X=$W/xgcc; mkdir -p "$W" "$OUT"; cd "$W"
# Cross compiler, unpacked under /work (the builder's root disk has no room for it).
if [ ! -x "$X/usr/bin/aarch64-linux-gnu-gcc-14" ]; then
  mkdir -p "$X/debs"; (cd "$X/debs" && apt-get download -q gcc-14-aarch64-linux-gnu cpp-14-aarch64-linux-gnu binutils-aarch64-linux-gnu libgcc-14-dev-arm64-cross gcc-14-aarch64-linux-gnu-base 2>&1 | tail -1)
  for d in "$X"/debs/*.deb; do dpkg -x "$d" "$X"; done
fi
export PATH="$X/usr/bin:$PATH" LD_LIBRARY_PATH="$X/usr/lib/x86_64-linux-gnu"; aarch64-linux-gnu-gcc-14 --version | head -1
[ -f linux-$V.tar.xz ] || curl -fsSLO https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$V.tar.xz
if [ "${2:-}" = fresh ] || [ ! -d "$S" ]; then rm -rf "$S" "linux-$V"; tar xf linux-$V.tar.xz; mv "linux-$V" "$S"; fi
python3 "$REPO/hermes/integrate.py" "$S"
cd "$S"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC="aarch64-linux-gnu-gcc-14 -B$X/usr/aarch64-linux-gnu/bin/"
export KBUILD_BUILD_USER=hermes KBUILD_BUILD_HOST=metalworks KBUILD_BUILD_VERSION="1-Hermes-1.0-Trident" KBUILD_BUILD_TIMESTAMP="2026-11-07"
cp "$BASECFG" .config
# The x86 boot options (Merloader's EFI stub needs, framebuffer choices) carry over; x86-only symbols are ignored.
printf 'CONFIG_ANDROID_BINDER_IPC=y\nCONFIG_ANDROID_BINDERFS=y\nCONFIG_ANDROID_BINDER_DEVICES="binder,hwbinder,vndbinder"\n' > "$W/arm64-extra.fragment"   # Android apps (Waydroid)
scripts/kconfig/merge_config.sh -m .config "$REPO/hermes/config.fragment" "$W/arm64-extra.fragment"
make -s CC="$CC" olddefconfig
for want in CONFIG_HERMES=y CONFIG_DRM_PANIC=y CONFIG_EFI_STUB=y CONFIG_PANIC_TIMEOUT=120 'CONFIG_DRM_PANIC_SCREEN="wsod"' CONFIG_ANDROID_BINDER_IPC=y CONFIG_BTRFS_FS=m; do
  grep -qx "$want" .config || { echo "config check failed: $want" >&2; exit 1; }; done
[ "${2:-}" = config-only ] && { echo config ok; exit 0; }
make -j"$(nproc)" CC="$CC" DPKG_FLAGS=-d KDEB_PKGVERSION=1.0.0-1 KDEB_SOURCENAME=hermes bindeb-pkg
mv -f ../linux-image-*hermes*arm64*.deb ../linux-headers-*hermes*arm64*.deb "$OUT"/ 2>/dev/null || mv -f ../linux-image-*hermes*.deb ../linux-headers-*hermes*.deb "$OUT"/
echo "HERMES ARM64 KERNEL BUILT"; ls -la "$OUT"
