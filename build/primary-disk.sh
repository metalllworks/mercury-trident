#!/bin/bash
# Builds the "primary drive" for the safety test: a GPT disk holding a Windows-like system and personal files.
set -euo pipefail
P=/work/primary.img; rm -f "$P"; truncate -s 12G "$P"
sgdisk --zap-all "$P" >/dev/null; sgdisk -n 1:0:+300M -t 1:ef00 -c 1:"EFI system" -n 2:0:0 -t 2:0700 -c 2:"Windows" "$P" >/dev/null
# Filesystems are built as separate files and written in at the partition offsets, so this needs no partition scanning.
W=/work/primary; rm -rf "$W"; mkdir -p "$W/a" "$W/b"; S1=$(sgdisk -i 1 "$P" | awk '/First sector/{print $3}'); S2=$(sgdisk -i 2 "$P" | awk '/First sector/{print $3}'); E2=$(sgdisk -i 2 "$P" | awk '/Last sector/{print $3}')
truncate -s 300M "$W/p1"; mkfs.vfat -n SYSTEM "$W/p1" >/dev/null; truncate -s $(( (E2 - S2 + 1) * 512 )) "$W/p2"; mkfs.ext4 -qF -L WINDOWS "$W/p2"; mount -o loop "$W/p1" "$W/a"; mount -o loop "$W/p2" "$W/b"
mkdir -p "$W/a/EFI/Microsoft/Boot" "$W/a/EFI/BOOT" "$W/b/Windows/System32" "$W/b/Users/Ray/Documents"; echo "not really bootmgfw" > "$W/a/EFI/Microsoft/Boot/bootmgfw.efi"; echo "firmware fallback of the other OS" > "$W/a/EFI/BOOT/BOOTX64.EFI"; echo sys > "$W/b/Windows/System32/ntoskrnl.exe"; head -c 50M /dev/urandom > "$W/b/Users/Ray/Documents/thesis.dat"; echo "my precious files" > "$W/b/Users/Ray/Documents/notes.txt"
sync; umount "$W/a" "$W/b"; dd if="$W/p1" of="$P" bs=512 seek="$S1" conv=notrunc,sparse status=none; dd if="$W/p2" of="$P" bs=1M oflag=seek_bytes seek=$((S2 * 512)) conv=notrunc,sparse status=none; rm -rf "$W"; sgdisk -p "$P" | tail -3
cp --sparse=always "$P" /repo/out/primary.img; sync; echo PRIMARY_OK
