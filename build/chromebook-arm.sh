#!/bin/bash
# Makes the ARM Chromebook image from the arm64 system tree ($WORK/rootfs, built by build/arm64.sh).
# ARM Chromebooks boot through depthcharge, not UEFI: the kernel, initramfs and device trees go in one FIT image,
# signed with the public developer keys (vbutil_kernel) in a ChromeOS kernel partition, which a Chromebook in
# developer mode boots from USB or SD with Ctrl+U. The system itself is a zstd-compressed btrfs partition, so it
# fits a 4 GB stick and keeps saved files.
# Output: $WORK/out/mercury-1-chromebook-arm64.img (write it to a USB stick or SD card; see chromebook/README.txt)
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; WORK=${MERCURY_WORK:-/work/arm64}; R=$WORK/rootfs; T=$WORK/cros; OUT=$WORK/out; mkdir -p "$OUT"; rm -rf "$T"; mkdir -p "$T"
KVER=$(ls "$R/lib/modules" | grep arm64 | sort -V | tail -1); DTB="$R/usr/lib/linux-image-$KVER"
[ -d "$DTB" ] || { echo "no device trees for $KVER" >&2; exit 1; }
K=/usr/share/vboot/devkeys; for f in kernel.keyblock kernel_data_key.vbprivk; do [ -f "$K/$f" ] || { echo "vboot-kernel-utils (devkeys) missing on the build host" >&2; exit 1; }; done
# This copy of the system boots straight into first-time setup (accounts, Wi-Fi) instead of the PC installer.
rm -f "$R/etc/mercury/live"; echo firstboot > "$R/etc/mercury/state"; touch "$R/etc/mercury/chromebook"
grep -qx btrfs "$R/etc/initramfs-tools/modules" 2>/dev/null || echo btrfs >> "$R/etc/initramfs-tools/modules"
printf 'LABEL=MERCURY / btrfs defaults,compress=zstd:3,noatime 0 0\n' > "$R/etc/fstab"
for d in proc sys dev; do mount --bind /$d "$R/$d"; done; chroot "$R" update-initramfs -u -k "$KVER" >/dev/null; for d in dev sys proc; do umount -l "$R/$d"; done
# Kernel: depthcharge can't unpack gzip, so the Image goes in lz4.
if gzip -t "$R/boot/vmlinuz-$KVER" 2>/dev/null; then zcat "$R/boot/vmlinuz-$KVER" > "$T/Image"; else cp "$R/boot/vmlinuz-$KVER" "$T/Image"; fi
lz4 -q -9 -f "$T/Image" "$T/Image.lz4"
# Device trees of ARM Chromebooks (MediaTek, Qualcomm and Rockchip boards with ChromeOS firmware).
mapfile -t DT < <(cd "$DTB" && ls mediatek/mt81*{kukui,jacuzzi,krane,kakadu,kodama,corsola,steelix,asurada,cherry,elm,hana,oak}*.dtb qcom/sc7180-trogdor*.dtb qcom/sc7280-herobrine*.dtb rockchip/rk3399-gru*.dtb 2>/dev/null | sort -u)
[ ${#DT[@]} -gt 0 ] || { echo "no Chromebook device trees found in $DTB" >&2; exit 1; }
{ echo '/dts-v1/;'; echo '/ { description = "Mercury"; #address-cells = <1>; images {'
  echo "kernel-1 { data = /incbin/(\"$T/Image.lz4\"); type = \"kernel_noload\"; arch = \"arm64\"; os = \"linux\"; compression = \"lz4\"; load = <0>; entry = <0>; };"
  echo "ramdisk-1 { data = /incbin/(\"$R/boot/initrd.img-$KVER\"); type = \"ramdisk\"; arch = \"arm64\"; os = \"linux\"; compression = \"none\"; };"
  i=1; for d in "${DT[@]}"; do echo "fdt-$i { data = /incbin/(\"$DTB/$d\"); type = \"flat_dt\"; arch = \"arm64\"; compression = \"none\"; };"; i=$((i+1)); done
  echo '}; configurations {'; i=1; for d in "${DT[@]}"; do echo "conf-$i { kernel = \"kernel-1\"; ramdisk = \"ramdisk-1\"; fdt = \"fdt-$i\"; };"; i=$((i+1)); done; echo '}; };'; } > "$T/mercury.its"
mkimage -q -f "$T/mercury.its" "$T/mercury.itb"
echo "console=tty1 root=LABEL=MERCURY rootfstype=btrfs rootwait rw quiet splash loglevel=0 vt.global_cursor_default=0" > "$T/cmdline"
head -c 512 /dev/zero > "$T/bootloader"
vbutil_kernel --pack "$T/kern.bin" --version 1 --vmlinuz "$T/mercury.itb" --arch aarch64 --keyblock "$K/kernel.keyblock" --signprivate "$K/kernel_data_key.vbprivk" --config "$T/cmdline" --bootloader "$T/bootloader"
vbutil_kernel --verify "$T/kern.bin" >/dev/null
KS=$(( ($(stat -c%s "$T/kern.bin") / 1048576 + 8) )); [ $KS -lt 64 ] && KS=64
# System partition: compressed btrfs made straight from the tree.
mkfs.btrfs -q -f -L MERCURY --rootdir "$R" --compress zstd:9 --shrink "$T/root.img" 2>/dev/null || { truncate -s 6G "$T/root.img"; mkfs.btrfs -q -f -L MERCURY --rootdir "$R" --compress zstd:9 --shrink "$T/root.img"; }
RS=$(( $(stat -c%s "$T/root.img") / 1048576 + 1 ))
IMG=$OUT/mercury-1-chromebook-arm64.img; rm -f "$IMG"; truncate -s $((KS + RS + 4))M "$IMG"
cgpt create "$IMG"; cgpt add -i 1 -t kernel -b 2048 -s $((KS * 2048)) -l KERN-A -S 1 -T 5 -P 10 "$IMG"
cgpt add -i 2 -t data -b $((2048 + KS * 2048)) -s $((RS * 2048)) -l MERCURY "$IMG"; cgpt boot -p "$IMG" >/dev/null 2>&1 || true
dd if="$T/kern.bin" of="$IMG" bs=1M seek=1 conv=notrunc status=none
dd if="$T/root.img" of="$IMG" bs=1M seek=$((1 + KS)) conv=notrunc status=none
cgpt show "$IMG" | tail -6
SZ=$(stat -c%s "$IMG"); echo "image: $SZ bytes"; [ "$SZ" -le $((3900*1000*1000)) ] || { echo "ERROR: the Chromebook image won't fit on a 4 GB stick" >&2; exit 1; }
( cd "$OUT" && sha256sum mercury-1-chromebook-arm64.img > mercury-1-chromebook-arm64.img.sha256 ); cp "$IMG" "$IMG.sha256" "$REPO/out/" 2>/dev/null || true; echo CROS_OK
