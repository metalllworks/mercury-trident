"""What every Trident app shares: a window helper, plain-language error dialogs and privileged commands."""
import os, shlex, subprocess, sys, threading
from trident.ui import *
def popup(event, items, widget=None):
    """A right-click menu. items: (label, fn) pairs; None is a separator."""
    m = Gtk.Menu(); m.get_style_context().add_class("aq-menu")
    for it in items:
        if it is None: m.append(Gtk.SeparatorMenuItem()); continue
        lbl, fn = it; mi = Gtk.MenuItem(label=lbl); mi.connect("activate", lambda _i, fn=fn: fn()); m.append(mi)
    if widget is not None: m.attach_to_widget(widget, None)
    m.show_all(); m.popup_at_pointer(event); return True
def _button_items(win):
    """The window's own visible buttons, as menu items: right-click anywhere gives the same actions as the toolbar."""
    out, seen = [], set()
    def walk(w):
        if isinstance(w, Gtk.Button) and w.get_mapped() and w.is_sensitive() and not isinstance(w, (Gtk.ColorButton, Gtk.FileChooserButton, Gtk.LinkButton)):
            lbl = w.get_label() or w.get_tooltip_text()
            if lbl and lbl not in seen and len(out) < 18: seen.add(lbl); out.append((lbl.replace("_", ""), w.clicked))
        if isinstance(w, Gtk.Container): w.forall(walk)
    walk(win); return out
def _window_menu(win, e):
    if e.button != 3: return False
    items = list(getattr(win, "menu_items", lambda: [])()) or []
    acts = _button_items(win)
    if items and acts: items.append(None)
    items += acts
    if not items: return False
    return popup(e, items, win)
def window(title, w=1000, h=680, icon="mercury"):
    win = Gtk.Window(title=title); win.set_default_size(w, h); win.set_icon_name(icon); win.connect("destroy", Gtk.main_quit)
    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK); win.connect("button-press-event", _window_menu)
    from trident import aquatica as AQ
    AQ.install(); AQ.glass_window(win)
    try: win.set_icon_from_file(asset("mercury-64.png"))
    except (GLib.Error, FileNotFoundError): pass
    return win
def scrolled(child=None, h=True):
    s = Gtk.ScrolledWindow(); s.set_policy(Gtk.PolicyType.AUTOMATIC if h else Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); s.set_overlay_scrolling(False)   # scrollbars take their own space, never covering content
    if child: s.add(child)
    return s
def info(parent, title, msg="", kind=Gtk.MessageType.INFO):
    from trident import aquatica as AQ
    AQ.dialog(parent, title, msg, (("OK", True),), icon="dialog-error" if kind == Gtk.MessageType.ERROR else None)
def error(parent, title, msg=""): info(parent, title, msg, Gtk.MessageType.ERROR)
def confirm(parent, title, msg="", ok="OK"):
    from trident import aquatica as AQ
    return bool(AQ.dialog(parent, title, msg, (("Cancel", False), (ok, True)), danger=ok.lower() in ("delete", "remove", "erase", "end", "end application", "format")))
def ask(parent, title, label="", default="", secret=False):
    from trident import aquatica as AQ
    ok, txt = AQ.dialog(parent, title, label, (("Cancel", False), ("OK", True)), entry=(default, secret)); return txt if ok else None
def sh(cmd, **kw):
    try: return subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, **kw)
    except OSError as e:   # the program isn't installed: report it like the shell would, never crash the app
        return subprocess.CompletedProcess(cmd, 127, "", str(e))
def out(cmd): return sh(cmd).stdout.strip()
def root(cmd, parent=None, done=None, wait=True, input=None):
    """Runs as root through polkit's password prompt. Reports the real error. Secrets go in input (stdin), never in cmd: everyone can read a process list."""
    argv = ["pkexec", "sh", "-c", cmd] if isinstance(cmd, str) else ["pkexec", *cmd]
    def go():
        r = subprocess.run(argv, capture_output=True, text=True, input=input)
        def fin():
            if r.returncode in (126, 127) and not r.stderr.strip(): return False
            if r.returncode and parent: error(parent, "That didn't work", (r.stderr or r.stdout).strip()[:800])
            if done: done(r)
            return False
        GLib.idle_add(fin)
    threading.Thread(target=go, daemon=True).start()
def launch(cmd):
    try: subprocess.Popen(shlex.split(cmd) if isinstance(cmd, str) else cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True); return True
    except OSError: return False   # not installed
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or u == "TB": return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
def run(win):
    win.show_all(); Gtk.main()
def tree(cols, types=None):
    """A TreeView with one sortable text column per name. Returns (view, store)."""
    st = Gtk.ListStore(*(types or [str] * len(cols))); v = Gtk.TreeView(model=st)
    for i, c in enumerate(cols):
        col = Gtk.TreeViewColumn(c, Gtk.CellRendererText(), text=i); col.set_sort_column_id(i); col.set_resizable(True); v.append_column(col)
    def menu(view, e):
        if e.button != 3: return False
        hit = view.get_path_at_pos(int(e.x), int(e.y))
        if hit is None:   # empty space below the rows: the window's own actions
            top = view.get_toplevel(); return _window_menu(top, e) if isinstance(top, Gtk.Window) else False
        view.get_selection().select_path(hit[0]); row = view.get_model()[hit[0]]; col = hit[1]; ci = view.get_columns().index(col) if col in view.get_columns() else 0
        clip = lambda t: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(t, -1)
        items = [(f"Copy \u201c{str(row[ci])[:30]}\u201d", lambda: clip(str(row[ci]))), ("Copy row", lambda: clip("\t".join(str(x) for x in row)))]
        extra = getattr(view, "menu_items", None)
        if extra: items += [None] + list(extra(row))
        top = view.get_toplevel(); acts = _button_items(top) if isinstance(top, Gtk.Window) else []
        if acts: items += [None] + acts
        return popup(e, items, view)
    v.connect("button-press-event", menu)
    return v, st
class Term:
    """A real terminal widget: PTY, job control and full programs."""
    @staticmethod
    def make(argv=None, cwd=None, env=None, font=None):
        gi.require_version("Vte", "2.91"); from gi.repository import Vte
        t = Vte.Terminal(); t.set_audible_bell(False); t.set_scrollback_lines(20000); t.set_mouse_autohide(True); t.set_allow_hyperlink(True)
        fg = Gdk.RGBA(.93, .94, .95, 1)
        def colors(*_):   # translucent so Aquatica glass shows through; without a compositor that alpha would land on black
            t.set_colors(fg, Gdk.RGBA(.02, .025, .04, .62) if t.get_screen().is_composited() else Gdk.RGBA(24 / 255, 25 / 255, 30 / 255, 1), [])
        colors(); scr = t.get_screen(); h = scr.connect("composited-changed", colors); t.connect("destroy", lambda *_: scr.disconnect(h)); t.set_font(Pango.FontDescription(font or "Noto Sans Mono 12"))
        css = Gtk.CssProvider(); css.load_from_data(b"vte-terminal { padding: 10px 14px; }"); t.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)   # text never touches the window edge
        e = [f"{k}={v}" for k, v in {**os.environ, "TERM": "xterm-256color", **(env or {})}.items()]
        def tmenu(_w, e):
            if e.button != 3: return False
            z = lambda k: t.set_font_scale(max(.5, min(3, t.get_font_scale() * k)))
            return popup(e, [("Copy", lambda: t.copy_clipboard_format(Vte.Format.TEXT)), ("Paste", t.paste_clipboard), ("Select all", t.select_all), None,
                             ("Clear", lambda: t.feed_child(b"clear\n")), ("Bigger text", lambda: z(1.1)), ("Smaller text", lambda: z(1 / 1.1)), ("Normal size", lambda: t.set_font_scale(1))], t)
        t.connect("button-press-event", tmenu)
        t.spawn_async(Vte.PtyFlags.DEFAULT, cwd or os.path.expanduser("~"), argv or ["mercury", "--herminical", "--tier", "terminal"], e, GLib.SpawnFlags.DEFAULT, None, None, -1, None, None, None); return t
# ---- the App Store look, shared by the Store and Files: a quiet sidebar, big titles, picture cards and pill buttons
CARD_CSS = b"""
.st-side { background: rgba(255,255,255,.04); border-right: 1px solid rgba(255,255,255,.08); padding: 14px 10px; }
.st-nav { border: none; background: transparent; box-shadow: none; border-radius: 9px; padding: 7px 10px; font-size: 14px; }
.st-nav:hover { background: rgba(255,255,255,.07); } .st-nav.on { background: rgba(255,255,255,.14); font-weight: bold; }
.st-title { font-size: 30px; font-weight: 800; } .st-sec { font-size: 19px; font-weight: 700; } .st-sub { color: #a9adb7; font-size: 12px; }
.st-tile { background: rgba(255,255,255,.05); border-radius: 16px; padding: 12px; border: 1px solid rgba(255,255,255,.07); }
.st-get { border-radius: 999px; padding: 3px 16px; font-weight: 700; font-size: 12px; background: rgba(255,255,255,.14); border: none; box-shadow: none; }
.st-get:hover { background: rgba(255,255,255,.26); } .st-get.danger { color: #ff6961; }
.st-activity { background: rgba(0,0,0,.35); border-top: 1px solid rgba(255,255,255,.08); }
"""
def cls(w, *names):
    for n in names: w.get_style_context().add_class(n)
    return w
def hero(kicker, title, sub, icon, col, fn, h=210, tip=None, w=220):
    """A big picture card, drawn here: graphite glass, the app's icon large, and what it is. Click it to get the app."""
    d = Gtk.DrawingArea(); d.set_size_request(w, h); d.set_hexpand(True)
    try: pb = Gtk.IconTheme.get_default().load_icon(icon + "-symbolic", 256, Gtk.IconLookupFlags.FORCE_SIZE)
    except GLib.Error:
        try: pb = Gtk.IconTheme.get_default().load_icon(icon, 256, Gtk.IconLookupFlags.FORCE_SIZE)
        except GLib.Error: pb = None
    r_, g_, b_ = .27, .28, .31   # graphite glass for every card; col stays in the signature for callers
    def draw(_, cr):
        import cairo, math
        W, H = d.get_allocated_width(), d.get_allocated_height(); r = 18; cr.new_sub_path()
        cr.arc(W - r, r, r, -math.pi / 2, 0); cr.arc(W - r, H - r, r, 0, math.pi / 2); cr.arc(r, H - r, r, math.pi / 2, math.pi); cr.arc(r, r, r, math.pi, 1.5 * math.pi); cr.close_path(); cr.clip()
        g = cairo.LinearGradient(0, 0, W, H); g.add_color_stop_rgb(0, min(1, r_ * 1.15 + .08), min(1, g_ * 1.15 + .08), min(1, b_ * 1.15 + .08)); g.add_color_stop_rgb(1, r_ * .35, g_ * .35, b_ * .35); cr.set_source(g); cr.paint()
        for k, (cx, cy, rad) in enumerate(((.78, .2, .55), (.95, .9, .4), (.55, 1.1, .35))):   # soft shapes, so it reads as a picture rather than a flat colour
            cr.set_source_rgba(1, 1, 1, .07 + .03 * k); cr.arc(W * cx, H * cy, H * rad, 0, 2 * math.pi); cr.fill()
        if pb:
            small = W < 420; isz = H * (.4 if small else .62); k = isz / 256; cr.save(); cr.translate(W - isz - (12 if small else 26), 10 if small else H * .19); cr.scale(k, k); cr.push_group(); Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0); cr.paint(); pat = cr.pop_group(); cr.set_source_rgba(1, 1, 1, .6 if small else .92); cr.mask(pat); cr.restore()
        sh_ = cairo.LinearGradient(0, H * .45, 0, H); sh_.add_color_stop_rgba(0, 0, 0, 0, 0); sh_.add_color_stop_rgba(1, 0, 0, 0, .45); cr.set_source(sh_); cr.paint()
        def line(s, size, y):   # shrinks to the card's width instead of running off the edge
            cr.set_font_size(size); ex = cr.text_extents(s).x_advance
            if ex > W - 40: cr.set_font_size(max(8, size * (W - 40) / ex))
            cr.move_to(20, H - y); cr.show_text(s)
        cr.select_font_face("Mercury UI", 0, 1); cr.set_source_rgba(1, 1, 1, .8); line(kicker.upper(), 11, 62)
        cr.set_source_rgb(1, 1, 1); line(title, 17 if W < 260 else 20 if W < 420 else 24, 36)
        cr.select_font_face("Mercury UI", 0, 0); cr.set_source_rgba(1, 1, 1, .85); line(sub, 13, 16)
    d.connect("draw", draw); ev = Gtk.EventBox(); ev.add(d); ev.connect("button-press-event", lambda w, e: e.button == 1 and (fn(), True)[1]); ev.set_tooltip_text(tip or f"Get {title}")
    ev.connect("realize", lambda w: w.get_window().set_cursor(Gdk.Cursor.new_from_name(w.get_display(), "pointer"))); return ev
def card_css():
    p = Gtk.CssProvider(); p.load_from_data(CARD_CSS); Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), p, 810)
