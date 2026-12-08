#!/bin/bash
# Assembles the bootable hybrid ISO: UEFI through Merloader, legacy BIOS through GRUB themed as Merloader.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; WORK=${MERCURY_WORK:-/work}; R=$WORK/rootfs; I=$WORK/iso; OUT=$WORK/out/iso; COMP=${MERCURY_COMP:-zstd}
rm -rf "$I"; mkdir -p "$I/live" "$I/boot/grub" "$OUT" "$WORK/esp"
ARCH=${MERCURY_ARCH:-amd64}
KVER=$(ls "$R/lib/modules" | grep -E "$([ "$ARCH" = arm64 ] && echo arm64 || echo hermes)" | sort -V | tail -1); K="$R/boot/vmlinuz-$KVER"; RD="$R/boot/initrd.img-$KVER"
echo "squashing ($COMP)..."; if [ "$COMP" = xz ]; then CO="-comp xz -Xbcj $([ "$ARCH" = arm64 ] && echo arm || echo x86)"; else CO="-comp zstd -Xcompression-level 6"; fi
SQ=$WORK/filesystem.squashfs
if [ -z "${MERCURY_REUSE_SQUASH:-}" ] || [ ! -f "$SQ" ]; then rm -f "$SQ"; mksquashfs "$R" "$SQ" -noappend -no-progress -b 1M $CO -wildcards -e 'proc/*' 'sys/*' 'dev/*' 'run/*' 'tmp/*' >/dev/null; fi
ln "$SQ" "$I/live/filesystem.squashfs"
cp "$K" "$I/live/vmlinuz"; cp "$RD" "$I/live/initrd.img"
if [ "$ARCH" = arm64 ]; then
  # ARM PCs boot UEFI only: GRUB for arm64 (made inside the arm64 system, so it runs under qemu-user) on a FAT image
  # that serves both as the CD boot image and as the USB stick's EFI partition.
  O="boot=live components splash quiet loglevel=0 fbcon=vc:2-6 systemd.show_status=false vt.global_cursor_default=0"
  cat > "$I/boot/grub/grub.cfg" <<G
set timeout=5
set default=0
menuentry "Mercury (Full OS)" { linux /live/vmlinuz $O; initrd /live/initrd.img; }
menuentry "Mercury (text only)" { linux /live/vmlinuz $O systemd.unit=multi-user.target; initrd /live/initrd.img; }
menuentry "Safe boot" { linux /live/vmlinuz $O nomodeset; initrd /live/initrd.img; }
G
  printf 'search --no-floppy --file /live/filesystem.squashfs --set=root\nset prefix=($root)/boot/grub\nconfigfile /boot/grub/grub.cfg\n' > "$R/tmp/early.cfg"
  chroot "$R" grub-mkstandalone --format=arm64-efi --output=/tmp/bootaa64.efi --install-modules="linux normal iso9660 search configfile all_video gfxterm part_gpt part_msdos fat" --modules="linux normal iso9660 search part_gpt fat" --locales="" --fonts="" --themes="" "boot/grub/grub.cfg=/tmp/early.cfg"
  E=$I/boot/grub/efi.img; rm -f "$E"; truncate -s 16M "$E"; mkfs.vfat -n MERCURY-EFI "$E" >/dev/null; mmd -i "$E" ::/EFI ::/EFI/BOOT; mcopy -i "$E" "$R/tmp/bootaa64.efi" ::/EFI/BOOT/BOOTAA64.EFI; rm -f "$R/tmp/bootaa64.efi" "$R/tmp/early.cfg"
  ISO=$OUT/mercury-1-trident-arm64.iso
  xorriso -as mkisofs -iso-level 3 -full-iso9660-filenames -joliet -joliet-long -rational-rock -volid MERCURY_1 -appid 'Mercury 1 Trident (ARM)' -publisher 'Metalworks' \
    -e boot/grub/efi.img -no-emul-boot -append_partition 2 0xef "$E" -appended_part_as_gpt -o "$ISO" "$I" 2>&1 | tail -2
  ISZ=$(stat -c%s "$ISO"); echo "ISO size: $ISZ bytes"; [ "$ISZ" -le $((3900*1000*1000)) ] || { echo "ERROR: the ARM ISO won't fit on a 4 GB USB stick" >&2; exit 1; }
  ( cd "$OUT" && sha256sum mercury-1-trident-arm64.iso > mercury-1-trident-arm64.iso.sha256 ); cp "$ISO" "$ISO.sha256" "$REPO/out/" 2>/dev/null || true; echo ISO_OK; exit 0
fi
# ESP: Merloader, its drivers, Hermes, and the entries for booting from this medium.
E=$WORK/esp/efiboot.img; SZ=$(( ( $(stat -c%s "$K") + $(stat -c%s "$RD") + 16*1048576 ) / 1048576 )); rm -f "$E"; truncate -s "${SZ}M" "$E"; mkfs.vfat -n MERCURY-EFI "$E" >/dev/null
cat > "$WORK/esp/merloader.conf" <<CONF
timeout=5
default=0
[entry]
title=Mercury (Full OS)
desc=The default Mercury Experience, complete with a GUI
mode=full
options=boot=live noprompt components splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=full
[entry]
title=Mercury (text only)
desc=Literally just the Full OS, minus the GUI and (some) apps
mode=text
options=boot=live noprompt components quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=text systemd.unit=multi-user.target
[entry]
title=Mercury Setup
desc=Installs Mercury on this drive (started from another operating system)
mode=setup
hidden=1
options=boot=live noprompt components toram splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=full mercury.setup=1
[entry]
title=Recovery
desc=Repair Mercury without losing your files
mode=recovery
hidden=1
options=boot=live noprompt components quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=recovery systemd.unit=mercury-recovery.target
[entry]
title=Safe boot
desc=Mercury with the basic display driver and no extras
mode=safe
hidden=1
options=boot=live noprompt components splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=safe nomodeset
CONF
M="mmd -i $E"; C="mcopy -i $E"; $M ::/EFI ::/EFI/BOOT ::/EFI/mercury ::/EFI/mercury/drivers
$C "$R/usr/lib/mercury/boot/merloader.efi" ::/EFI/BOOT/BOOTX64.EFI; $C "$R/usr/lib/mercury/boot/merloader.efi" ::/EFI/mercury/merloader.efi; $C "$K" ::/EFI/mercury/vmlinuz; $C "$RD" ::/EFI/mercury/initrd.img; $C "$WORK/esp/merloader.conf" ::/EFI/mercury/merloader.conf
for d in "$R"/usr/lib/mercury/boot/drivers/*.efi; do $C "$d" ::/EFI/mercury/drivers/; done
# Legacy BIOS: GRUB can't do mouse input or fades, so that part of the design is UEFI-only.
mkdir -p "$I/boot/grub/themes"; cp -r "$R/usr/lib/mercury/boot/grub-theme" "$I/boot/grub/themes/merloader"
FONT="$I/boot/grub/font.pf2"; grub-mkfont -s 24 -o "$FONT" /usr/share/fonts/truetype/noto/NotoSans-Regular.ttf 2>/dev/null || true
cat > "$I/boot/grub/grub.cfg" <<'G'
insmod all_video
insmod gfxterm
insmod png
insmod font
loadfont /boot/grub/font.pf2
set gfxmode=auto
terminal_output gfxterm
set theme=/boot/grub/themes/merloader/theme.txt
set timeout=5
set default=0
menuentry "Mercury (Full OS)" { linux /live/vmlinuz boot=live components splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=full; initrd /live/initrd.img; }
menuentry "Mercury (text only)" { linux /live/vmlinuz boot=live components quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=text systemd.unit=multi-user.target; initrd /live/initrd.img; }
menuentry "Recovery" { linux /live/vmlinuz boot=live components quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=recovery systemd.unit=mercury-recovery.target; initrd /live/initrd.img; }
menuentry "Safe boot" { linux /live/vmlinuz boot=live components splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=safe nomodeset; initrd /live/initrd.img; }
G
printf 'search --no-floppy --file /live/filesystem.squashfs --set=root\nset prefix=($root)/boot/grub\nconfigfile /boot/grub/grub.cfg\n' > "$WORK/esp/early.cfg"
grub-mkstandalone --format=i386-pc --output="$WORK/esp/core.img" --install-modules="linux normal iso9660 biosdisk search configfile all_video gfxterm png font gfxmenu" --modules="linux normal iso9660 biosdisk search" --locales="" --fonts="" --themes="" "boot/grub/grub.cfg=$WORK/esp/early.cfg"
cat /usr/lib/grub/i386-pc/cdboot.img "$WORK/esp/core.img" > "$I/boot/grub/bios.img"
# CD-style UEFI boot. El Torito can only describe about 32 MB, far less than Hermes needs, so that path uses a small GRUB
# that reads the ISO directly. USB sticks and hard disks use the GPT partition instead, where Merloader runs.
grub-mkstandalone --format=x86_64-efi --output="$WORK/esp/bootx64.efi" --install-modules="linux normal iso9660 search configfile all_video gfxterm png font gfxmenu part_gpt" --modules="linux normal iso9660 search part_gpt" --locales="" --fonts="" --themes="" "boot/grub/grub.cfg=$WORK/esp/early.cfg"
CD=$I/boot/grub/efi-cd.img; rm -f "$CD"; truncate -s 16M "$CD"; mkfs.vfat -n MERCURY-CD "$CD" >/dev/null; mmd -i "$CD" ::/EFI ::/EFI/BOOT; mcopy -i "$CD" "$WORK/esp/bootx64.efi" ::/EFI/BOOT/BOOTX64.EFI
# Setup tools for opening the ISO from a running Windows or Linux: see tools/setup-media.
[ -d "$WORK/out/setup" ] && cp -r "$WORK"/out/setup/. "$I/" || true
xorriso -as mkisofs -iso-level 3 -full-iso9660-filenames -joliet -joliet-long -rational-rock -volid MERCURY_1 -appid 'Mercury 1 Trident' -publisher 'Metalworks' \
  -eltorito-boot boot/grub/bios.img -no-emul-boot -boot-load-size 4 -boot-info-table --eltorito-catalog boot/grub/boot.cat --grub2-boot-info --grub2-mbr /usr/lib/grub/i386-pc/boot_hybrid.img \
  -eltorito-alt-boot -e boot/grub/efi-cd.img -no-emul-boot \
  -append_partition 2 0xef "$E" -appended_part_as_gpt -o "$OUT/mercury-1-trident-amd64.iso" "$I" 2>&1 | tail -2
# It has to fit a real "4 GB" stick, which holds about 3.7 GiB. A bigger image is a build failure, not a surprise at the USB.
ISZ=$(stat -c%s "$OUT/mercury-1-trident-amd64.iso"); LIMIT=$((3900*1000*1000)); echo "ISO size: $ISZ bytes (limit $LIMIT)"; [ "$ISZ" -le "$LIMIT" ] || { echo "ERROR: the ISO won't fit on a 4 GB USB stick" >&2; exit 1; }
ls -la "$OUT"; sha256sum "$OUT/mercury-1-trident-amd64.iso" > "$OUT/mercury-1-trident-amd64.iso.sha256"; echo ISO_OK
( cd "$OUT" && sha256sum mercury-1-trident-amd64.iso > mercury-1-trident-amd64.iso.sha256 ); mkdir -p "$REPO/out" 2>/dev/null && cp "$OUT/mercury-1-trident-amd64.iso" "$OUT/mercury-1-trident-amd64.iso.sha256" "$REPO/out/" 2>/dev/null && echo "copied to $REPO/out" || true
