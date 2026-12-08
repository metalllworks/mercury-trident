# Mercury 1 Trident: test report

Statuses: **PASS** (tested and worked), **PARTIAL** (works with a stated limit), **FAIL**, **NOT TESTED**.
All testing so far is in QEMU/KVM virtual machines (OVMF UEFI, emulated USB stick, virtio disks, software
OpenGL). Nothing below has been run on physical hardware by the developer; the owner's own run of an earlier ISO
reported Steam and Team Fortress 2 working.

## Boot

| Test | Status | Notes |
|---|---|---|
| Merloader UEFI boot from a USB stick image | PASS | countdown, arrow keys, mouse hover, fade and emblem |
| Merloader Ctrl+R rotation, all four turns | PASS | screenshots at 90° and 180°; survives a firmware restart (EFI variable `MerloaderRotate`) |
| Rotation passed to Hermes (`fbcon=rotate:N hermes.rotate=N`, splash dropped) | PASS (code) | kernel command line built by Merloader; text screens verified rotating through Hermes directly |
| Boot-failure counter selects Recovery after 3 failures | NOT TESTED in this round | |
| Legacy BIOS (GRUB) and CD-style boot | NOT TESTED | |
| Secure Boot | NOT SUPPORTED | Hermes and Merloader are unsigned; turn Secure Boot off |

## Hermes kernel

| Test | Status | Notes |
|---|---|---|
| Mercury System Interface (syscall 600) conformance | PASS | earlier round, root and normal user |
| White crash screen with live countdown | PASS | earlier round (simpledrm path) |
| Ctrl+R on text consoles (tty, text-only mode) | PASS | tty3 rotated 90° and 180° by Hermes; `/proc/hermes/rotation` reports it; the key never reaches the console |
| Hermes identity: `uname -s` at a terminal, `/proc/version`, fastfetch | PASS | "Hermes", "Hermes version 6.18.62-hermes1", "Kernel: Hermes 6.18.62-hermes1" |
| Programs and scripts still see Linux | PASS | `$(uname -s)` = Linux, Python `platform.system()` = Linux, `sysconfig.get_platform()` = linux-x86_64 (pip wheels keep working) |
| Kernel updates reach Merloader's EFI copy | PASS | new `zz-merloader` hooks; reinstalling the kernel package updated `\EFI\mercury\vmlinuz` and `initrd.img` |

## Desktop (Trident + Aquatica)

| Test | Status | Notes |
|---|---|---|
| Two floating glass strips, 40 px, white icons, no desktop numbers | PASS | |
| Strips grow with open apps (no scrolling) | PASS | icons shrink past half the screen width instead of scrolling |
| Aquatica glass: blur behind, darker tint, white outline, Aero shine | PASS | strips, start menu, tooltips, menus, Trident app windows, KWin titlebars |
| Glass slider, icon colour, accent colour in Settings; live restyle | PASS | |
| Fullscreen auto-hide and reveal at the top edge | PASS | Firefox F11 |
| Ctrl+R on the desktop and lock screen | PASS | shell and lock screen re-lay out; choice saved for every screen |
| Monitor arrangement by dragging | PARTIAL | logic unit-tested with a stand-in xrandr (3 tests); the VM can't show two monitors, so dragging two real screens is NOT TESTED |
| Wobbly windows, break-apart close, Magic Lamp | PARTIAL | the effects load and are enabled. KWin turns animations off under software rendering, so the VM run forced them on (`KWIN_EFFECTS_FORCE_ANIMATIONS=1`) |
| Falling-pieces close (Mercury's own KWin plugin, `rootfs/kwin-effects/mercuryfall`) | PASS (VM, forced animations) | watched frame by frame: pieces break off bottom-first, fall under gravity, pile on the bottom of the screen, fade over the last 40%. Smoothness on a real GPU: NOT TESTED |
| Login screen after an unclean shutdown | PASS (fixed) | a crash-report service ordering loop left a black screen; fixed and rechecked (no ordering cycle) |

## Mercury

| Test | Status | Notes |
|---|---|---|
| Unit tests (language, privilege, files, extreme commands, installer guard, new commands) | PASS | 91 Mercury tests (run unprivileged), plus perf 10 and displays 11 |
| 1,700+ commands | PASS (unit) | 1,711 registered; every name reaches its own command except two older names a plain-language phrase takes on purpose. Tool wrappers report a missing tool instead of failing |
| Terminal, cCommander, hCommander run Mercury Herminical; `linux:` runs Linux commands | PASS | |
| Eviscerate aimed at everything/root in any wording: warning + 5 typed confirmations, Godmode can't skip | PASS | unit tests cover 11 wordings, 4-of-5 refusal |
| Live USB: "everything" stays inside the live session | PASS (unit) | other drives untouched in the test; live ISO check below |
| `root` command: warning + 5 confirmations, then `sudo -i` | PASS (unit) | |

## Apps and software

| Test | Status | Notes |
|---|---|---|
| Steam from Valve's genuine .deb, first launch without prompts | PASS | Mercury installs `steam-libs-amd64` and `steam-libs-i386`; Steam reached its sign-in screen with a live QR code. Signing in needs the owner's account: NOT TESTED |
| Sober (Roblox) from Flathub: install and first open | PASS | opened to Sober's own terms screen; accepting those terms and Roblox login are the owner's: NOT TESTED |
| Chromium + Firefox: TikTok and veck.io at once | PASS | earlier round |
| Games: `gaming check`; Heroic, Lutris, Bottles, ProtonUp-Qt, Prism Launcher, RetroArch, GameMode, MangoHud in the App Store | PARTIAL | the check runs; the new store entries use real Flathub IDs, but installing each one: NOT TESTED. Games whose anti-cheat blocks Linux (Fortnite, Valorant) can't run |
| Device Manager (wider device list, per-category summary), Files icon view and thumbnails, App Store tiles | PASS (VM click test) | Device Manager 8 controls / 40 presses, 0 errors; Files 35 controls / 171 presses, 0 errors; App Store 0 errors. Full names checked by screenshot |
| New apps: Clock, Weather (live Open-Meteo data), Paint, Sticky Notes, Music, Snake | PASS (start + Weather data) | |
| "Apps crash on first launch" (owner's report) | NOT REPRODUCED | in the VM every app started first time. Fixes that may explain it: Python is now precompiled (no compile step on first launch from USB), apps no longer fail when started from an unreadable folder |
| Setup sign-in with Cinnabar (bundled Cinnabar page in a window) | PARTIAL (VM) | page loads; a wrong password gets the real server's "Wrong email or password." A successful sign-in was not tested (no test account; none was created on the live server). The screen after sign-in was checked by calling it directly |
| Settings slider "Hermes shell stopped 3 times" | PASS (VM) | deliberate restarts (exit 143) no longer count as crashes: 6 restarts, shell=1, no error screen |
| Time Machine (`mercury-timemachine`, Settings → Time Machine) | PASS (VM + host) | real backups: first 8.0 GB, second 36 MB (hard links), 8 s; restore moves replaced files to a safety folder; path escapes refused; pruning self-test passes. Hourly timer not observed firing |
| Revert last update, Erase All Content and Settings | NOT RUN | commands and buttons exist; not run, because both change the system (the reset deletes every account) |
| Installer on the drive in use by the live session | NOT RUN | in-use swap and partitions no longer block the drive and are released before wiping; drive safety tests pass (13). Not run on hardware |
| Boot: black gap before the desktop | PARTIAL (VM) | found the cause: LightDM quit Plymouth outright because it ran on VT 1, below LightDM's minimum of 7; now `minimum-vt=1` and the log shows "Quitting Plymouth; retaining splash". The session paints the wallpaper first. The VM still shows ~1.8 s of black, because its emulated GPU has no glamor and X can't copy the splash; not tested on real hardware |
| Liquid Glass pass: 1px rim only, no glass on glass, Reduce Transparency / High Contrast / Reduce Motion | PASS (VM screenshots) | all four CSS variants parse in GTK; High Contrast gives solid black with a white outline on windows and bars. No refraction shader (see the guide's weak-GPU fallback) |
| Excursion (compressed memory, zram + zstd, 2x RAM) | PASS (VM) | 2.9 GB VM held 4.5 GB of test data with no process killed. Measured 1.7x on random-letter data (a hard case); real ratios depend on what is in memory. Software can't place data in the CPU cache |
| Ctrl+Shift+S snipping tool | PASS (VM) | key press starts one selection (Keybinder can't fire on Shift+letter, so this key uses its own X grab); a 400x300 drag saved a 401x301 PNG to Pictures/Screenshots, the clipboard offers image/png, and the "Screenshot copied" notification shows |
| Mercury key (was Super/Windows) | PASS (VM) | tapped alone it opens the start menu; Mercury+E opens Files only (before, it also left the start menu open, holding the mouse). Renamed in the README, the search tooltip and the recording help |
| Quick Look (Space in Files) | PASS (VM screenshot) | image preview with name, type, size and Open |
| Night Shift | PASS (VM) | xrandr gamma 1.0:1.1:1.3 when on, 1.0:1.0:1.0 after "night shift off" during the scheduled hours (it now pauses until the schedule's end, like the Control Center tile); schedule logic self-test passes |
| Mission Control, hot corners | PASS (VM screenshots) | tiles top-aligned; covered windows show their icon when there is no compositor. Hot corners not exercised with a real mouse |
| Screen recording (Ctrl+Print, Mercury+Alt+R) | PASS (VM) | 5.03 s 1920x1080 H.264 file; the hotkey made a new file |
| Mercury test suite | PASS (VM, 91 tests) | the installed image lacked old time-zone names, dropping 34 "time in …" commands below 1700; tzdata-legacy is now installed with the overlay |
