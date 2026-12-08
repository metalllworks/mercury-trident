#!/bin/bash
# Installs every build dependency on a Debian 13 machine (the builder VM or real hardware).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  build-essential bc bison flex libssl-dev libelf-dev libdw-dev dwarves libncurses-dev cpio kmod rsync zstd xz-utils debhelper-compat fakeroot \
  python3 python3-pil python3-numpy fonts-noto-core gnu-efi mmdebstrap debootstrap squashfs-tools xorriso mtools dosfstools \
  grub-efi-amd64-bin grub-pc-bin grub-common gdisk parted e2fsprogs curl ca-certificates git wget libfile-fcntllock-perl \
  linux-image-amd64 libc6-dev gcc-14 musl-tools >/dev/null
echo deps-ok
