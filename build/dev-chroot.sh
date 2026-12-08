#!/bin/bash
# Unpacks the base rootfs for development and runs a command inside it with the repo available at /repo.
set -euo pipefail
R=/work/rootfs-dev
if [ ! -f "$R/.ready" ]; then rm -rf "$R"; mkdir -p "$R"; tar -xf /work/rootfs-base.tar -C "$R"; touch "$R/.ready"; fi
for m in proc sys dev; do mountpoint -q "$R/$m" || mount --rbind "/$m" "$R/$m"; done
mkdir -p "$R/repo" "$R/work"; mountpoint -q "$R/repo" || mount --bind /repo "$R/repo"; mountpoint -q "$R/work" || mount --bind /work "$R/work"
cp /etc/resolv.conf "$R/etc/resolv.conf" 2>/dev/null || true
exec chroot "$R" /usr/bin/env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/repo/mercury:/repo/trident MERCURY_ASSETS=/repo/assets/generated HOME=/root "$@"
