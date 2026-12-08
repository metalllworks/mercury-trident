#!/bin/bash
# Mercury Chromebook Setup. Run it on the Chromebook itself, in developer mode:
#   Ctrl+Alt+T, type  shell , press Enter, then:  sudo bash ~/Downloads/mercury-chromebook-setup.sh
# It checks the Chromebook, turns on booting from USB, makes the Mercury USB stick from the image in Downloads, and
# says exactly which keys to press. It works on Intel/AMD (x86) and ARM Chromebooks. It never touches the
# Chromebook's own drive.
set -u
B=$'\e[1m'; R=$'\e[31m'; G=$'\e[32m'; Y=$'\e[33m'; N=$'\e[0m'
say() { printf '%s\n' "$*"; }; ok() { say "${G}✓${N} $*"; }; warn() { say "${Y}!${N} $*"; }; bad() { say "${R}✗${N} $*"; }
ask() { local a; read -r -p "$1 " a; printf '%s' "$a"; }
[ "$(id -u)" = 0 ] || { say "Run it with sudo:  sudo bash $0"; exit 1; }
command -v crossystem >/dev/null || { bad "This isn't ChromeOS. On a normal PC, use the Mercury USB maker instead."; exit 1; }
ARCH=$(uname -m); case "$ARCH" in x86_64) KIND=x86 ;; aarch64|armv8l|armv7l) KIND=arm ;; *) KIND=unknown ;; esac
BOARD=$(sed -n 's/^CHROMEOS_RELEASE_BOARD=//p' /etc/lsb-release 2>/dev/null); FW=$(crossystem mainfw_type 2>/dev/null); HWID=$(crossystem hwid 2>/dev/null)
DL=/home/chronos/user/MyFiles/Downloads; [ -d "$DL" ] || DL=/home/chronos/user/Downloads
check() {
  say "${B}This Chromebook${N}"; say "  Model:     ${HWID:-unknown}"; say "  Board:     ${BOARD:-unknown}"; say "  Processor: $ARCH ($KIND)"
  [ "$FW" = developer ] && ok "Developer mode is on." || bad "Developer mode is off. Turn it on first (Esc+Refresh+Power, then Ctrl+D). This erases the Chromebook."
  [ "$(crossystem dev_boot_usb 2>/dev/null)" = 1 ] && ok "Booting from USB is on." || warn "Booting from USB is off. Option 2 turns it on."
  if [ "$KIND" = x86 ]; then
    [ "$(crossystem dev_boot_altfw 2>/dev/null)" = 1 ] && ok "The alternate bootloader (Ctrl+L) is on." || warn "The alternate bootloader (Ctrl+L) is off. Option 2 turns it on."
    say "  Mercury image: mercury-1-trident-amd64.iso"
  elif [ "$KIND" = arm ]; then
    [ "$(crossystem dev_boot_signed_only 2>/dev/null)" = 0 ] && ok "Developer-signed systems may boot." || warn "Only Google-signed systems may boot. Option 2 changes that."
    say "  Mercury image: mercury-1-chromebook-arm64.img"
  else bad "Mercury doesn't run on this processor."; fi
}
enable_boot() {
  crossystem dev_boot_usb=1 && ok "Booting from USB is on." || bad "Couldn't turn on USB booting."
  if [ "$KIND" = x86 ]; then crossystem dev_boot_altfw=1 2>/dev/null && ok "Ctrl+L boot menu is on." || warn "This model has no built-in Ctrl+L bootloader. Option 3 adds one."
  else crossystem dev_boot_signed_only=0 && ok "Developer-signed systems may boot."; fi
}
firmware() {
  [ "$KIND" = x86 ] || { say "ARM Chromebooks don't need this. Use Ctrl+U at the developer screen."; return; }
  say "Some Intel/AMD Chromebooks have no Ctrl+L bootloader. MrChromebox's firmware utility adds one (choose"
  say "\"Install/Update RW_LEGACY Firmware\"; it doesn't change anything ChromeOS needs and is the safe choice)."
  say "It's made by MrChromebox (mrchromebox.tech), not Mercury. It downloads from the internet."
  [ "$(ask 'Open it now? (yes/no)')" = yes ] || return
  cd /tmp && curl -fLO https://mrchromebox.tech/firmware-util.sh && bash firmware-util.sh
}
make_usb() {
  local want img dev sz yes
  [ "$KIND" = x86 ] && want='mercury-1-trident-amd64.iso' || want='mercury-1-chromebook-arm64.img'
  img=$(ls -t "$DL"/$want "$DL"/mercury*.iso "$DL"/mercury*.img 2>/dev/null | head -1)
  [ -n "$img" ] || { bad "No Mercury image in Downloads. Download $want first."; return; }
  case "$img" in *arm64*) [ "$KIND" = arm ] || { bad "That's the ARM image; this Chromebook needs $want."; return; } ;; *amd64*) [ "$KIND" = x86 ] || { bad "That's the x86 image; this Chromebook needs $want."; return; } ;; esac
  say "Image: $img ($(( $(stat -c%s "$img") / 1000000 )) MB)"
  if [ -f "$img.sha256" ]; then (cd "$(dirname "$img")" && sha256sum -c "$(basename "$img").sha256" >/dev/null) && ok "The download checks out." || { bad "The download is damaged. Download it again."; return; }; fi
  say "${B}USB sticks and SD cards plugged in:${N}"; local list=()
  for d in /sys/block/sd* /sys/block/mmcblk*; do
    [ -e "$d" ] || continue; n=${d##*/}; [ "$(cat "$d/removable" 2>/dev/null)" = 1 ] || [ "$(readlink -f "$d" | grep -c usb)" = 1 ] || continue
    [ "$(cat "$d/size")" -gt 0 ] || continue; case "$n" in mmcblk*boot*|mmcblk*rpmb) continue ;; esac
    root=$(rootdev -s -d 2>/dev/null); [ "/dev/$n" = "$root" ] && continue   # never the Chromebook's own drive
    sz=$(( $(cat "$d/size") * 512 / 1000000000 )); list+=("$n"); say "  ${#list[@]}) /dev/$n  ${sz} GB  $(cat "$d/device/model" 2>/dev/null)"
  done
  [ ${#list[@]} -gt 0 ] || { bad "Plug in a USB stick or SD card (4 GB or more) and try again."; return; }
  n=$(ask "Which one? (number)"); dev=${list[$((n-1))]:-}; [ -n "$dev" ] || { say "Nothing chosen."; return; }
  [ $(( $(cat /sys/block/$dev/size) * 512 )) -ge $(stat -c%s "$img") ] || { bad "That one is too small."; return; }
  yes=$(ask "${R}Everything on /dev/$dev will be erased.${N} Type ERASE to continue:"); [ "$yes" = ERASE ] || { say "Stopped. Nothing was written."; return; }
  umount /dev/${dev}* 2>/dev/null; dd if="$img" of=/dev/$dev bs=4M conv=fsync status=progress && sync && ok "The Mercury USB is ready." || bad "Writing failed."
  how
}
how() {
  say "${B}Starting Mercury${N}"
  if [ "$KIND" = x86 ]; then say "  1. Leave the USB plugged in and restart."; say "  2. At the white \"OS verification is off\" screen press Ctrl+L."; say "  3. Pick the USB stick in the menu (press Esc first if you see a list)."; say "  4. Mercury starts. Choose Install to put it on this Chromebook, or just try it."
  else say "  1. Leave the USB stick or SD card plugged in and restart."; say "  2. At the \"OS verification is off\" screen press Ctrl+U."; say "  3. Mercury starts and asks for your Wi-Fi and account. It runs from the stick; what you save stays on it."; fi
  say "  Ctrl+D at that screen goes back to ChromeOS whenever you like."
}
while :; do
  say ""; say "${B}Mercury Chromebook Setup${N}  ($KIND)"; say "  1) Check this Chromebook"; say "  2) Turn on booting from USB"; [ "$KIND" = x86 ] && say "  3) Add a boot menu (MrChromebox, only if Ctrl+L does nothing)"; say "  4) Make the Mercury USB"; say "  5) How to start Mercury"; say "  q) Quit"
  case "$(ask '>')" in 1) check ;; 2) enable_boot ;; 3) firmware ;; 4) make_usb ;; 5) how ;; q|Q) exit 0 ;; esac
done
