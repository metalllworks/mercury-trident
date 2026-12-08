"""Mission Control, hot corners, Night Shift and Quick Look for Trident. All plain X11 and GTK, so they work on every tier
(KWin or xfwm4, with or without a compositor)."""
import datetime, mimetypes, os, subprocess
from trident.ui import *
gi.require_version("Wnck", "3.0"); gi.require_version("GdkX11", "3.0")
from gi.repository import Wnck, GdkX11

def _esc_closes(w):
    w.connect("key-press-event", lambda _w, e: (w.destroy(), True)[1] if e.keyval in (Gdk.KEY_Escape, Gdk.KEY_space) else False)

# ---------------------------------------------------------------- Mission Control
class MissionControl(Gtk.Window):
    """Every open window as a tile (a live snapshot when it's on screen, its icon when minimised). Click one to go to it."""
    def __init__(self, screen, S=1.0):
        super().__init__(type=Gtk.WindowType.POPUP); self.set_app_paintable(True)
        vis = self.get_screen().get_rgba_visual()
        if vis: self.set_visual(vis)
        g = Gdk.Display.get_default().get_monitor_at_point(0, 0).get_geometry(); self.move(g.x, g.y); self.set_default_size(g.width, g.height)
        self.connect("draw", lambda _w, cr: (cr.set_source_rgba(.05, .06, .08, .72), cr.paint(), False)[2])
        wins = [w for w in screen.get_windows_stacked() if w.get_window_type() == Wnck.WindowType.NORMAL and not w.is_skip_tasklist()]
        fb = Gtk.FlowBox(); fb.set_selection_mode(Gtk.SelectionMode.NONE); fb.set_homogeneous(True); fb.set_max_children_per_line(4); fb.set_valign(Gtk.Align.START); fb.set_row_spacing(int(28 * S)); fb.set_column_spacing(int(28 * S))
        tw = int(min(360, g.width / 5) * S) if S < 1 else int(min(360, g.width / 5))
        comp = self.get_screen().is_composited(); rect = lambda w: w.get_geometry()
        def covered(i):   # without a compositor, the covered part of a window has no pixels to copy
            x, y, ww, hh = rect(wins[i])
            return any(not o.is_minimized() and (lambda X, Y, W, H: X < x + ww and x < X + W and Y < y + hh and y < Y + H)(*rect(o)) for o in wins[i + 1:])
        for i, w in reversed(list(enumerate(wins))):   # the most recently used window comes first
            b = Gtk.Button(); b.get_style_context().add_class("cc-tile"); b.set_valign(Gtk.Align.START); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8); b.add(v)
            pb = None
            if not w.is_minimized() and (comp or not covered(i)):
                try:
                    gw = GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(), w.get_xid()); pb = Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height())
                except (TypeError, GLib.Error): pb = None
            if pb: pb = pb.scale_simple(tw, max(1, int(pb.get_height() * tw / pb.get_width())), GdkPixbuf.InterpType.BILINEAR)
            if not pb:
                try: pb = Gtk.IconTheme.get_default().load_icon(w.get_class_instance_name() or "application-x-executable", 128, 0)
                except (GLib.Error, TypeError): pb = w.get_icon()
            img = Gtk.Image.new_from_pixbuf(pb); img.set_size_request(tw, int(tw * .6)); v.pack_start(img, True, True, 0)
            t = Gtk.Label(label=w.get_name()); t.set_ellipsize(Pango.EllipsizeMode.END); t.set_max_width_chars(36); v.pack_start(t, False, False, 0)
            b.connect("clicked", lambda _b, w=w: (w.activate(Gtk.get_current_event_time()), self.destroy())); fb.add(b)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20); box.set_margin_top(int(80 * S)); box.set_margin_start(int(80 * S)); box.set_margin_end(int(80 * S))
        h = Gtk.Label(); h.set_markup(f'<span size="x-large" weight="bold" foreground="#f5f5f7">Mission Control</span>  <span foreground="#c9ccd3">{len(wins)} window{"s" if len(wins) != 1 else ""}. Click one to go to it. Esc closes.</span>'); h.set_xalign(0); box.pack_start(h, False, False, 0)
        if not wins: e = Gtk.Label(); e.set_markup('<span foreground="#c9ccd3">No windows are open.</span>'); box.pack_start(e, False, False, 0)
        sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.add(fb); box.pack_start(sc, True, True, 0); self.add(box)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK); self.connect("button-press-event", lambda _w, e: (self.destroy(), True)[1] if e.window == self.get_window() else False)
        _esc_closes(self); self.show_all(); self.present(); GLib.timeout_add(60, self._grab)
    def _grab(self):   # a popup has no focus of its own: take the keyboard so Esc works
        seat = Gdk.Display.get_default().get_default_seat(); w = self.get_window()
        if w: seat.grab(w, Gdk.SeatCapabilities.KEYBOARD, False, None, None, None)
        return False

# ---------------------------------------------------------------- hot corners
CORNER_ACTIONS = {"none": "Nothing", "mission": "Mission Control", "desktop": "Show desktop", "launchpad": "Start menu", "center": "Control Center", "lock": "Lock screen", "spotlight": "Search"}
DEFAULT_CORNERS = {"tl": "mission", "tr": "none", "bl": "none", "br": "desktop"}
class HotCorners:
    """A 1-pixel target in each screen corner. Resting the pointer there for a moment runs that corner's action."""
    def __init__(self, actions, corners):
        self.actions = actions; self.wins = []; self.apply(corners)
    def apply(self, corners):
        for w in self.wins: w.destroy()
        self.wins = []; g = Gdk.Display.get_default().get_monitor_at_point(0, 0).get_geometry()
        for k, (x, y) in {"tl": (g.x, g.y), "tr": (g.x + g.width - 1, g.y), "bl": (g.x, g.y + g.height - 1), "br": (g.x + g.width - 1, g.y + g.height - 1)}.items():
            a = corners.get(k, "none")
            if a not in self.actions: continue
            w = Gtk.Window(type=Gtk.WindowType.POPUP); w.set_default_size(1, 1); w.move(x, y); w.set_app_paintable(True)
            vis = w.get_screen().get_rgba_visual()
            if vis: w.set_visual(vis)
            w.connect("draw", lambda _w, cr: (cr.set_source_rgba(0, 0, 0, 0), cr.set_operator(0), cr.paint(), False)[3])
            w.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK); w.timer = None
            def enter(w_, _e, a=a):
                w_.timer = GLib.timeout_add(220, lambda: (setattr(w_, "timer", None), self.actions[a](), False)[2])   # a short dwell: passing through a corner does nothing
            def leave(w_, _e):
                if w_.timer: GLib.source_remove(w_.timer); w_.timer = None
            w.connect("enter-notify-event", enter); w.connect("leave-notify-event", leave); w.show_all(); w.get_window().set_keep_above(True) if w.get_window() else None; self.wins.append(w)
    def raise_all(self):
        for w in self.wins:
            if w.get_window(): w.get_window().raise_()
        return True

# ---------------------------------------------------------------- Night Shift
NIGHT_DEFAULT = {"on": False, "scheduled": True, "from": "20:00", "to": "07:00", "warmth": 50}
def _hm(s):
    try: h, m = s.split(":"); return int(h) * 60 + int(m)
    except ValueError: return 0
def night_active(c, now=None):
    """True when Night Shift should warm the screen: turned on by hand, or inside the schedule (which may cross midnight)."""
    if c.get("on"): return True
    if not c.get("scheduled"): return False
    n = now or datetime.datetime.now()
    if c.get("paused") and n.isoformat(timespec="minutes") < c["paused"]: return False   # switched off by hand until this schedule ends
    t = n.hour * 60 + n.minute; a, b = _hm(c["from"]), _hm(c["to"])
    return (a <= t < b) if a < b else (t >= a or t < b)
def pause_until(c, now=None):
    """Switching Night Shift off during its scheduled hours: it stays off until the schedule's end time, like macOS."""
    n = now or datetime.datetime.now(); e = _hm(c.get("to", "07:00")); end = n.replace(hour=e // 60, minute=e % 60, second=0, microsecond=0)
    if end <= n: end += datetime.timedelta(days=1)
    return end.isoformat(timespec="minutes")
def gamma(warmth):
    w = max(0, min(100, warmth)) / 100; return (1.0, round(1 - .18 * w, 3), round(1 - .45 * w, 3))
class NightShift:
    """Warms the screen through each output's gamma ramp, fading over about a second instead of jumping."""
    def __init__(self): self.cur = 0.0; self.fade = None
    def outputs(self):
        try: o = subprocess.run(["xrandr", "--current"], capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.TimeoutExpired): return []
        return [l.split()[0] for l in o.splitlines() if " connected" in l]
    def set(self, target):
        if self.fade: GLib.source_remove(self.fade); self.fade = None
        outs = self.outputs(); start = self.cur; steps = [start + (target - start) * i / 8 for i in range(1, 9)]
        def step():
            if not steps: self.fade = None; return False
            self.cur = steps.pop(0); r, g, b = gamma(self.cur)
            for o in outs: subprocess.run(["xrandr", "--output", o, "--gamma", f"{r}:{g}:{b}"], capture_output=True)
            return True
        if abs(target - start) > .5: self.fade = GLib.timeout_add(120, step)
    def tick(self, c):
        t = float(c.get("warmth", 50)) if night_active(c) else 0.0
        if abs(t - self.cur) > .5 and not self.fade: self.set(t)
        return True

# ---------------------------------------------------------------- Quick Look
class QuickLook(Gtk.Window):
    """Space in Files: a large preview of the file, without opening an app. Space or Esc closes it."""
    def __init__(self, path, parent=None):
        super().__init__(title=os.path.basename(path)); self.set_default_size(980, 700); self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        if parent: self.set_transient_for(parent)
        try:
            from trident import aquatica as AQ; AQ.glass_window(self)
        except Exception: pass
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14); self.add(box)
        mt = mimetypes.guess_type(path)[0] or ""; body = None
        try: size = os.path.getsize(path)
        except OSError: size = 0
        if mt.startswith("image/"):
            try: body = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 940, 600, True))
            except GLib.Error: body = None
        elif mt == "application/pdf" and subprocess.run(["which", "pdftoppm"], capture_output=True).returncode == 0:
            png = os.path.join(GLib.get_tmp_dir(), f"ql-{os.getpid()}"); r = subprocess.run(["pdftoppm", "-png", "-r", "70", "-f", "1", "-l", "1", "-singlefile", path, png], capture_output=True)
            if r.returncode == 0 and os.path.exists(png + ".png"):
                body = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(png + ".png", 940, 600, True)); os.unlink(png + ".png")
        elif os.path.isfile(path) and (mt.startswith("text/") or mt in ("application/json", "application/xml", "application/x-sh") or not mt):
            try:
                with open(path, "rb") as f: raw = f.read(65536)
                if b"\0" not in raw:
                    tv = Gtk.TextView(); tv.set_editable(False); tv.set_monospace(True); tv.get_buffer().set_text(raw.decode("utf-8", "replace")); body = Gtk.ScrolledWindow(); body.add(tv)
            except OSError: pass
        if body is None:   # folders, media and anything else: a big icon and the facts
            gi_ = Gio.File.new_for_path(path).query_info("standard::icon", 0, None).get_icon() if os.path.exists(path) else None
            body = Gtk.Image.new_from_gicon(gi_, Gtk.IconSize.DIALOG) if gi_ else Gtk.Image(); body.set_pixel_size(160)
        box.pack_start(body, True, True, 0)
        info = Gtk.Label(xalign=0); info.set_markup(f"<b>{GLib.markup_escape_text(os.path.basename(path))}</b>   {GLib.markup_escape_text(mt or ('Folder' if os.path.isdir(path) else 'File'))}   {size / 1048576:.1f} MB" if size >= 1048576 else f"<b>{GLib.markup_escape_text(os.path.basename(path))}</b>   {GLib.markup_escape_text(mt or ('Folder' if os.path.isdir(path) else 'File'))}   {size} bytes")
        row = Gtk.Box(spacing=8); row.pack_start(info, True, True, 0); ob = Gtk.Button(label="Open"); ob.connect("clicked", lambda *_: (Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None), self.destroy())); row.pack_end(ob, False, False, 0); box.pack_start(row, False, False, 0)
        _esc_closes(self); self.show_all()

_grabs = []
def grab_key(key, mods, fn):
    """Global hotkey through a plain X key grab. Keybinder never fires for Shift+letter (it sees "S", not "s"), so those go here.
    mods: "ctrl", "shift", "alt", "super" joined by "+". Runs fn on key release, so apps it starts (like a snipping tool) can grab the keyboard."""
    import ctypes as C
    X = C.cdll.LoadLibrary("libX11.so.6"); X.XOpenDisplay.restype = C.c_void_p; X.XOpenDisplay.argtypes = [C.c_char_p]
    for f in ("XDefaultRootWindow", "XKeysymToKeycode", "XGrabKey", "XSync", "XPending", "XNextEvent", "XConnectionNumber"): getattr(X, f).argtypes = None
    X.XDefaultRootWindow.restype = C.c_ulong; X.XStringToKeysym.restype = C.c_ulong; X.XKeysymToKeycode.restype = C.c_ubyte
    d = X.XOpenDisplay(None)
    if not d: return False
    H = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p); failed = []
    def on_err(dd, ev, prev=[None]):
        if dd == d: failed.append(1); return 0
        return prev[0](dd, ev) if prev[0] else 0
    h = H(on_err); X.XSetErrorHandler.restype = C.c_void_p; X.XSetErrorHandler.argtypes = [H]
    prev = X.XSetErrorHandler(h); on_err.__defaults__[0][0] = H(prev) if prev else None
    m = sum({"shift": 1, "ctrl": 4, "alt": 8, "super": 64}[x] for x in mods.split("+"))
    kc = X.XKeysymToKeycode(C.c_void_p(d), C.c_ulong(X.XStringToKeysym(key.encode())))
    root = X.XDefaultRootWindow(C.c_void_p(d))
    for extra in (0, 2, 16, 18):   # with and without Caps Lock / Num Lock
        X.XGrabKey(C.c_void_p(d), C.c_int(kc), C.c_uint(m | extra), C.c_ulong(root), C.c_int(1), C.c_int(1), C.c_int(1))
    X.XSync(C.c_void_p(d), C.c_int(0))
    if failed or not kc: return False
    ev = C.create_string_buffer(192)
    def ready(*_):
        while X.XPending(C.c_void_p(d)):
            X.XNextEvent(C.c_void_p(d), ev)
            if C.c_int.from_buffer(ev).value == 3 and C.c_uint.from_buffer(ev, 84).value == kc: fn()   # KeyRelease of the key itself (XKeyEvent.keycode, x86-64 layout)
        return True
    GLib.io_add_watch(X.XConnectionNumber(C.c_void_p(d)), GLib.IO_IN, ready)
    _grabs.append((X, d, h, ev)); return True

if __name__ == "__main__":
    c = dict(NIGHT_DEFAULT)
    at = lambda h, m: datetime.datetime(2026, 1, 1, h, m)
    assert night_active(c, at(23, 0)) and night_active(c, at(6, 59)) and not night_active(c, at(7, 0)) and not night_active(c, at(12, 0))
    assert night_active({**c, "from": "09:00", "to": "17:00"}, at(12, 0)) and not night_active({**c, "from": "09:00", "to": "17:00"}, at(18, 0))
    assert night_active({**c, "on": True, "scheduled": False}, at(12, 0)) and not night_active({**c, "scheduled": False}, at(23, 0))
    p = pause_until(c, at(23, 0)); assert p == "2026-01-02T07:00" and not night_active({**c, "paused": p}, at(23, 30)) and night_active({**c, "paused": p}, datetime.datetime(2026, 1, 2, 21, 0))
    assert gamma(0) == (1.0, 1.0, 1.0) and gamma(100)[2] < gamma(50)[2] < 1
    print("selftest ok")
