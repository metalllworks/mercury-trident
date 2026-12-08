"""Trident's visual toolkit. Layouts are written in the design space of the supplied screens (1920x1080) and scaled."""
import datetime, math, os, subprocess, sys, threading
import gi
try: os.getcwd() if os.access(os.getcwd(), os.X_OK) else os.chdir(os.path.expanduser("~"))
except OSError: os.chdir(os.path.expanduser("~"))
from gi.repository import GLib
# The launcher names the app, so its window matches its .desktop entry and lights up its pinned icon.
if os.environ.get("TRIDENT_APP"): GLib.set_prgname(os.environ["TRIDENT_APP"])
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0"); gi.require_version("GdkPixbuf", "2.0"); gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Pango, Gio
import cairo
ASSET_DIRS = [os.environ.get("MERCURY_ASSETS", ""), "/usr/share/mercury/assets", os.path.join(os.path.dirname(__file__), "../../assets/generated")]
def asset(n):
    for d in ASSET_DIRS:
        if d and os.path.exists(os.path.join(d, n)): return os.path.join(d, n)
    raise FileNotFoundError(n)
def ui_scale():
    """Size for the desktop's own controls (strips, menus, icons): follows the monitor's real pixel density,
    so things are the same physical size on every screen, times the size chosen in Settings."""
    d = Gdk.Display.get_default(); m = d.get_primary_monitor() or d.get_monitor(0); g = m.get_geometry(); mm = m.get_width_mm()
    dpi = g.width / (mm / 25.4) if mm and mm > 100 else (160 if g.height >= 2000 else 96)   # no size reported (VMs, some TVs): assume a desktop monitor
    # Calibrated on a 16" laptop, where dpi/96 came out a third too big (people set 75% by hand): a laptop sits closer to the eyes.
    auto = min(2.0, max(1.0, round(dpi / 126 * 4) / 4)) if dpi > 126 else 1.0
    try:
        import json
        user = float(json.load(open(os.path.expanduser("~/.config/mercury/shell.json"))).get("ui_size", 1.0))
    except (OSError, ValueError, TypeError): user = 1.0
    return auto * max(.6, min(1.5, user)) * .9   # everything a notch smaller than the 1920x1080 design
def main_monitor():
    """Geometry (x, y, width, height) of the main monitor inside the whole screen."""
    d = Gdk.Display.get_default(); return (d.get_primary_monitor() or d.get_monitor(0)).get_geometry()
def other_monitors():
    d = Gdk.Display.get_default(); main = d.get_primary_monitor() or d.get_monitor(0)
    return [d.get_monitor(i).get_geometry() for i in range(d.get_n_monitors()) if d.get_monitor(i) is not main]
def screen_scale():
    """Width, height and the factor that fits the 1920x1080 design inside the screen: the smaller of the two ratios,
    so ultrawide, 16:10 and 4:3 screens don't push things off the bottom or into each other."""
    d = Gdk.Display.get_default(); m = d.get_primary_monitor() or d.get_monitor(0); g = m.get_geometry(); return g.width, g.height, min(g.width / 1920.0, g.height / 1080.0)
def pt():
    """Points per design pixel. Pango sizes are in points, which grow with the screen's DPI setting; this keeps text pixel-exact."""
    r = Gdk.Screen.get_default().get_resolution() if Gdk.Screen.get_default() else -1
    return 72.0 / (r if r and r > 0 else 96.0)
CSS = b"""
.oobe label { color: white; font-family: "Mercury UI"; }
.oobe entry { background: transparent; border: none; box-shadow: none; color: white; caret-color: white; font-family: "Mercury UI"; padding: 0; min-height: 0; }
.oobe entry.keybox { background-color: rgba(22,23,28,.55); background-image: radial-gradient(circle farthest-corner at 18% 0%, rgba(255,255,255,.14), rgba(255,255,255,0) 58%); border: 1px solid rgba(255,255,255,.18); box-shadow: inset 0 1px rgba(255,255,255,.36), inset 0 -1px rgba(255,255,255,.07); border-radius: 999px; color: #f5f5f7; }
.card.card-on { border: 3px solid rgba(226,228,232,.95); }
.card { border-radius: 28px; background-color: rgba(22,23,28,.55); background-image: radial-gradient(circle farthest-corner at 18% 0%, rgba(255,255,255,.14), rgba(255,255,255,0) 58%); border: 1px solid rgba(255,255,255,.18); box-shadow: inset 0 1px rgba(255,255,255,.36), inset 0 -1px rgba(255,255,255,.07); }
.dark-panel { background-color: rgba(22,23,28,.55); background-image: radial-gradient(circle farthest-corner at 18% 0%, rgba(255,255,255,.14), rgba(255,255,255,0) 58%); border: 1px solid rgba(255,255,255,.18); box-shadow: inset 0 1px rgba(255,255,255,.36), inset 0 -1px rgba(255,255,255,.07); border-radius: 28px; }
.clickable { }
"""
def apply_css(extra=b""):
    p = Gtk.CssProvider(); p.load_from_data(CSS + extra); Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
class Background(Gtk.DrawingArea):
    """Draws a cover-scaled image, with an optional dark tint that can fade."""
    def __init__(self, image="background-blur.png", tint=0.0):
        super().__init__(); self.pb = GdkPixbuf.Pixbuf.new_from_file(asset(image)); self.tint = tint; self.cache = None; self.connect("draw", self.draw)
    def draw(self, w, cr):
        W, H = self.get_allocated_width(), self.get_allocated_height()
        if not self.cache or self.cache.get_width() != W or self.cache.get_height() != H:
            s = max(W / self.pb.get_width(), H / self.pb.get_height()); pw, ph = int(self.pb.get_width() * s + .5), int(self.pb.get_height() * s + .5)
            sc = self.pb.scale_simple(pw, ph, GdkPixbuf.InterpType.BILINEAR); self.cache = sc.new_subpixbuf((pw - W) // 2, (ph - H) // 2, W, H)
        Gdk.cairo_set_source_pixbuf(cr, self.cache, 0, 0); cr.paint()
        if self.tint: cr.set_source_rgba(0, 0, 0, self.tint); cr.paint()
        c = getattr(self, "card", None)   # setup screens: one big pane of dark glass with a light rim; everything sits on it
        if c:
            x, y, cw, ch, r = c; lw = max(2.0, r * .075)
            cr.new_sub_path(); cr.arc(x + cw - r, y + r, r, -math.pi / 2, 0); cr.arc(x + cw - r, y + ch - r, r, 0, math.pi / 2); cr.arc(x + r, y + ch - r, r, math.pi / 2, math.pi); cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); cr.close_path()
            cr.set_source_rgba(.03, .03, .04, .68); cr.fill_preserve(); cr.save(); cr.clip()
            g = cairo.LinearGradient(0, y, 0, y + ch * .5); g.add_color_stop_rgba(0, 1, 1, 1, .07); g.add_color_stop_rgba(1, 1, 1, 1, 0); cr.set_source(g); cr.paint()
            cr.restore()
            cr.new_sub_path(); cr.arc(x + cw - r, y + r, r, -math.pi / 2, 0); cr.arc(x + cw - r, y + ch - r, r, 0, math.pi / 2); cr.arc(x + r, y + ch - r, r, math.pi / 2, math.pi); cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi); cr.close_path()
            cr.set_source_rgba(.89, .90, .91, .92); cr.set_line_width(lw); cr.stroke()
class Stage(Gtk.Overlay):
    """A full-screen page: a background plus widgets placed at design coordinates."""
    def __init__(self, bg):
        super().__init__(); self.S = screen_scale()[2]; self.bg = bg; self.add(bg); self.fixed = Gtk.Fixed(); self.add_overlay(self.fixed); self.get_style_context().add_class("oobe")
    def put(self, w, x, y):
        ox, oy = getattr(self, "off", (0, 0)); self.fixed.put(w, int(ox + x * self.S), int(oy + y * self.S)); w.show_all(); return w
    def clear(self):
        for c in self.fixed.get_children(): self.fixed.remove(c)
def markup_escape(s): return GLib.markup_escape_text(str(s))
def framed(css_class, child, pad):
    """A styled box with inner padding. GTK3 paints border_width as an outer margin, so padding goes on the child instead."""
    outer = Gtk.Box(); outer.get_style_context().add_class(css_class)
    for fn in (child.set_margin_top, child.set_margin_bottom, child.set_margin_start, child.set_margin_end): fn(int(pad))
    outer.pack_start(child, True, True, 0); return outer
def text(s, size, bold=False, italic=False, underline=False, color="white", S=1.0, width=None, align=None, markup=False):
    l = Gtk.Label(); w = "bold" if bold else "normal"; st = "italic" if italic else "normal"; u = "single" if underline else "none"
    body = s if markup else markup_escape(s)
    l.set_markup(f'<span font_family="Mercury UI" font_size="{int(size * S * pt() * 1024)}" weight="{w}" style="{st}" underline="{u}" foreground="{color}">{body}</span>')
    l.set_xalign({None: 0, "left": 0, "center": .5, "right": 1}[align])
    if width: l.set_line_wrap(True); l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR); l.set_max_width_chars(1); l.set_size_request(int(width * S), -1); l.set_justify({None: Gtk.Justification.LEFT, "left": Gtk.Justification.LEFT, "center": Gtk.Justification.CENTER, "right": Gtk.Justification.RIGHT}[align])
    return l
def clickable(widget, cb):
    """Wraps any widget so a click runs cb, with a hand cursor."""
    b = Gtk.EventBox(); b.set_visible_window(False); b.add(widget); b.set_above_child(True); b.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK)  # X11 only sends a release to a window that also took the press
    b.connect("button-release-event", lambda *_: (cb(), True)[1])
    b.connect("realize", lambda w: w.get_window().set_cursor(Gdk.Cursor.new_from_name(w.get_display(), "pointer")))
    return b
class Arrow(Gtk.DrawingArea):
    """The black arrow buttons from the setup screens. direction 1 points right, -1 left."""
    def __init__(self, label, direction, cb, S, width=None, h=96):
        super().__init__(); self.lbl, self.dir, self.cb, self.S, self.h = label, direction, cb, S, h; self.enabled = True; self.hover = False
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        l = Pango.Layout(self.get_pango_context()); l.set_font_description(Pango.FontDescription(f"Mercury UI Bold {max(7, int(22 * S * .75))}")); l.set_text(label, -1); tw = l.get_pixel_size()[0]
        self.head = 48 * S; self.pad = 13 * S; self.W = int(tw + self.pad * 2 + self.head); self.H = int(h * S); self.layout = l; self.set_size_request(self.W, self.H)
        self.connect("draw", self.draw); self.connect("button-release-event", lambda *_: (self.cb() if self.enabled else None, True)[1])
        self.connect("enter-notify-event", lambda *_: self._h(True)); self.connect("leave-notify-event", lambda *_: self._h(False))
        self.connect("realize", lambda w: w.get_window().set_cursor(Gdk.Cursor.new_from_name(w.get_display(), "pointer")))
    def _h(self, v): self.hover = v; self.queue_draw()
    def set_enabled(self, v): self.enabled = v; self.queue_draw()
    def draw(self, w, cr):
        W, H = self.W, self.H; band = H * .44; y0 = (H - band) / 2; hd = self.head
        def path():
            if self.dir > 0:
                cr.move_to(0, y0); cr.line_to(W - hd, y0); cr.line_to(W - hd, 0); cr.line_to(W, H / 2); cr.line_to(W - hd, H); cr.line_to(W - hd, y0 + band); cr.line_to(0, y0 + band)
            else:
                cr.move_to(W, y0); cr.line_to(hd, y0); cr.line_to(hd, 0); cr.line_to(0, H / 2); cr.line_to(hd, H); cr.line_to(hd, y0 + band); cr.line_to(W, y0 + band)
            cr.close_path()
        k = .15 if self.hover else 0; a = 1 if self.enabled else .45
        path(); cr.set_source_rgba(*((.66 + k, .09, .09) if getattr(self, "danger", False) else (k, k, k)), a); cr.fill()   # red only for the destructive choice
        # the white outline from the design, drawn inside the shape (clip, then a double-width stroke) so the edges of the widget don't cut it
        cr.save(); path(); cr.clip(); path(); cr.set_source_rgba(1, 1, 1, a); cr.set_line_width(max(3.0, 6 * self.S)); cr.set_line_join(cairo.LINE_JOIN_ROUND); cr.stroke(); cr.restore()
        ink = self.layout.get_pixel_extents()[0]   # centred on the letters themselves, not the font's line box
        x0 = 0 if self.dir > 0 else hd
        cr.move_to(x0 + (W - hd - ink.width) / 2 - ink.x, H / 2 - ink.height / 2 - ink.y); cr.set_source_rgba(1, 1, 1, 1 if self.enabled else .6); PangoCairo.show_layout(cr, self.layout)
gi.require_version("PangoCairo", "1.0")
from gi.repository import PangoCairo
class TridentFill(Gtk.DrawingArea):
    """The one progress indicator: a grey trident that fills with white from the bottom up. set(0..100) glides there."""
    def __init__(self, height):
        super().__init__(); self.fill = GdkPixbuf.Pixbuf.new_from_file_at_scale(asset("trident-fill.png"), -1, int(height), True); self.line = GdkPixbuf.Pixbuf.new_from_file_at_scale(asset("trident-outline.png"), -1, int(height), True)
        self.p = 0.0; self.to = 0.0; self.set_size_request(self.fill.get_width(), self.fill.get_height()); self.connect("draw", self.draw); self.tid = GLib.timeout_add(16, self.step); self.connect("destroy", lambda *_: GLib.source_remove(self.tid))
    def set(self, pct): self.to = max(0.0, min(100.0, float(pct)))
    def step(self):
        if abs(self.to - self.p) > .02: self.p += (self.to - self.p) * .06; self.queue_draw()
        return True
    def draw(self, w, cr):
        W, H = self.fill.get_width(), self.fill.get_height(); Gdk.cairo_set_source_pixbuf(cr, self.fill, 0, 0); cr.paint_with_alpha(.22)
        cr.save(); h = H * self.p / 100; cr.rectangle(0, H - h, W, h); cr.clip(); Gdk.cairo_set_source_pixbuf(cr, self.fill, 0, 0); cr.paint(); cr.restore()
        Gdk.cairo_set_source_pixbuf(cr, self.line, 0, 0); cr.paint_with_alpha(.9)
class Rule(Gtk.DrawingArea):
    def __init__(self, width, S, thick=4, color=(1, 1, 1)):
        super().__init__(); self.set_size_request(int(width * S), max(1, int(thick * S))); self.color = color
        self.connect("draw", lambda w, cr: (cr.set_source_rgb(*color), cr.paint())[1] and False)
class Picture(Gtk.DrawingArea):
    """A scaled, optionally round image."""
    def __init__(self, name_or_path, size, round_=False):
        super().__init__(); self.size = size; p = name_or_path if os.path.isabs(name_or_path) else asset(name_or_path)
        self.pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(p, size, size, True); self.round = round_; self.set_size_request(size, size); self.connect("draw", self.draw)
    def draw(self, w, cr):
        if self.round: cr.arc(self.size / 2, self.size / 2, self.size / 2, 0, 2 * math.pi); cr.clip()
        Gdk.cairo_set_source_pixbuf(cr, self.pb, (self.size - self.pb.get_width()) / 2, (self.size - self.pb.get_height()) / 2); cr.paint()
class InfoIcon(Gtk.DrawingArea):
    """The circled i beside Device Info."""
    def __init__(self, S, color):
        super().__init__(); self.d = int(52 * S); self.color = color; self.S = S; self.set_size_request(self.d, self.d); self.connect("draw", self.draw)
    def draw(self, w, cr):
        d, S = self.d, self.S; cr.set_source_rgb(*self.color); cr.set_line_width(5 * S); cr.arc(d / 2, d / 2, d / 2 - 3 * S, 0, 2 * math.pi); cr.stroke()
        cr.arc(d / 2, d * .29, 3.6 * S, 0, 2 * math.pi); cr.fill(); cr.set_line_width(5 * S); cr.move_to(d * .42, d * .44); cr.line_to(d * .54, d * .44); cr.line_to(d * .54, d * .72); cr.stroke(); cr.move_to(d * .42, d * .73); cr.line_to(d * .64, d * .73); cr.stroke()
class Chevron(Gtk.DrawingArea):
    def __init__(self, S, color, down=False):
        super().__init__(); self.S, self.color, self.down = S, color, down; self.set_size_request(int(36 * S), int(52 * S)); self.connect("draw", self.draw)
    def set_down(self, v): self.down = v; self.queue_draw()
    def draw(self, w, cr):
        S = self.S; cr.set_source_rgb(*self.color); cr.set_line_width(6 * S); cr.set_line_cap(cairo.LINE_CAP_ROUND); cy = 26 * S
        if self.down: cr.move_to(4 * S, cy - 9 * S); cr.line_to(18 * S, cy + 7 * S); cr.line_to(32 * S, cy - 9 * S)
        else: cr.move_to(24 * S, cy - 14 * S); cr.line_to(8 * S, cy); cr.line_to(24 * S, cy + 14 * S)
        cr.stroke()
def device_info_panel(stage, S, dark=False, extra=None):
    """The top-right Device Info toggle and panel, showing real detected hardware."""
    from mercury import deviceinfo as DI
    color = (1, 1, 1) if dark else (0, 0, 0); hexc = "white" if dark else "black"
    row = Gtk.Box(spacing=int(14 * S)); chev = Chevron(S, color); row.pack_start(chev, False, False, 0); row.pack_start(text("Device Info", 34, color=hexc, S=S), False, False, 0); row.pack_start(InfoIcon(S, color), False, False, 0)
    state = dict(panel=None)
    def toggle():
        if state["panel"]:
            stage.fixed.remove(state["panel"]); state["panel"] = None; chev.set_down(False); return
        chev.set_down(True); state["panel"] = _build_panel(stage, S, extra); stage.put(state["panel"], 1178, 108)
    stage.put(clickable(row, toggle), 1562, 30); return toggle
def _build_panel(stage, S, extra=None):
    from mercury import deviceinfo as DI
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0); outer = framed("dark-panel", box, 30 * S); outer.set_size_request(int(706 * S), -1)
    head = Gtk.Box(spacing=int(24 * S)); head.pack_start(Picture("emblem.png", int(140 * S)), False, False, 0); t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); t.set_valign(Gtk.Align.CENTER)
    t.pack_start(text("Metalworks© Mercury 1", 36, bold=True, S=S), False, False, 0); t.pack_start(text("“Trident”", 36, bold=True, S=S), False, False, 0); head.pack_start(t, False, False, 0); box.pack_start(head, False, False, 0)
    box.pack_start(text("Copyright 2026 Metalworks© and The Mercury Project©. All rights reserved. Includes open-source software under its own licenses.", 26, S=S, width=620), False, False, int(14 * S))
    box.pack_start(Rule(600, S), False, False, int(10 * S))
    rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(4 * S))
    for k, v in DI.summary():
        rows.pack_start(text(f"{k}: {v}", 28, S=S, width=640), False, False, 0)
    sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.add(rows); sc.set_size_request(-1, int(290 * S)); box.pack_start(sc, False, False, int(8 * S))
    if extra:
        row = Gtk.Box(spacing=int(28 * S))
        for lbl, fn in extra: row.pack_start(clickable(text(lbl, 26, underline=True, S=S), fn), False, False, 0)
        box.pack_start(row, False, False, int(6 * S))
    return outer
def run_async(fn, done=None, err=None):
    """Runs fn on a thread, then calls done or err on the GTK thread."""
    def t():
        try: r = fn()
        except Exception as e:
            if err: GLib.idle_add(err, e)
            return
        if done: GLib.idle_add(done, r)
    threading.Thread(target=t, daemon=True).start()
_ZONE = [None]
def follow_zone():
    """A running program keeps the time zone it started with; this picks up a new one from Settings."""
    import time as _t
    try: z = os.path.realpath("/etc/localtime")
    except OSError: return
    if z != _ZONE[0]:
        if _ZONE[0] is not None or os.environ.get("TZ"): os.environ["TZ"] = ":" + z
        _ZONE[0] = z; _t.tzset()
def ordinal(n): return "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
def date_markup(now, size, S):
    """Monday, September 11th, 2026, with the raised suffix from the lock screen design."""
    sz = int(size * S * pt() * 1024); sm = int(size * .62 * S * pt() * 1024)
    return f'<span font_family="Mercury UI" font_size="{sz}" foreground="white">{now:%A, %B} {now.day}<span font_size="{sm}" rise="{int(size * S * pt() * 1024 * .42)}">{ordinal(now.day)}</span>, {now.year}</span>'
def time_text(now): return now.strftime("%-I:%M %p")

# ---- Ctrl+R: turn the screen a quarter turn (all screens share one setting; see /usr/lib/mercury/rotate)
ROTATE = "/usr/lib/mercury/rotate"
def is_rotate_key(e):
    return e.keyval in (Gdk.KEY_r, Gdk.KEY_R) and (e.state & Gdk.ModifierType.CONTROL_MASK)
def rotate_next():
    try: subprocess.Popen([ROTATE, "next"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: pass
def on_screen_change(win, fn):
    """Calls fn() once after the screen changes size (a rotation, or a monitor change)."""
    pend = [None]
    def changed(*_):
        if pend[0]: GLib.source_remove(pend[0])
        def go():
            pend[0] = None
            try: fn()
            except Exception as ex: print("relayout failed:", ex, file=sys.stderr)
            return False
        pend[0] = GLib.timeout_add(250, go)
    win.get_screen().connect("size-changed", changed)
