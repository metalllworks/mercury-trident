#!/bin/bash
# Builds Mercury for ARM: the arm64 system, a UEFI ISO for ARM PCs and the ARM Chromebook image.
# Runs on the x86 builder through qemu-user (registered here, from /work/qemu, without installing it system-wide).
#   sudo bash build/arm64.sh            everything
#   sudo bash build/arm64.sh iso        skip the Chromebook image
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; export MERCURY_ARCH=arm64 MERCURY_WORK=${MERCURY_WORK:-/work/arm64}; mkdir -p "$MERCURY_WORK"
Q=/work/qemu/usr/bin/qemu-aarch64-static
[ -x "$Q" ] || { echo "extract qemu-user-static to /work/qemu first (dpkg -x qemu-user-static_*.deb /work/qemu)" >&2; exit 1; }
mountpoint -q /proc/sys/fs/binfmt_misc || mount -t binfmt_misc binfmt_misc /proc/sys/fs/binfmt_misc
# F: the kernel keeps the interpreter open, so it works inside chroots that don't contain it.
[ -e /proc/sys/fs/binfmt_misc/qemu-aarch64 ] || printf '%s\n' ':qemu-aarch64:M::\x7fELF\x02\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x02\x00\xb7\x00:\xff\xff\xff\xff\xff\xff\xff\x00\xff\xff\xff\xff\xff\xff\xff\xff\xfe\xff\xff\xff:'"$Q:F" > /proc/sys/fs/binfmt_misc/register
/bin/true 2>/dev/null || { echo -1 > /proc/sys/fs/binfmt_misc/qemu-aarch64; echo "the arm64 binfmt entry matched x86 programs; removed it" >&2; exit 1; }   # never leave the builder unable to run its own programs
# Every package Debian publishes for arm64, so packages.sh can leave out what only exists for x86.
if [ ! -s "$MERCURY_WORK/avail.txt" ]; then
  for c in main contrib non-free non-free-firmware; do for d in trixie trixie-updates; do curl -fsSL "https://deb.debian.org/debian/dists/$d/$c/binary-arm64/Packages.xz" | xz -dc | sed -n 's/^Package: //p'; done; done | sort -u > "$MERCURY_WORK/avail.txt"
fi; echo "arm64 packages available: $(wc -l < "$MERCURY_WORK/avail.txt")"
bash "$REPO/build/30-rootfs.sh"
bash "$REPO/build/40-overlay.sh"
bash "$REPO/build/50-iso.sh"
[ "${1:-}" = iso ] || bash "$REPO/build/chromebook-arm.sh"
echo ARM_OK
