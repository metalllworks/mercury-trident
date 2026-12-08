#!/bin/bash
# Builds the final system tree: base + Hermes + Merloader + Mercury + Trident. Output: $WORK/rootfs
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; WORK=${MERCURY_WORK:-/work}; R=$WORK/rootfs; KD=$WORK/out/kernel
ARCH=${MERCURY_ARCH:-amd64}; X86=$([ "$ARCH" = amd64 ] && echo 1 || true)   # arm64 skips the x86-only parts: Hermes, Merloader, Wine, x86 binaries
for d in proc sys dev/pts dev run; do umount -lq "$R/$d" 2>/dev/null || true; done
rm -rf "$R"; mkdir -p "$R"; tar -xf "$WORK/rootfs-base.tar" -C "$R"
cleanup() { for d in dev/pts dev sys proc; do umount -lq "$R/$d" 2>/dev/null || true; done; rm -f "$R/usr/sbin/policy-rc.d"; }
trap cleanup EXIT
mount --bind /proc "$R/proc"; mount --bind /sys "$R/sys"; mount --bind /dev "$R/dev"; mount -t devpts devpts "$R/dev/pts"; cp /etc/resolv.conf "$R/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$R/usr/sbin/policy-rc.d"; chmod +x "$R/usr/sbin/policy-rc.d"
C="chroot $R env DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8"
cp -a "$REPO/rootfs/overlay/." "$R/"
# Falling-pieces close effect (rootfs/kwin-effects/mercuryfall, built against the image's own libkwin by build/mercuryfall.sh)
# Quicksilver, Mercury's own browser (vendor/quicksilver), with Cinnabar built in. It is the default for every web link.
Q="$R/usr/lib/quicksilver"; rm -rf "$Q"; mkdir -p "$Q/cinnabar"
cp -r "$REPO/vendor/quicksilver/"{quicksilver.py,extensions.py,sync.py,updater.py,ext,style.css,ui,branding} "$Q/"; cp -r "$REPO/vendor/quicksilver/cinnabar/web" "$Q/cinnabar/"
chmod -R u=rwX,go=rX "$Q"   # some source files are owner-only; every user must be able to read the browser
printf '#!/bin/sh\nexec python3 /usr/lib/quicksilver/quicksilver.py "$@"\n' > "$R/usr/bin/quicksilver"; chmod 755 "$R/usr/bin/quicksilver"
sed "s#@BIN@#/usr/bin/quicksilver#g" "$Q/branding/quicksilver.desktop.in" > "$R/usr/share/applications/quicksilver.desktop"
rm -f "$R/usr/share/icons/hicolor/scalable/apps/quicksilver.svg"   # the bare chrome letters vanish on Mercury's panels; the tiled PNGs read everywhere
for s in 16 22 24 32 48 64 128 256 512; do install -Dm644 "$Q/branding/tile/quicksilver-$s.png" "$R/usr/share/icons/hicolor/${s}x${s}/apps/quicksilver.png"; done
# EyeCandy (videos) and EarCandy (music) are their own apps: a Quicksilver app window, no browser around them.
for s in 16 22 24 32 48 64 128 256 512; do install -Dm644 "$REPO/assets/finaledit/finaledit-$s.png" "$R/usr/share/icons/hicolor/${s}x${s}/apps/finaledit.png"; done
for n in earcandy eyecandy; do for s in 48 128 256; do install -d "$R/usr/share/icons/hicolor/${s}x${s}/apps"; python3 -c "import sys;from PIL import Image;Image.open(sys.argv[1]).resize((int(sys.argv[3]),)*2,Image.LANCZOS).save(sys.argv[2])" "$Q/cinnabar/web/assets/$n-512.png" "$R/usr/share/icons/hicolor/${s}x${s}/apps/$n.png" $s; done; done
printf '[Desktop Entry]\nType=Application\nName=EyeCandy\nComment=Watch and share videos\nExec=quicksilver --app EyeCandy quicksilver://cinnabar/eyecandy.html?app\nIcon=eyecandy\nTerminal=false\nCategories=AudioVideo;Video;Player;\n' > "$R/usr/share/applications/eyecandy.desktop"
printf '[Desktop Entry]\nType=Application\nName=EarCandy\nComment=Listen to and share music\nExec=quicksilver --app EarCandy quicksilver://cinnabar/earcandy.html?app\nIcon=earcandy\nTerminal=false\nCategories=AudioVideo;Audio;Player;\n' > "$R/usr/share/applications/earcandy.desktop"
for a in "docs Docs Documents x-office-document" "sheets Sheets Spreadsheets x-office-spreadsheet" "slides Slides Presentations x-office-presentation" "index Drive Your\ files\ in\ Cinnabar folder-remote"; do
  set -- $a; printf '[Desktop Entry]\nType=Application\nName=Cinnabar %s\nComment=%s, saved to your Cinnabar account\nExec=quicksilver quicksilver://cinnabar/%s.html\nIcon=%s\nTerminal=false\nCategories=Office;Mercury;\n' "$2" "$3" "$1" "$4" > "$R/usr/share/applications/cinnabar-$(echo $2 | tr A-Z a-z).desktop"; done
$C apt-get purge -y -qq firefox-esr >/dev/null 2>&1 || true   # Quicksilver replaces it
$C update-alternatives --install /usr/bin/x-www-browser x-www-browser /usr/bin/quicksilver 300 >/dev/null 2>&1 || true
$C update-alternatives --set x-www-browser /usr/bin/quicksilver >/dev/null 2>&1 || true
for fx in mercuryfall mercurylamp; do if [ -f "$REPO/rootfs/kwin-effects/$fx.so" ]; then install -Dm644 "$REPO/rootfs/kwin-effects/$fx.so" "$R/usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/effects/plugins/$fx.so"; fi; done
# Packages added after the base was built (KWin for Aquatica's blur and window effects, fastfetch, ...). No recommends: keeps the USB image small.
# base.list too: a package added there after the rootfs was made would otherwise never reach the image.
$C apt-get update -q >/dev/null; $C apt-get install -y -q --no-install-recommends -o Dpkg::Options::=--force-confold $(sh "$REPO/build/packages.sh" "$ARCH" "$REPO/rootfs/packages/base.list" "$REPO/rootfs/packages/extra.list") >/dev/null
# Mac apps: Darling (darlinghq.org), installed from its own release packages kept in vendor/darling.
# Its GUI packages need Ubuntu 24.04's FFmpeg 6 and libjpeg8: build/compat-libs.sh builds those from source into vendor/darling/compat.
if ls "$REPO"/vendor/darling/*.deb >/dev/null 2>&1; then mkdir -p "$R/tmp/darling"; cp "$REPO"/vendor/darling/*.deb "$REPO"/vendor/darling/compat/*.deb "$R/tmp/darling/"; $C sh -c 'apt-get install -y -q --no-install-recommends /tmp/darling/*.deb >/dev/null' || echo "warn: Darling did not install"; rm -rf "$R/tmp/darling"; fi
mkdir -p "$R/usr/share/mercury"; $C dpkg-query -W -f='${Package}\n' > "$R/usr/share/mercury/system-packages.txt"
python3 "$REPO/tools/gen_launchers.py" "$R"; python3 "$REPO/tools/gen_themes.py" "$REPO/assets/generated" "$R"
mkdir -p "$R/usr/share/mercury/assets" "$R/usr/lib/python3/dist-packages" "$R/usr/lib/mercury/boot/drivers" "$R/usr/share/doc/mercury"
cp "$REPO"/assets/generated/* "$R/usr/share/mercury/assets/"; for s in 16 24 32 48 64 128 256; do install -D -m644 "$REPO/assets/generated/mercury-$s.png" "$R/usr/share/icons/hicolor/${s}x${s}/apps/mercury.png"; done
cp -r "$REPO/mercury/mercury" "$REPO/trident/trident" "$R/usr/lib/python3/dist-packages/"; find "$R/usr/lib/python3/dist-packages/mercury" "$R/usr/lib/python3/dist-packages/trident" -name __pycache__ -prune -exec rm -rf {} +
cp "$REPO/installer/mercury_install.py" "$R/usr/lib/mercury/"
install -Dm644 "$REPO/LICENSE" "$R/usr/share/doc/mercury/LICENSE"; install -Dm644 "$REPO/THIRD-PARTY.md" "$R/usr/share/doc/mercury/THIRD-PARTY.md"
grep -q "^set minibar" "$R/etc/nanorc" || printf "\n# Mercury: no \"GNU nano\" title bar; a slim status line at the bottom instead\nset minibar\n" >> "$R/etc/nanorc"
# Mercury Assistant runs models with llama.cpp (not packaged by Debian): the official Vulkan build, pinned and checked.
if [ -n "$X86" ]; then
LV=b11869; LS=f0c6a2f38b124b5ac60d67b207797be77ef092dd3766016b70bf3a5e549c8bb6; LT=/work/llama-$LV.tar.gz
[ -s "$LT" ] && echo "$LS  $LT" | sha256sum -c --quiet || curl -fsSL -o "$LT" "https://github.com/ggml-org/llama.cpp/releases/download/$LV/llama-$LV-bin-ubuntu-vulkan-x64.tar.gz"
echo "$LS  $LT" | sha256sum -c --quiet || { echo "llama.cpp download doesn't match its checksum" >&2; exit 1; }
rm -rf "$R/usr/lib/mercury/llama"; mkdir -p "$R/usr/lib/mercury/llama"; tar -xzf "$LT" -C "$R/usr/lib/mercury/llama" --strip-components=1
# Mercury Assistant's voice: Piper (offline neural speech, MIT) and two English voices, pinned and checked. Nothing is sent anywhere.
fetch() { [ -s "$1" ] && echo "$2  $1" | sha256sum -c --quiet || curl -fsSL --retry 3 -o "$1" "$3"; echo "$2  $1" | sha256sum -c --quiet || { echo "$(basename "$1") doesn't match its checksum" >&2; exit 1; }; }
fetch /work/piper.tar.gz a50cb45f355b7af1f6d758c1b360717877ba0a398cc8cbe6d2a7a3a26e225992 https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz
rm -rf "$R/usr/lib/mercury/piper"; mkdir -p "$R/usr/lib/mercury/piper" "$R/usr/share/mercury/voices"; tar -xzf /work/piper.tar.gz -C "$R/usr/lib/mercury/piper" --strip-components=1
# Windows apps: Wine's .NET (Wine Mono) and web view (Wine Gecko), the exact versions Debian's Wine 10.0 asks for, so a new
# Windows environment never offers to download them. Wine finds them unpacked under /usr/share/wine.
WD=https://dl.winehq.org/wine; mkdir -p "$R/usr/share/wine/mono" "$R/usr/share/wine/gecko"
fetch /work/dl/wine-mono-9.4.0-x86.tar.xz fd772219aacf46b825fa891a647af4a9ddf8439320101c231918b2037bf13858 $WD/wine-mono/9.4.0/wine-mono-9.4.0-x86.tar.xz
fetch /work/dl/wine-gecko-2.47.4-x86_64.tar.xz fd88fc7e537d058d7a8abf0c1ebc90c574892a466de86706a26d254710a82814 $WD/wine-gecko/2.47.4/wine-gecko-2.47.4-x86_64.tar.xz
fetch /work/dl/wine-gecko-2.47.4-x86.tar.xz 2cfc8d5c948602e21eff8a78613e1826f2d033df9672cace87fed56e8310afb6 $WD/wine-gecko/2.47.4/wine-gecko-2.47.4-x86.tar.xz
[ -d "$R/usr/share/wine/mono/wine-mono-9.4.0" ] || tar -xJf /work/dl/wine-mono-9.4.0-x86.tar.xz -C "$R/usr/share/wine/mono"
for a in x86_64 x86; do [ -d "$R/usr/share/wine/gecko/wine-gecko-2.47.4-$a" ] || tar -xJf /work/dl/wine-gecko-2.47.4-$a.tar.xz -C "$R/usr/share/wine/gecko"; done
fi
VB=https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US
fetch "$R/usr/share/mercury/voices/amy.onnx" b3a6e47b57b8c7fbe6a0ce2518161a50f59a9cdd8a50835c02cb02bdd6206c18 $VB/amy/medium/en_US-amy-medium.onnx
fetch "$R/usr/share/mercury/voices/amy.onnx.json" 95a23eb4d42909d38df73bb9ac7f45f597dbfcde2d1bf9526fdeaf5466977d77 $VB/amy/medium/en_US-amy-medium.onnx.json
fetch "$R/usr/share/mercury/voices/ryan.onnx" abf4c274862564ed647ba0d2c47f8ee7c9b717d27bdad9219100eb310db4047a $VB/ryan/medium/en_US-ryan-medium.onnx
fetch "$R/usr/share/mercury/voices/ryan.onnx.json" 44034c056cb15681b2ad494307c7f3f2e4499d1253c700c711fa0a4607ffe78d $VB/ryan/medium/en_US-ryan-medium.onnx.json
$C python3 -m compileall -q /usr/lib/python3/dist-packages/mercury /usr/lib/python3/dist-packages/trident >/dev/null   # apps start without compiling on every launch
[ -z "$X86" ] || { make -C "$REPO/merloader" OUT="$WORK/mlb" >/dev/null; cp "$WORK/mlb/merloader.efi" "$R/usr/lib/mercury/boot/"; cp "$WORK"/out/efi-drivers/*.efi "$R/usr/lib/mercury/boot/drivers/"; }
[ -z "$X86" ] || gcc -static -O2 -o "$R/usr/lib/mercury/boot/hinit" "$REPO/hermes/hinit/hinit.c"; cp "$R/usr/lib/mercury/modprobe-all" "$R/usr/lib/mercury/boot/modprobe-all"
mkdir -p "$R/usr/share/fonts/opentype/mercury" "$R/etc/fonts/conf.d"; cp "$REPO"/assets/fonts/*.otf "$R/usr/share/fonts/opentype/mercury/" 2>/dev/null || true
cat > "$R/etc/fonts/conf.d/10-mercury-ui.conf" <<FC
<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig><alias binding="same"><family>Mercury Sans</family><prefer><family>Canva Sans</family></prefer></alias><alias binding="same"><family>Mercury UI</family><prefer><family>Mercury Sans</family><family>Noto Sans</family></prefer></alias></fontconfig>
FC
[ -d "$REPO/docs" ] && cp -r "$REPO"/docs/*.md "$R/usr/share/doc/mercury/" 2>/dev/null || true
# Branding. ID_LIKE stays debian so Debian packages, including Steam's, recognise this system.
cat > "$R/usr/lib/os-release" <<OS
PRETTY_NAME="Mercury 1 Trident (Public Beta 1.1)"
NAME="Mercury"
VERSION_ID="1"
VERSION="1 (Trident) Public Beta 1.1"
RELEASE_TYPE=beta
VERSION_CODENAME=trixie
ID=mercury
ID_LIKE=debian
HOME_URL="https://cinnabar-mw.github.io/"
OS
echo 'Mercury 1 Trident (Public Beta 1.1)  \n  \l' > "$R/etc/issue"; printf '\nWelcome to Mercury 1 Trident (Public Beta 1.1) on Hermes.\nType apps for the app menu, help for commands.\n\n' > "$R/etc/motd"; rm -f "$R/etc/update-motd.d/10-uname";
# Leftovers Mercury doesn't use (xfwm4's own settings, XTerm, picom) stay installed as fallbacks but out of menus
for d in xfce-wm-settings xfce-wmtweaks-settings xfce-workspaces-settings xterm uxterm debian-xterm debian-uxterm picom display-im7.q16 htop; do f="$R/usr/share/applications/$d.desktop"; [ -f "$f" ] && { grep -q '^NoDisplay=true' "$f" || printf 'NoDisplay=true\n' >> "$f"; }; done; echo mercury > "$R/etc/hostname"; printf '127.0.0.1 localhost\n127.0.1.1 mercury\n::1 localhost\n' > "$R/etc/hosts"
echo live > "$R/etc/mercury/state"; touch "$R/etc/mercury/live"; echo "Mercury 1 Home" > "$R/etc/mercury/edition"; echo 1.4 > "$R/etc/mercury/version"
sed -i 's/^# *en_US.UTF-8/en_US.UTF-8/' "$R/etc/locale.gen"; $C locale-gen >/dev/null; echo 'LANG=en_US.UTF-8' > "$R/etc/default/locale"
# Hermes is the kernel. Installed from the packages built from this repo's source.
if [ -n "$X86" ]; then $C dpkg --add-architecture i386 2>/dev/null || true
mkdir -p "$R/tmp/k"; cp "$KD"/*_amd64.deb "$R/tmp/k/"; $C sh -c 'dpkg -i /tmp/k/linux-image-*.deb /tmp/k/linux-headers-*.deb' >/dev/null; rm -rf "$R/tmp/k"; fi   # arm64: Debian's linux-image-arm64 from the package list
$C apt-get update -qq; $C apt-get install -y -qq --no-install-recommends lxpolkit ufw systemd-timesyncd dbus-user-session libpam-systemd rtkit x11-utils xkbset >/dev/null 2>&1 || $C apt-get install -y -qq --no-install-recommends lxpolkit ufw systemd-timesyncd dbus-user-session libpam-systemd rtkit x11-utils >/dev/null
# Firewall on from the first boot: nothing from the network gets in unless the user opens it (Settings > Security). Outgoing is untouched.
$C sh -c 'sed -i "s/^ENABLED=.*/ENABLED=yes/" /etc/ufw/ufw.conf; sed -i "s/^DEFAULT_INPUT_POLICY=.*/DEFAULT_INPUT_POLICY=\"DROP\"/" /etc/default/ufw; systemctl enable ufw >/dev/null 2>&1 || true'
# The setup user. finish-firstboot removes its rights.
$C sh -c 'id oobe >/dev/null 2>&1 || useradd -r -m -d /var/lib/oobe -s /bin/bash -c "Mercury Setup" oobe; usermod -aG audio,video,netdev,plugdev,render,input oobe; passwd -d oobe >/dev/null'
$C sh -c 'groupadd -rf nopasswdlogin; usermod -aG nopasswdlogin oobe'
install -Dm644 "$R/etc/lightdm/lightdm.conf.d/50-oobe.conf" "$R/usr/share/mercury/firstboot/50-oobe.conf"; install -Dm440 "$R/etc/sudoers.d/mercury-oobe" "$R/usr/share/mercury/firstboot/mercury-oobe"   # Erase All Content and Settings puts these back
chmod 440 "$R"/etc/sudoers.d/*; chown -R root:root "$R/etc/sudoers.d" "$R/usr/lib/mercury" "$R/etc/mercury"; chmod 755 "$R"/usr/lib/mercury/* 2>/dev/null || true; chmod 644 "$R/usr/lib/mercury/mercury_install.py"
$C visudo -c >/dev/null
# Live-session helpers: the setup user may use the network and read the disks during setup.
cat > "$R/etc/polkit-1/rules.d/50-mercury-setup.rules" <<PK
polkit.addRule(function(action, subject) {
  if (subject.user == "oobe" && (action.id.indexOf("org.freedesktop.NetworkManager.") == 0 || action.id.indexOf("org.freedesktop.udisks2.") == 0 || action.id.indexOf("org.freedesktop.login1.") == 0)) return polkit.Result.YES;
  if (subject.user == "lightdm" && action.id.indexOf("org.freedesktop.NetworkManager.") == 0) return polkit.Result.YES;
});
PK
$C sh -c 'systemctl --global enable mercury-update-check.timer 2>/dev/null; systemctl set-default graphical.target; systemctl enable mercury-edu-lock.timer mercury-usbmux-bridge.socket lightdm NetworkManager bluetooth merloader-boot-ok mercury-crash-report mercury-live-readonly mercury-testhook mercury-text-setup systemd-timesyncd systemd-pstore gpm mercury-excursion 2>/dev/null; systemctl mask systemd-networkd-wait-online 2>/dev/null; rm -f /etc/systemd/system/sysinit.target.wants/mercury-drivelock.service; true'
printf '[Autoload]\nqemu_fw_cfg\n' >/dev/null; echo qemu_fw_cfg > "$R/etc/modules-load.d/mercury-test.conf"
$C plymouth-set-default-theme trident >/dev/null 2>&1 || true
$C update-mime-database /usr/share/mime >/dev/null; $C update-desktop-database /usr/share/applications >/dev/null 2>&1 || true; $C gtk-update-icon-cache -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
$C flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo 2>/dev/null || echo "note: flathub remote will be added on first run"
$C apt-get purge -y -q chromium chromium-common chromium-sandbox >/dev/null 2>&1 || true   # one browser: Quicksilver
printf 'export FLATPAK_ENABLE_SDK_EXT=*\n' > /dev/null
KVER=$(ls "$R/lib/modules" | grep -E "$([ -n "$X86" ] && echo hermes || echo arm64)" | sort -V | tail -1); echo "Kernel version: $KVER"
$C update-initramfs -c -k "$KVER" >/dev/null 2>&1 || $C update-initramfs -u -k "$KVER" >/dev/null
# Hard checks: refuse to produce an OS that doesn't match its stated contents.
[ -z "$X86" ] || FOREIGN=$($C dpkg-query -W -f='${Package} ${db:Status-Abbrev}\n' 'linux-image-*' | awk '$2 ~ /^ii/ && $1 !~ /hermes/{print $1}'); [ -z "$FOREIGN" ] || { echo "ERROR: a non-Hermes kernel is installed: $FOREIGN" >&2; exit 1; }
[ -f "$R/boot/vmlinuz-$KVER" ] && [ -f "$R/boot/initrd.img-$KVER" ] || { echo "ERROR: Hermes boot files are missing" >&2; exit 1; }
[ -z "$X86" ] || { $C lsinitramfs "/boot/initrd.img-$KVER" > "$WORK/initramfs.list"; grep -q 'hermes/hinit$' "$WORK/initramfs.list" || { echo "ERROR: hinit is not in the initramfs" >&2; exit 1; } }
$C apt-get clean
# Offline setup: every edition's extra packages wait in apt's cache, so "Setting up your apps" needs no internet (install-apps clears the cache after).
[ -z "$X86" ] || $C apt-get install -y -q --download-only --no-install-recommends $(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(" ".join(sorted({p for g in d.values() for l in g.values() for p in l})))' "$REPO/rootfs/overlay/usr/share/mercury/editions.json") >/dev/null || echo "WARN: offline app cache incomplete"
# ...and Mercury Assistant's smallest model, so it answers offline from the first boot.
mkdir -p "$R/usr/share/mercury/models"; M="$R/usr/share/mercury/models/qwen2.5-0.5b-instruct-q4_k_m.gguf"
[ -s "$M" ] || curl -fL --retry 3 -o "$M.part" https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/Qwen2.5-0.5B-Instruct-Q4_K_M.gguf && { [ -s "$M" ] || mv "$M.part" "$M"; } || echo "WARN: assistant model not bundled"
$C apt-get clean   # downloaded .debs (about 850 MB) have no use on the installed system
rm -f "$R/etc/machine-id" "$R/var/lib/dbus/machine-id"; touch "$R/etc/machine-id"; rm -rf "$R"/var/log/*.log "$R"/var/cache/apt/*.bin; rm -f "$R/etc/resolv.conf"; ln -sf /run/NetworkManager/resolv.conf "$R/etc/resolv.conf"
echo OVERLAY_OK; du -xsh "$R" | cut -f1
# Security: the overlay is copied from a checkout owned by whoever built it (uid 1000), and the first account made on an
# installed PC is uid 1000 too. Left alone, that account would own /etc and /usr and could replace any system file.
find "$R" -xdev \( -uid 1000 -o -gid 1000 \) -not -path "$R/home/*" -exec chown -h root:root {} +
