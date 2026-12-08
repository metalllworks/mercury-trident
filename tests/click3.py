#!/usr/bin/env python3
"""Opens one Trident app and presses every button, switch, list row, tab, dropdown and menu item three times.
Usage: click3.py <report.json> <module> [args...]. Run as the desktop user with DISPLAY set.
Confirmations answer Cancel, password prompts are not shown, and anything that would end the session,
restart the computer, kill a process or open another app is recorded instead of done."""
import faulthandler, json, os, runpy, subprocess, sys, time, traceback
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

REPORT, MOD, ARGS = sys.argv[1], sys.argv[2], sys.argv[3:]
faulthandler.dump_traceback_later(float(os.environ.get("CLICK3_SECONDS", "420")) + 90, exit=True)   # a hang prints where it is stuck
rep = {"app": MOD + (" " + " ".join(ARGS) if ARGS else ""), "actions": 0, "errors": [], "held": [], "pages": 0}
current = ["(start)"]


def hook(t, v, tb):
    rep["errors"].append({"while": current[0], "error": "".join(traceback.format_exception(t, v, tb))[-1500:]})
sys.excepthook = hook

BLOCK = ("rotate", "pkill", "kill", "systemctl", "reboot", "poweroff", "shutdown", "dm-tool", "loginctl", "xdg-open", "quicksilver", "pkexec", "sudo", "trident-", "finaledit", "metallitor", "mercury-windows-app", "orca", "factory-reset")
_Popen = subprocess.Popen


class Held:
    returncode, pid, stdout, stderr, stdin = 0, 0, None, None, None
    def wait(self, *a, **k): return 0
    def poll(self): return 0
    def communicate(self, *a, **k): return ("", "")
    def kill(self): pass
    terminate = kill


def blocked(cmd):
    a = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))
    first = (a.split() or [""])[0].rsplit("/", 1)[-1]
    if a.startswith(("systemctl is-", "systemctl --user is-", "systemctl show")): return False, a   # read-only
    return any(first.startswith(b) for b in BLOCK), a


def Popen(cmd, *a, **k):
    b, s = blocked(cmd)
    if b: rep["held"].append(s[:160]); return Held()
    return _Popen(cmd, *a, **k)
subprocess.Popen = Popen
_run = subprocess.run


def run(cmd, *a, **k):
    b, s = blocked(cmd)
    if b:
        rep["held"].append(s[:160]); return subprocess.CompletedProcess(cmd, 126, "", "")
    return _run(cmd, *a, **k)
subprocess.run = run
def execvp(f, a): rep["held"].append("switch to " + " ".join(map(str, a))[:120]); raise SystemExit(0)
os.execvp = os.execv = execvp
os.kill = lambda pid, sig: rep["held"].append(f"kill {pid} {sig}")

from trident import aquatica as AQ
from trident.apps import base


def dialog(parent, title, body="", buttons=(("Cancel", False), ("OK", True)), entry=None, **k):
    rep["held"].append("dialog: " + str(title)[:80])
    v = buttons[0][1] if buttons else None
    return (v, "") if entry is not None else v
AQ.dialog = dialog
base.launch = lambda cmd: (rep["held"].append("open " + str(cmd)[:120]), True)[1]
def root(cmd, parent=None, done=None, wait=True, input=None):
    rep["held"].append("admin: " + str(cmd)[:120])
    if done: GLib.idle_add(lambda: (done(subprocess.CompletedProcess(cmd, 126, "", "")), False)[1])
base.root = root
for name in ("launch", "root"):
    for m in list(sys.modules.values()):
        if m and getattr(m, "__name__", "").startswith("trident") and hasattr(m, name): setattr(m, name, getattr(base, name))
Gtk.Dialog.run = lambda self: (rep["held"].append("dialog window"), Gtk.ResponseType.CANCEL)[1]
Gtk.NativeDialog.run = lambda self: Gtk.ResponseType.CANCEL
Gtk.show_uri_on_window = lambda *a, **k: rep["held"].append("open link")
try:
    import psutil
    psutil.Process.kill = psutil.Process.terminate = psutil.Process.suspend = lambda self: rep["held"].append(f"end process {self.pid}")
except ImportError: pass


def menu_popup(self, *a, **k):
    """A popup menu: press each of its items three times instead of showing it."""
    for it in self.get_children():
        if isinstance(it, Gtk.MenuItem) and not isinstance(it, Gtk.SeparatorMenuItem) and it.is_sensitive() and not it.get_submenu():
            lbl = it.get_label() or "item"
            for _ in range(3): press(f"menu item: {lbl}", it.activate)
for fn in ("popup_at_pointer", "popup_at_widget", "popup_at_rect", "popup"): setattr(Gtk.Menu, fn, menu_popup)


def pump(sec=0.05):
    end = time.time() + sec
    while time.time() < end:
        while Gtk.events_pending(): Gtk.main_iteration_do(False)
        time.sleep(0.01)


def press(label, fn):
    current[0] = label; rep["actions"] += 1
    try: fn()
    except Exception: hook(*sys.exc_info())
    pump(0.08)


def label_of(w):
    for get in (getattr(w, "get_label", None), getattr(w, "get_tooltip_text", None)):
        try:
            t = get() if get else None
            if t: return str(t).replace("_", "")
        except TypeError: pass
    out = []
    def find(x):
        if isinstance(x, Gtk.Label) and x.get_text(): out.append(x.get_text())
        if isinstance(x, Gtk.Container) and not out: x.forall(find)
    if isinstance(w, Gtk.Container): w.forall(find)
    return out[0][:60] if out else type(w).__name__


def clickables():
    res = []
    def walk(w):
        if not w.get_mapped() or not w.is_sensitive(): return
        if isinstance(w, (Gtk.Button, Gtk.Switch, Gtk.ComboBox, Gtk.ListBoxRow, Gtk.FlowBoxChild, Gtk.Notebook, Gtk.MenuItem, Gtk.EventBox, Gtk.SpinButton, Gtk.Entry)): res.append(w)
        if isinstance(w, Gtk.Container) and not isinstance(w, (Gtk.ComboBox,)): w.forall(walk)
    for t in Gtk.Window.list_toplevels():
        if t.get_mapped() and isinstance(t, Gtk.Window): walk(t)
    return res


DONE, START = set(), [0.0]


def out_of_time(): return time.time() - START[0] > float(os.environ.get("CLICK3_SECONDS", "420"))


def explore(depth=0):
    """Clicks everything that just appeared (a page, a tab, a dialog) before moving on, so every page gets covered."""
    if depth > 6: return
    for w in [w for w in clickables() if id(w) not in DONE]:
        if out_of_time(): return
        DONE.add(id(w))
        if w.get_mapped() and w.is_sensitive():
            try: act(w, depth + 1)
            except Exception: hook(*sys.exc_info())


def act(w, depth=0):
    lbl = f"{type(w).__name__}: {label_of(w)}"
    if isinstance(w, (Gtk.ColorButton, Gtk.FileChooserButton, Gtk.FontButton)):
        for _ in range(3): press(lbl, lambda: None)
    elif isinstance(w, Gtk.Button):
        for _ in range(3): press(lbl, w.clicked)
    elif isinstance(w, Gtk.Switch):
        for _ in range(3): press(lbl, lambda: w.set_active(not w.get_active()))
    elif isinstance(w, Gtk.ComboBox):
        n = w.get_model().iter_n_children(None) if w.get_model() else 0
        for k in range(min(3, n)): press(f"{lbl} -> item {k + 1}", lambda k=k: w.set_active((w.get_active() + 1) % n))
    elif isinstance(w, Gtk.ListBoxRow):
        lb = w.get_parent()
        for _ in range(3): press(lbl, lambda: (lb.select_row(w) if lb.get_selection_mode() != Gtk.SelectionMode.NONE else None, w.emit("activate")))
        rep["pages"] += 1; explore(depth)
    elif isinstance(w, Gtk.FlowBoxChild):
        for _ in range(3): press(lbl, lambda: w.emit("activate"))
        explore(depth)
    elif isinstance(w, Gtk.Notebook):
        for k in range(w.get_n_pages()): press(f"tab {k + 1}", lambda k=k: w.set_current_page(k)); rep["pages"] += 1; explore(depth)
    elif isinstance(w, Gtk.MenuItem):
        if w.get_submenu(): menu_popup(w.get_submenu())
        else:
            for _ in range(3): press(lbl, w.activate)
    elif isinstance(w, Gtk.EventBox):
        if not (w.get_events() & Gdk.EventMask.BUTTON_PRESS_MASK): return
        for _ in range(3):
            def ev():
                e = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS); e.button.button = 1; e.button.window = w.get_window(); w.emit("button-press-event", e)
                r = Gdk.Event.new(Gdk.EventType.BUTTON_RELEASE); r.button.button = 1; r.button.window = w.get_window(); w.emit("button-release-event", r)
            press(lbl, ev)
    elif isinstance(w, Gtk.SpinButton):
        for _ in range(3): press(lbl, lambda: w.spin(Gtk.SpinType.STEP_FORWARD, 1))
    elif isinstance(w, Gtk.Entry):
        press(lbl, lambda: w.activate())


def right_clicks():
    for t in Gtk.Window.list_toplevels():
        if t.get_mapped() and t.get_window():
            for _ in range(3):
                def ev():
                    e = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS); e.button.button = 3; e.button.window = t.get_window(); t.emit("button-press-event", e)
                press(f"right-click {t.get_title()}", ev)


def drive():
    START[0] = start = time.time()
    pump(1.5)
    for _round in range(40):
        if not [w for w in clickables() if id(w) not in DONE] or out_of_time(): break
        explore()
    right_clicks()
    rep["windows_open_at_end"] = [t.get_title() for t in Gtk.Window.list_toplevels() if t.get_mapped() and isinstance(t, Gtk.Window)]
    rep["seconds"] = round(time.time() - start, 1)
    json.dump(rep, open(REPORT, "w"), indent=1); os._exit(0)


_main = Gtk.main
started = [False]
def main():
    if started[0]: return _main()
    started[0] = True; GLib.timeout_add(300, lambda: (drive(), False)[1]); _main()
Gtk.main = main
Gtk.main_quit = lambda *a: None   # closing a window must not end the test early
sys.argv = [MOD] + ARGS
try: runpy.run_module(MOD, run_name="__main__", alter_sys=True)
except SystemExit: pass
except Exception: hook(*sys.exc_info())
if not started[0]:
    rep["errors"].append({"while": "(start)", "error": "the app never opened a window"}); json.dump(rep, open(REPORT, "w"), indent=1)
