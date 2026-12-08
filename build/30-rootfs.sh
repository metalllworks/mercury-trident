#!/bin/bash
# Builds Mercury's base userland from Debian 13 with mmdebstrap. Output: $WORK/rootfs-base.tar
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; WORK=${MERCURY_WORK:-/work}; export TMPDIR=$WORK/tmp; mkdir -p "$TMPDIR"
ARCH=${MERCURY_ARCH:-amd64}; PL=$(sh "$REPO/build/packages.sh" "$ARCH" "$REPO/rootfs/packages/base.list")
PK=$(echo "$PL" | tr '\n ' ',,' | sed 's/,,*/,/g; s/,$//')
[ -f "$WORK/rootfs-base.tar" ] && [ "${1:-}" != force ] && { echo "base exists"; exit 0; }
mmdebstrap --variant=minbase --architectures=$( [ "$ARCH" = arm64 ] && echo arm64 || echo amd64,i386 ) \
  --aptopt='APT::Install-Recommends "false"' --aptopt='Acquire::Retries "5"' \
  --dpkgopt='path-exclude=/usr/share/doc/*/changelog*' \
  --include="$PK" \
  --essential-hook='mkdir -p "$1/etc/apt/preferences.d"; printf "Package: linux-image-* linux-headers-amd64 linux-headers-*-amd64 linux-kbuild-*\nPin: origin deb.debian.org\nPin-Priority: -1\n" > "$1/etc/apt/preferences.d/99-hermes-is-the-kernel"' \
  trixie "$WORK/rootfs-base.partial.tar" \
  "deb https://deb.debian.org/debian trixie main contrib non-free non-free-firmware" \
  "deb https://deb.debian.org/debian trixie-updates main contrib non-free non-free-firmware" \
  "deb https://security.debian.org/debian-security trixie-security main contrib non-free non-free-firmware"
mv "$WORK/rootfs-base.partial.tar" "$WORK/rootfs-base.tar"; ls -la "$WORK/rootfs-base.tar"; echo ROOTFS_BASE_OK
