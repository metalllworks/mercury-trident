#!/usr/bin/env python3
"""Presses every button, switch, menu choice, sidebar row, tab, slider and number box of a Trident app 7 times, then abuses each one 7 ways
(spam clicks, junk and huge text, values far out of range) and finally squeezes, stretches and drags every window off screen. Reports every exception.
Usage (in a Trident session):  python3 click_all.py <module> [args...]     e.g.  click_all.py trident.apps.small notepad
Dialogs are answered with their first button (Cancel); file and colour pickers are cancelled.
Anything that would power off, sign out, run as root, delete files or start other apps is recorded, not run."""
import json, os, re, runpy, shutil, subprocess, sys, time, traceback
PRESSES = 7; LIMIT_S = float(os.environ.get("CLICK_LIMIT", 240)); MAX_WIDGETS = 600
BLOCK = re.compile(r"(^|[\s/;&|'\"])(pkexec|sudo|su|systemctl|reboot|poweroff|shutdown|halt|dm-tool|loginctl|pkill|kill|killall|xkill|rm|rmdir|mkfs\S*|wipefs|sgdisk|parted|dd|hostnamectl|timedatectl|localectl|useradd|userdel|usermod|passwd|chpasswd|mercury-install|text-install|setup-once|efibootmgr|flatpak|apt|apt-get|dpkg|xdg-open|gio|firefox|firefox-esr|mpv|trident-[a-z-]+|steam|wine|nmcli|bluetoothctl|rfkill|shred|mount|umount|cryptsetup|gsettings|dconf|kwin_x11|xfwm4|xrandr|dbus-send)(\s|$|['\"])")
blocked, errors = [], []
_Popen = subprocess.Popen
class SafePopen(_Popen):
    def __init__(self, args, *a, **kw):
        text = args if isinstance(args, str) else " ".join(map(str, args))
        if BLOCK.search(" " + text):
            blocked.append(text[:160]); args = "true" if kw.get("shell") else ["true"]
        super().__init__(args, *a, **kw)
subprocess.Popen = SafePopen
def _noop(name):
    def f(*a, **k): blocked.append(f"{name}{a!r}"[:160])
    return f
for mod, name in ((os, "remove"), (os, "unlink"), (os, "rmdir"), (os, "rename"), (os, "replace_dir"), (shutil, "rmtree"), (shutil, "move")):
    if hasattr(mod, name): setattr(mod, name, _noop(f"{mod.__name__}.{name}"))
os.system = lambda c: (blocked.append("os.system " + c[:150]), 0)[1]
_hook = sys.excepthook
def hook(t, v, tb):
    errors.append("".join(traceback.format_exception(t, v, tb))[-1500:]); _hook(t, v, tb)
sys.excepthook = hook

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
real_main = Gtk.main; Gtk.main_quit = lambda *a: None
from trident import aquatica as AQ
_dialog = AQ.dialog; answered = []
def auto_dialog(*a, **k):
    answered.append(a[1] if len(a) > 1 else k.get("title", "?"))
    def close():
        for w in Gtk.Window.list_toplevels():
            if w.get_visible() and w.get_modal() and w is not None:
                bs = [b for b in walk(w) if isinstance(b, Gtk.Button)]
                if bs: bs[0].clicked(); return False
        return True
    GLib.timeout_add(60, close); return _dialog(*a, **k)
AQ.dialog = auto_dialog
_run = Gtk.Dialog.run
def auto_run(self):
    answered.append(type(self).__name__); GLib.timeout_add(60, lambda: (self.response(Gtk.ResponseType.CANCEL), False)[1]); return _run(self)
Gtk.Dialog.run = auto_run
Gtk.Window.fullscreen = lambda self: None

def walk(w):
    yield w
    if isinstance(w, Gtk.Container):
        kids = []
        w.forall(kids.append)
        for c in kids: yield from walk(c)

def label_of(w):
    for c in walk(w):
        if isinstance(c, Gtk.Label) and c.get_text().strip(): return c.get_text().strip()[:40]
    t = w.get_tooltip_text() if hasattr(w, "get_tooltip_text") else None
    return (t or type(w).__name__)[:40]

def key(w):
    """Same control, even when the app rebuilt it: type, text, and where it sits."""
    chain, p = [], w.get_parent()
    while p is not None: chain.append(type(p).__name__); p = p.get_parent()
    top = w.get_toplevel(); title = top.get_title() if isinstance(top, Gtk.Window) else ""
    return (title, type(w).__name__, label_of(w), "/".join(chain))
def actions(w):
    """What pressing this widget means, or None. Navigators change what's on screen."""
    if not (w.get_mapped() and w.is_sensitive()): return None
    if isinstance(w, Gtk.Switch): return ("switch", lambda: w.set_active(not w.get_active()))
    if isinstance(w, Gtk.ComboBox) and w.get_model() is not None:
        n = w.get_model().iter_n_children(None)
        if n: return ("choice", lambda: w.set_active((w.get_active() + 1) % n))
    if isinstance(w, (Gtk.ColorButton, Gtk.FileChooserButton)): return None   # opens a native-style picker that is cancelled anyway
    if isinstance(w, Gtk.ListBoxRow) and w.get_parent() is not None and w.get_activatable():
        lb = w.get_parent(); return ("nav", lambda: (lb.select_row(w), w.activate(), lb.emit("row-activated", w)))
    if isinstance(w, Gtk.Notebook):
        return ("nav", lambda: w.set_current_page((w.get_current_page() + 1) % max(1, w.get_n_pages())))
    if isinstance(w, Gtk.Button) and not isinstance(w, Gtk.LinkButton): return ("button", w.clicked)
    if isinstance(w, Gtk.Entry) and not isinstance(w, Gtk.SpinButton): return ("entry", lambda: w.emit("activate"))
    if isinstance(w, (Gtk.Range, Gtk.SpinButton)):
        a = w.get_adjustment(); return ("slider", lambda: a.set_value(a.get_upper() if a.get_value() <= a.get_lower() else a.get_lower()))
    return None

JUNK = ("", "x" * 20000, "../../../../etc/passwd", "'; rm -rf ~ #", "\u202e\U0001f600 ثلاثة \t\n", "-99999999999999999999", "%s%n{0}$(id)")
def abuse(w, kind, fn):
    """Seven ways to misuse one control, the same kind of thing a person mashing keys or dragging too far does."""
    for i in range(7):
        if kind in ("button", "switch", "choice"):
            for _ in range(7): fn()   # seven presses inside one frame: a double, triple ... click storm
        elif kind == "entry": w.set_text(JUNK[i]); w.set_position(-1); w.emit("activate")
        elif kind == "slider":
            a = w.get_adjustment(); a.set_value((-1e12, 1e12, a.get_lower() - 1, a.get_upper() + 1, float("inf"), -float("inf"), 0)[i])
        else: fn()

def tester():
    t0 = time.monotonic(); done = set(); counts = {"widgets": 0, "presses": 0, "abuse": 0}; names = []; base = set(Gtk.Window.list_toplevels())
    state = {"cur": None, "left": 0}
    def scan():
        found = []
        for top in Gtk.Window.list_toplevels():
            if not top.get_visible(): continue
            for w in walk(top):
                if key(w) in done: continue
                a = actions(w)
                if a: found.append((w, a))
        return [f for f in found if f[1][0] != "nav"] or [f for f in found if f[1][0] == "nav"]
    def tick():
        if time.monotonic() - t0 > LIMIT_S or counts["widgets"] >= MAX_WIDGETS: return finish("time or widget limit reached")
        if state["left"] == 0:
            todo = scan()
            if not todo:
                for top in [t for t in Gtk.Window.list_toplevels() if t.get_visible() and t.get_window_type() == Gtk.WindowType.TOPLEVEL]:
                    try:
                        for f in (lambda: top.resize(1, 1), lambda: top.resize(10000, 10000), lambda: top.move(-5000, -5000), lambda: top.move(30000, 30000), lambda: top.move(0, 0), lambda: top.resize(800, 600), top.queue_draw): f(); counts["abuse"] += 1
                    except Exception: errors.append("window abuse\n" + traceback.format_exc()[-1400:])
                GLib.timeout_add(1500, lambda: finish("every control pressed and abused")); return False   # let redraws from the abuse run first
            w, (kind, fn) = todo[0]; done.add(key(w)); state["cur"] = (w, fn); state["kind"] = kind; state["left"] = PRESSES; counts["widgets"] += 1; names.append(f"{kind}:{label_of(w)}")
        w, fn = state["cur"]
        try:
            if w.get_mapped() or isinstance(w, (Gtk.ListBoxRow, Gtk.Notebook)): fn(); counts["presses"] += 1
        except Exception: errors.append(traceback.format_exc()[-1500:])
        state["left"] -= 1
        if state["left"] == 0 and w.get_mapped():
            try: abuse(w, state["kind"], fn); counts["abuse"] += 7
            except Exception: errors.append("abuse " + label_of(w) + "\n" + traceback.format_exc()[-1400:])
        for top in Gtk.Window.list_toplevels():   # windows a button opened: close them so the next press starts clean
            if top not in base and top.get_visible() and not top.get_modal() and top.get_window_type() == Gtk.WindowType.TOPLEVEL and state["left"] == 0:
                for w2 in walk(top):
                    if key(w2) not in done and actions(w2): done.add(key(w2)); counts["widgets"] += 1; names.append("in new window:" + label_of(w2))
                top.hide()
        return True
    def finish(why):
        print("CLICKALL " + json.dumps({"app": " ".join(sys.argv), "result": why, "seconds": round(time.monotonic() - t0, 1), **counts,
                                       "errors": errors, "dialogs": len(answered), "blocked": blocked[:40], "controls": names}), flush=True)
        os._exit(1 if errors else 0)
    GLib.timeout_add(25, tick); return False

def patched_main():
    GLib.timeout_add(1500, tester); real_main()
Gtk.main = patched_main
mod, sys.argv = sys.argv[1], [sys.argv[1]] + sys.argv[2:]
try: runpy.run_module(mod, run_name="__main__")
except SystemExit: pass
except Exception:
    errors.append(traceback.format_exc()[-1500:]); print("CLICKALL " + json.dumps({"app": mod, "result": "crashed at start", "errors": errors}), flush=True); os._exit(1)
