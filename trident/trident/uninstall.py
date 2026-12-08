"""Uninstalling an app from its icon: finds out what installed it, shows exactly what will be removed, asks, then removes it the same way."""
import json, os, subprocess, threading
from trident.ui import *
from trident import aquatica as AQ
CORE = ("trident", "mercury", "hermes", "linux-image", "linux-headers", "systemd", "xserver-xorg-core", "kwin", "plasma", "libc6", "python3", "libgtk", "dbus", "polkit", "sudo", "grub", "shim", "mpv")   # mpv: Video Player and Music play through it
HOME = os.path.expanduser("~")

def plan(a):
    """(title, details, argv) for the app behind launcher a; argv is None when it can't be removed, and details says why."""
    p = a.get_filename() or ""; name = a.get_display_name()
    if "/flatpak/exports/share/applications/" in p:
        user = p.startswith(HOME); aid = os.path.basename(p)[:-len(".desktop")]
        return f"Uninstall {name}?", f"Removes the Flathub app {aid}" + ("." if user else " for everyone on this PC (asks for the administrator password)."), ["flatpak", "uninstall", "-y", "--noninteractive", "--user" if user else "--system", aid]
    if os.path.basename(p).startswith("mercury-") and p.startswith(HOME):   # AppImage, Windows, .mrc and archive apps Mercury set up
        try:
            with open(os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local/share"), "mercury/apps.json")) as f: known = name.lower() in json.load(f)
        except (OSError, ValueError): known = False
        if known: return f"Uninstall {name}?", "Removes the app and the files Mercury set up for it.", ["mercury", "-c", f"uninstall {name}"]
    r = subprocess.run(["dpkg-query", "-S", os.path.realpath(p)], capture_output=True, text=True) if p else None
    if not r or r.returncode: return f"{name} is built into Mercury", "It's part of the system, so it can't be uninstalled. You can unpin it or hide it instead.", None
    pkg = r.stdout.split(":")[0].strip()
    sim = subprocess.run(["apt-get", "-s", "remove", pkg], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    gone = [l.split()[1] for l in sim.stdout.splitlines() if l.startswith("Remv ")]
    if sim.returncode or not gone: return f"Couldn't uninstall {name}", (sim.stderr or sim.stdout).strip()[-600:] or "The package manager didn't say what it would remove.", None
    if "essential" in sim.stdout.lower() or any(g.startswith(CORE) for g in gone):
        return f"{name} is built into Mercury", f"Removing {pkg} would also remove parts of Mercury itself, so it can't be uninstalled here.", None
    more = [g for g in gone if g != pkg]
    return f"Uninstall {name}?", f"Removes the package {pkg}" + (f" and {len(more)} package(s) that need it: {', '.join(more[:12])}{'…' if len(more) > 12 else ''}" if more else "") + ". Asks for the administrator password.", ["pkexec", "/usr/bin/mercury", "-c", f"uninstall {pkg}"]

def builtin(a):
    """Fast (no package simulation), for menus: True for Mercury's own apps, which have no package or installer behind them."""
    p = a.get_filename() or ""
    if "/flatpak/exports/" in p or (os.path.basename(p).startswith("mercury-") and p.startswith(HOME)): return False
    return not p or subprocess.run(["dpkg-query", "-S", os.path.realpath(p)], capture_output=True).returncode != 0

def uninstall(a, parent=None, done=None):
    """Asks, removes, then reports. done() runs after a successful removal."""
    title, details, argv = plan(a)
    if argv is None: AQ.dialog(parent, title, details, (("OK", True),)); return
    if not AQ.dialog(parent, title, details, (("Cancel", False), ("Uninstall", True)), danger=True): return
    def go():
        r = subprocess.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        def fin():
            if r.returncode in (126, 127) and argv[0] == "pkexec" and not r.stderr.strip(): return False   # password prompt cancelled
            if r.returncode: AQ.dialog(parent, f"Couldn't uninstall {a.get_display_name()}", (r.stderr or r.stdout).strip()[-800:] or f"It stopped with code {r.returncode}.", (("OK", True),), icon="dialog-error")
            else:
                subprocess.run(["update-desktop-database", os.path.join(HOME, ".local/share/applications")], capture_output=True)
                if done: done()
            return False
        GLib.idle_add(fin)
    threading.Thread(target=go, daemon=True).start()
