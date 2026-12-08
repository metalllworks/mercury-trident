#!/bin/sh
# Prints a package list for one architecture. amd64 gets it unchanged; arm64 drops what only exists for x86 PCs
# (32-bit x86 libraries, Wine and DXVK, x86 microcode) and adds the generic ARM kernel, firmware and boot tools.
#   packages.sh ARCH LIST...
a=$1; shift
grep -vhE '^\s*(#|$)' "$@" | tr ' ' '\n' | grep -v '^$' | if [ "$a" = arm64 ]; then
  grep -vE ':i386$|^(wine|wine32|wine64|fonts-wine|dxvk.*|winetricks|libvkd3d1|intel-microcode|amd64-microcode|steam.*|grub-pc.*|grub-efi-amd64.*)$'
  printf '%s\n' linux-image-arm64 grub-efi-arm64-bin firmware-linux-free firmware-misc-nonfree firmware-atheros firmware-brcm80211 firmware-realtek firmware-qcom-soc cgpt vboot-kernel-utils u-boot-tools
else cat; fi | if [ "$a" = arm64 ] && [ -s "${MERCURY_AVAIL:-/work/arm64/avail.txt}" ]; then grep -Fxf "${MERCURY_AVAIL:-/work/arm64/avail.txt}"; else cat; fi
