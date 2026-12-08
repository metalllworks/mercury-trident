# Mercury 1 "Trident" (Public Beta)

> **Public beta.** Mercury, Hermes, Merloader, Trident and every app are beta software: expect bugs, and keep backups of anything important.

An installable desktop operating system: the **Hermes** kernel, the **Merloader** boot loader, the **Mercury**
command language, and the **Trident** desktop with its **Aquatica** liquid-glass look.

| Part | What it is |
|---|---|
| Hermes | Linux 6.18.62 LTS built from kernel.org source with Hermes's own subsystems: the Mercury System Interface (syscall 600), six-tier process termination, kernel-enforced Godmode, `/proc/hermes`, the white crash screen with live countdown, Ctrl+R text-screen rotation, and the Hermes identity (`uname`, `/proc/version`). Driver coverage comes from Debian's 6.18 configuration; Debian's kernel itself is never shipped. |
| Merloader | UEFI boot loader (gnu-efi): 5-second countdown, keyboard and mouse, Recovery/Safe/Device-info keys, boot-failure counter, Ctrl+R rotation saved in firmware. Legacy BIOS boots through a themed GRUB. |
| Mercury | Plain-language command language (Herminical and Development dialects) with 1,711 commands: files, text, networking, hardware, storage, media and image conversions, git, unit conversions, a world clock, maths, and every desktop setting. Every terminal runs it; Linux commands go through `linux: <command>`. |
| Trident | Desktop shell (Python/GTK3 on X11 with KWin): two floating glass strips, start menu, notifications, 40+ apps. |
| Userland | Debian 13 "trixie" packages (`ID_LIKE=debian`), so `.deb` software such as Steam installs normally. |

## System requirements

| | Minimum | Recommended |
|---|---|---|
| Processor | Any 64-bit x86 (Pentium 4 with EM64T, e.g. Pentium 4 Extreme Edition 3.73 GHz, or newer) | AMD Ryzen 5 2600 or better |
| Memory | 1 GB | 16 GB DDR4 |
| Graphics | Anything that shows a picture through UEFI GOP or VESA | NVIDIA GeForce RTX 2060 6 GB or better |
| Storage | 30 GB recommended (Setup accepts 25.5 GB), any drive type: IDE, SATA, NVMe, USB, SD | SSD |

Setup, the text installer and the USB's first screen all stop on a PC below the minimum and say why.
32-bit-only processors (including the original Pentium 4 Extreme Edition, Gallatin) can't run Mercury.

Mercury picks a performance mode at sign-in (Settings > Personalization > Performance can override it):
- **Full**: dedicated graphics, 4+ threads, 8 GB+. Blur and every window effect.
- **Balanced**: integrated graphics or under 8 GB. Compositing stays on, so animations are smooth and tear-free. Blur and wobbly windows are off.
- **Lightweight**: under 3 GB, one core, or software-only graphics. No compositor, solid surfaces, no animations. Compressed swap in memory (zram) helps 1 GB machines.

## Games

`gaming check` shows what's ready: Vulkan, 32-bit support, Steam, Wine, Flathub, Heroic (Epic and GOG), Lutris, Bottles and GameMode. Steam's Proton runs most Windows games; the App Store installs the launchers. Games whose anti-cheat refuses Linux (Fortnite, Valorant, Rainbow Six Siege and others) can't run on Mercury or any other Linux-based system; protondb.com lists what works.

## Put it on a USB stick (4 GB or larger)

The ISO is `out/mercury-1-trident-amd64.iso` (about 2 GB). Writing it **erases the stick**.

* **Linux:** open the ISO and run `Install Mercury - Linux.deb` (or the `.flatpak`), or use any image writer.
  From a terminal: `sudo dd if=mercury-1-trident-amd64.iso of=/dev/sdX bs=4M status=progress conv=fsync`
  (check `/dev/sdX` with `lsblk` first: it must be the USB stick).
* **Windows:** open the ISO and run `Install Mercury - Windows.exe`. It lists USB drives only and asks you to
  type ERASE before writing.

Then boot the computer from the stick (usually F12, F11 or F8 at power-on). Turn **Secure Boot off** in the
firmware settings: Hermes and Merloader are not signed with Microsoft's key.

## First boot

Merloader shows three entries: **Mercury (Full OS)**, **Mercury (text only)** and **Hermes (kernel)**.
Keys: arrows/Enter or the mouse, `R` Recovery, `S` Safe boot, `I` device info, **Ctrl+R** rotate the screen.

From the USB you can **try Mercury** (a live session in memory; this computer's own drives are mounted
read-only, so nothing you do there changes them) or **install** it. The installer only ever writes to the drive
you pick, shows a full summary, and needs typed confirmation. It never changes your boot order without asking.

## Keys worth knowing

| Keys | What they do |
|---|---|
| Ctrl+R | Rotate the screen a quarter turn: in Merloader, on text screens (done by Hermes), on the login screen and on the desktop. The choice is remembered everywhere. Ctrl+Alt+R always works; Settings → Display can give Ctrl+R back to apps. |
| Mercury key (the key with the Windows logo) | Start menu, when tapped on its own |
| Mercury+Space | Search |
| Mercury+A | Mercury Assistant (offline AI) |
| Mercury+E / Mercury+T / Mercury+L / Mercury+D | Files / Terminal / Lock / Show desktop |
| Mercury+Tab, Ctrl+Up or F3 | Mission Control |
| Ctrl+Shift+Esc | Task Manager |
| Alt+Tab | Switch windows |
| Print | Screenshot |
| Ctrl+Shift+S | Snipping tool: drag a box (or click a window); it is copied and saved to Pictures/Screenshots |
| Ctrl+Print or Mercury+Alt+R | Start or stop screen recording |

## Build it yourself

Everything privileged runs inside a throwaway Debian VM (`build/builder-vm.sh`), so the host needs only QEMU.

```
bash build/builder-vm.sh start
bash build/builder-vm.sh ssh "bash /repo/build/00-deps.sh"
bash build/builder-vm.sh ssh "bash /repo/build/10-kernel.sh"        # Hermes (clean build)
bash build/builder-vm.sh ssh "bash /repo/build/20-merloader-drivers.sh"
bash build/builder-vm.sh ssh "bash /repo/build/30-rootfs.sh"        # Debian 13 userland
bash build/builder-vm.sh ssh "bash /repo/build/15-setup-media.sh"   # .exe / .deb / .flatpak installers for the ISO
bash build/builder-vm.sh ssh "bash /repo/build/40-overlay.sh"       # Mercury, Trident, Merloader, Hermes packages
bash build/builder-vm.sh ssh "bash /repo/build/50-iso.sh"           # the ISO
```

Tests: `tests/run-mercury-tests.sh` (Mercury language, privilege, safety), `tests/installer/test_guard.py`
(installer drive safety), `tests/trident/test_displays.py`, and the QEMU harness in `tests/qemu/`.
See `docs/TEST-REPORT.md` for what has and hasn't been tested.
