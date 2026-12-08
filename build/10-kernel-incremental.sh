#!/bin/bash
# Re-applies Hermes's changes to the existing tree and rebuilds only what changed. For development; 10-kernel.sh is the clean build.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; W=${MERCURY_WORK:-/work}/kernel; OUT=${MERCURY_WORK:-/work}/out/kernel; S=$W/linux-6.18.62
# integrate.py edits are idempotent against context, so restore the touched files from pristine sources first
[ -d "$W/pristine" ] || { mkdir "$W/pristine"; tar xf "$W/linux-6.18.62.tar.xz" -C "$W/pristine"; }
for f in kernel/panic.c drivers/gpu/drm/drm_panic.c kernel/sys.c fs/proc/version.c init/version-timestamp.c scripts/mkcompile_h drivers/video/fbdev/core/fbcon.c block/blk-core.c kernel/utsname_sysctl.c; do cp "$W/pristine/linux-6.18.62/$f" "$S/$f"; done
python3 "$REPO/hermes/integrate.py" "$S"
( cd "$S" && scripts/kconfig/merge_config.sh -m .config "$REPO/hermes/config.fragment" >/dev/null && make -s olddefconfig )   # pick up config.fragment changes
cd "$S"; export KBUILD_BUILD_USER=hermes KBUILD_BUILD_HOST=metalworks KBUILD_BUILD_VERSION="1-Hermes-1.0-Trident" KBUILD_BUILD_TIMESTAMP="2026-11-07"
make -j"$(nproc)" -s bzImage > "$W/make.log" 2>&1 || { grep -E "error|Error" "$W/make.log" | head -20; exit 1; }
cp arch/x86/boot/bzImage /repo/out/kernel/vmlinuz-test; echo bzImage ok
# `10-kernel-incremental.sh debs`: also rebuild the installable packages and the integration diff, reusing the built tree.
if [ "${1:-}" = debs ]; then
  make -j"$(nproc)" KDEB_PKGVERSION=1.0.0-1 KDEB_SOURCENAME=hermes bindeb-pkg >/dev/null 2>"$W/bindeb.err" || { tail -20 "$W/bindeb.err"; exit 1; }
  mkdir -p "$OUT"; rm -f "$OUT"/linux-image-*.deb "$OUT"/linux-headers-*.deb; mv -f ../linux-image-*hermes*.deb ../linux-headers-*hermes*.deb "$OUT"/
  ( cd "$W"; for f in kernel/panic.c drivers/gpu/drm/drm_panic.c kernel/sys.c fs/proc/version.c init/version-timestamp.c scripts/mkcompile_h drivers/video/fbdev/core/fbcon.c block/blk-core.c kernel/utsname_sysctl.c drivers/Kconfig drivers/Makefile include/linux/syscalls.h kernel/sys_ni.c include/linux/panic.h arch/x86/entry/syscalls/syscall_64.tbl; do
      diff -u "pristine/linux-6.18.62/$f" "linux-6.18.62/$f" --label "a/$f" --label "b/$f"; done
    diff -ruN pristine/linux-6.18.62/drivers/hermes linux-6.18.62/drivers/hermes ) > "$OUT/hermes-integration.diff" || true
  cp "$OUT/hermes-integration.diff" /repo/hermes/hermes-integration.diff 2>/dev/null || true
  echo "HERMES DEBS BUILT"; ls -la "$OUT"/*.deb
fi
