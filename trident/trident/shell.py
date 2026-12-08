#!/usr/bin/env python3
"""The Trident desktop: wallpaper, the two pills from Homescreen.png, the start menu and the notification center.
Every window is a separate process managed by xfwm4; this process only draws the shell."""
import datetime, json, math, os, re, shlex, subprocess, sys, threading, time
from trident.ui import *
import cairo
from trident import memstat as MS
from trident import macos as MAC
from trident import aquatica as AQ, perf as PF, license as LIC, notch as NOTCH
ANIMATE = AQ.motion()   # every PC animates; only Settings > Accessibility > Reduce motion turns it off
gi.require_version("Wnck", "3.0"); gi.require_version("Keybinder", "3.0")
from gi.repository import Wnck, Keybinder
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "mercury"); CONF = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mercury/shell.json")
PINNED = ["trident-files", "quicksilver", "trident-terminal", "trident-settings", "trident-store", "trident-taskmanager"]
SHELL_CSS = b""".menu-hidden { }"""
def conf():
    try:
        with open(CONF) as f: return json.load(f)
    except (OSError, ValueError): return {}
def conf_set(**k):
    d = conf(); d.update(k); os.makedirs(os.path.dirname(CONF), exist_ok=True)
    with open(CONF + ".tmp", "w") as f: json.dump(d, f)
    os.replace(CONF + ".tmp", CONF)
class Usage:
    """Recent and frequent apps, kept per user."""
    def __init__(self): self.p = os.path.join(STATE, "app-usage.json"); self.d = self._load()
    def _load(self):
        try:
            with open(self.p) as f: return json.load(f)
        except (OSError, ValueError): return {}
    def hit(self, aid):
        e = self.d.setdefault(aid, dict(n=0, t=0)); e["n"] += 1; e["t"] = time.time(); os.makedirs(STATE, exist_ok=True)
        with open(self.p, "w") as f: json.dump(self.d, f)
    def recent(self, n=6): return [k for k, _ in sorted(self.d.items(), key=lambda kv: -kv[1]["t"])][:n]
    def frequent(self, n=6): return [k for k, _ in sorted(self.d.items(), key=lambda kv: -kv[1]["n"])][:n]
class Wall(Gtk.Window):
    """Wallpaper for a monitor other than the main one."""
    def __init__(self, g):
        super().__init__(); self.set_type_hint(Gdk.WindowTypeHint.DESKTOP); self.set_decorated(False); self.set_skip_taskbar_hint(True); self.set_skip_pager_hint(True); self.geom = (g.x, g.y, g.width, g.height)
        img = conf().get("wallpaper") or asset("wallpaper.png")
        if is_video(img) and os.path.exists(img): self.video = VideoWall(img, g.width, g.height); self.add(self.video)
        else: self.video = None; self.add(Background(img if os.path.isabs(img) else "wallpaper.png"))
        self.set_default_size(g.width, g.height); self.move(g.x, g.y); self.connect("delete-event", lambda *_: True); self.show_all()
class Desktop(Gtk.Window):
    """The wallpaper, plus the files in ~/Desktop as icons: double-click opens, right-click for actions."""
    def __init__(self, shell):
        super().__init__(); self.shell = shell; W, H, _ = screen_scale(); S = ui_scale(); self.S = S; self.set_type_hint(Gdk.WindowTypeHint.DESKTOP); self.set_default_size(W, H); self.move(*ORIGIN); self.set_decorated(False); self.set_skip_taskbar_hint(True)
        self.img = conf().get("wallpaper") or asset("wallpaper.png"); self.video = None
        if is_video(self.img) and os.path.exists(self.img): self.bg = self.video = VideoWall(self.img, W, H)
        else: self.bg = Background(self.img if os.path.isabs(self.img) else "wallpaper.png")
        ov = Gtk.Overlay(); ov.add(self.bg); self.fixed = Gtk.Fixed(); ov.add_overlay(self.fixed); self.add(ov)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK); self.connect("button-press-event", self.click); self.connect("delete-event", lambda *_: True)
        self.dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or os.path.expanduser("~/Desktop"); os.makedirs(self.dir, exist_ok=True)
        self.set_can_focus(True); self.connect("key-press-event", self.key)
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY | Gdk.DragAction.MOVE); self.drag_dest_add_uri_targets(); self.connect("drag-data-received", self.dropped)
        self.mon = Gio.File.new_for_path(self.dir).monitor_directory(Gio.FileMonitorFlags.NONE, None); self.mon.connect("changed", lambda *_: GLib.timeout_add(300, lambda: (self.icons(), False)[1]))
        self.icons()
    def set_wallpaper(self, path):
        if is_video(path) or self.video: os.execv(sys.executable, [sys.executable, "-m", "trident.shell"])   # to or from a video: start the desktop again with it
        try: self.bg.pb = GdkPixbuf.Pixbuf.new_from_file(path); self.bg.cache = None; self.bg.queue_draw()
        except GLib.Error: pass
    def icons(self):
        """Windows-style desktop: click selects, double-click opens, drag moves (onto a folder moves the file into it),
        F2 or a slow second click renames in place, Delete recycles. Positions are kept per name in desktop_pos."""
        for c in self.fixed.get_children(): self.fixed.remove(c)
        self.tiles, self.sel = {}, None
        if not conf().get("desktop_icons", True): return
        S = self.S; self.cw, self.ch = int(84 * S), int(88 * S); self.top = int((BAR_H + 2 * GAP + 12) * S); self.rows = max(1, (screen_scale()[1] - self.top - 20) // self.ch)
        try: names = sorted((n for n in os.listdir(self.dir) if not n.startswith(".")), key=lambda n: (not os.path.isdir(os.path.join(self.dir, n)), n.lower()))
        except OSError: names = []
        saved = conf().get("desktop_pos", {}); cells = {}
        for n in names:
            c = tuple(saved.get(n, ()))
            if len(c) == 2 and c not in cells.values(): cells[n] = c
        free = (divmod(i, self.rows) for i in range(10 ** 6))
        for n in names:
            while n not in cells:
                c = next(free)
                if c not in cells.values(): cells[n] = c
        for n in names: self.tile(n, cells[n])
        self.fixed.show_all()
    def cell_xy(self, c): return int(16 * self.S) + c[0] * self.cw, self.top + c[1] * self.ch
    def xy_cell(self, x, y): return max(0, round((x - int(16 * self.S)) / self.cw)), min(self.rows - 1, max(0, round((y - self.top) / self.ch)))
    def tile(self, n, cell):
        S = self.S; p = os.path.join(self.dir, n); shown = n
        app = Gio.DesktopAppInfo.new_from_filename(p) if n.endswith(".desktop") else None   # launchers show as the app they start
        if app: shown = app.get_display_name(); gi_ = app.get_icon() or Gio.ThemedIcon.new("application-x-executable")
        else:
            try: gi_ = Gio.File.new_for_path(p).query_info("standard::icon", Gio.FileQueryInfoFlags.NONE, None).get_icon()
            except GLib.Error: gi_ = Gio.ThemedIcon.new("text-x-generic")
        eb = Gtk.EventBox(); eb.set_above_child(True); eb.set_size_request(self.cw - 8, self.ch - 8); eb.get_style_context().add_class("desk-tile")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); v.set_margin_top(int(4 * S)); eb.add(v)
        im = Gtk.Image.new_from_gicon(gi_, Gtk.IconSize.DIALOG); im.set_pixel_size(int(40 * S)); v.pack_start(im, False, False, 0)
        l = Gtk.Label(); l.set_markup(f"<span foreground='white' size='small'>{GLib.markup_escape_text(shown)}</span>"); l.set_line_wrap(True); l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR); l.set_max_width_chars(12); l.set_width_chars(1); l.set_size_request(self.cw - 16, -1); l.set_lines(2); l.set_ellipsize(Pango.EllipsizeMode.END); l.set_justify(Gtk.Justification.CENTER); v.pack_start(l, False, False, 0)
        eb.set_tooltip_text(shown); eb.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK)
        t = dict(name=n, path=p, app=app, eb=eb, box=v, label=l, cell=cell, dir=os.path.isdir(p) and not app); self.tiles[n] = t
        eb.connect("button-press-event", lambda _w, e: self.icon_press(e, t)); eb.connect("motion-notify-event", lambda _w, e: self.icon_motion(e, t)); eb.connect("button-release-event", lambda _w, e: self.icon_release(e, t))
        self.fixed.put(eb, *self.cell_xy(cell))
    def select(self, t):
        if self.sel and self.sel is not t and self.sel["eb"].get_parent(): self.sel["eb"].get_style_context().remove_class("desk-sel")
        self.sel = t
        if t: t["eb"].get_style_context().add_class("desk-sel")
    def open_tile(self, t): t["app"].launch([], Gdk.Display.get_default().get_app_launch_context()) if t["app"] else launch(["xdg-open", t["path"]])
    def icon_press(self, e, t):
        self.shell.close_popups(); self.present_with_time(e.time); self.grab_focus()
        if e.type == Gdk.EventType._2BUTTON_PRESS and e.button == 1: t["no_rename"] = True; self.open_tile(t); return True
        if e.type != Gdk.EventType.BUTTON_PRESS: return True
        was = self.sel is t; self.select(t)
        if e.button == 1: t.update(drag=(e.x_root, e.y_root, *self.cell_xy(t["cell"])), moved=False, was=was, no_rename=False); return True
        if e.button == 3:
            m = Gtk.Menu(); p, app = t["path"], t["app"]
            items = [("Open", lambda: self.open_tile(t)), ("Show in Files", lambda: launch(["trident-files", self.dir])), ("Rename", lambda: self.rename(t)), ("Move to Recycle Bin", lambda: self.trash(t))]
            if app and not __import__("trident.uninstall").uninstall.builtin(app): items.append(("Uninstall " + app.get_display_name() + "…", lambda: __import__("trident.uninstall").uninstall.uninstall(app, done=self.shell.apps_changed)))
            for lbl, fn in items:
                it = Gtk.MenuItem(label=lbl); it.connect("activate", lambda _i, fn=fn: GLib.idle_add(lambda: (fn(), False)[1])); m.append(it)   # after the menu has gone
            m.show_all(); m.popup_at_pointer(e); return True
        return False
    def icon_motion(self, e, t):
        d = t.get("drag")
        if not d or not e.state & Gdk.ModifierType.BUTTON1_MASK: return False
        dx, dy = e.x_root - d[0], e.y_root - d[1]
        if not t["moved"] and abs(dx) + abs(dy) < 8 * self.S: return True
        if not t["moved"]: t["moved"] = True; t["eb"].get_window() and t["eb"].get_window().raise_()   # above the others while it moves
        self.fixed.move(t["eb"], int(d[2] + dx), int(d[3] + dy)); return True
    def icon_release(self, e, t):
        d = t.pop("drag", None)
        if not d or e.button != 1: return False
        if not t["moved"]:
            if t.get("was"): GLib.timeout_add(550, lambda: (self.rename(t) if not t.get("no_rename") and self.sel is t else None, False)[1])   # slow second click
            return True
        cell = self.xy_cell(d[2] + e.x_root - d[0], d[3] + e.y_root - d[1]); other = next((o for o in self.tiles.values() if o is not t and o["cell"] == cell), None)
        if other and other["dir"]:
            try: __import__("shutil").move(t["path"], os.path.join(other["path"], t["name"]))
            except OSError as ex: AQ.dialog(None, "Couldn't move it", ex.strerror or str(ex), (("OK", True),)); self.fixed.move(t["eb"], d[2], d[3])
            return True
        if other: cell = t["cell"]   # an occupied spot: it goes back
        t["cell"] = cell; self.fixed.move(t["eb"], *self.cell_xy(cell)); self.save_cells(); return True
    def save_cells(self): conf_set(desktop_pos={**conf().get("desktop_pos", {}), **{n: list(o["cell"]) for n, o in self.tiles.items()}})
    def trash(self, t):
        try: Gio.File.new_for_path(t["path"]).trash(None)
        except GLib.Error as ex: AQ.dialog(None, "Couldn't move it to the Recycle Bin", ex.message, (("OK", True),))
    def rename(self, t):
        """In place, like Windows: the name minus its extension is selected; Enter or clicking away keeps it, Esc cancels."""
        if t.get("editing") or not t["eb"].get_parent(): return
        t["editing"] = True; t["eb"].set_above_child(False); en = Gtk.Entry(); en.set_text(t["name"]); en.set_width_chars(10); en.set_alignment(0.5)
        t["box"].remove(t["label"]); t["box"].pack_start(en, False, False, 0); en.show(); self.present(); en.grab_focus()
        stem = t["name"].rfind("."); en.select_region(0, stem if stem > 0 and not t["dir"] else -1)
        def finish(keep):
            if not t.get("editing"): return
            t["editing"] = False; new = en.get_text().strip(); self.disconnect(hid)
            if keep and new and new != t["name"] and "/" not in new and new not in (".", ".."):
                if os.path.lexists(os.path.join(self.dir, new)): AQ.dialog(None, "Couldn't rename it", f"There's already something called {new} on the desktop.", (("OK", True),))
                else:
                    try: os.rename(t["path"], os.path.join(self.dir, new)); conf_set(desktop_pos={**conf().get("desktop_pos", {}), new: list(t["cell"])}); return
                    except OSError as ex: AQ.dialog(None, "Couldn't rename it", ex.strerror, (("OK", True),))
            t["box"].remove(en); t["box"].pack_start(t["label"], False, False, 0); t["eb"].set_above_child(True)
        hid = self.connect("set-focus", lambda _w, wid: wid is not en and finish(True))   # clicking anywhere else keeps the name
        en.connect("activate", lambda *_: finish(True)); en.connect("focus-out-event", lambda *_: (finish(True), False)[1])
        en.connect("key-press-event", lambda _w, ev: (finish(False), True)[1] if ev.keyval == Gdk.KEY_Escape else False)
    def key(self, w, e):
        t = self.sel
        if not t or t.get("editing") or t["name"] not in self.tiles: return False
        k = e.keyval
        if k == Gdk.KEY_F2: self.rename(t)
        elif k == Gdk.KEY_Delete: self.trash(t)
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter): self.open_tile(t)
        elif k == Gdk.KEY_Escape: self.select(None)
        else: return False
        return True
    def dropped(self, _w, ctx, x, y, data, _info, time_):
        """Files dragged in from Files or another app land where they're dropped (moved, like Windows on the same drive)."""
        shutil = __import__("shutil"); cell = self.xy_cell(x - self.cw // 2, y - self.ch // 2); placed = {}
        for u in data.get_uris() or []:
            src = Gio.File.new_for_uri(u).get_path()
            if not src or os.path.dirname(os.path.abspath(src)) == self.dir: continue
            dst = os.path.join(self.dir, os.path.basename(src))
            if os.path.lexists(dst): AQ.dialog(None, "Couldn't move it", f"There's already something called {os.path.basename(src)} on the desktop.", (("OK", True),)); continue
            try: shutil.move(src, dst) if os.stat(src).st_dev == os.stat(self.dir).st_dev else (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, dst)
            except OSError as ex: AQ.dialog(None, "Couldn't move it", ex.strerror or str(ex), (("OK", True),)); continue
            placed[os.path.basename(src)] = [cell[0], cell[1] + len(placed)]
        if placed: conf_set(desktop_pos={**conf().get("desktop_pos", {}), **placed})
        Gtk.drag_finish(ctx, bool(placed), False, time_)
    def click(self, w, e):
        if e.time == getattr(self, "_last_click", None): return True   # GTK can hand the desktop the same press twice: one menu, not two
        self._last_click = e.time; self.shell.close_popups()
        self.select(None)
        if e.button == 3 and e.type == Gdk.EventType.BUTTON_PRESS:
            m = Gtk.Menu()
            def new(kind):
                from trident.apps.base import ask
                n = ask(None, "New folder" if kind == "dir" else "New text file", "Name:", "New folder" if kind == "dir" else "New text file.txt")
                if not n or "/" in n: return
                try: os.mkdir(os.path.join(self.dir, n)) if kind == "dir" else open(os.path.join(self.dir, n), "x").close()
                except OSError as ex: AQ.dialog(None, "Couldn't create it", ex.strerror, (("OK", True),))
            for lbl, fn in (("New folder", lambda: new("dir")), ("New text file", lambda: new("file")), (None, None), ("Open Terminal", lambda: launch("trident-terminal")), ("Open Files", lambda: launch("trident-files")), (None, None), ("Change wallpaper…", lambda: launch("trident-settings --page personalization")), ("Display settings", lambda: launch("trident-settings --page display")), ("Settings", lambda: launch("trident-settings"))):
                it = Gtk.SeparatorMenuItem() if lbl is None else Gtk.MenuItem(label=lbl)
                if fn: it.connect("activate", lambda _i, fn=fn: GLib.idle_add(lambda: (fn(), False)[1]))
                m.append(it)
            m.show_all(); m.popup_at_pointer(e); return True
def app_exists(aid):
    try: return Gio.DesktopAppInfo.new(aid + ".desktop") is not None
    except TypeError: return False   # PyGObject raises when no such launcher exists
def lockdown_on():
    """Quicksilver is running a Cinnabar test in Mercury Lockdown: Mercury's own shortcuts wait until it's handed in.
    The flag holds Quicksilver's PID, so a crash can't leave the shortcuts off."""
    f = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache"), "mercury-lockdown")
    try: pid = int(open(f).read().strip() or 0)
    except (OSError, ValueError): return False
    return pid > 0 and os.path.exists(f"/proc/{pid}")
def launch(cmd):
    try: subprocess.Popen(shlex.split(cmd) if isinstance(cmd, str) else list(cmd), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e: print("launch failed", e, file=sys.stderr)
BAR_H = 56   # pill height in px at normal density (Homescreen.png); ui_scale() adjusts it to the monitor
GAP = 10     # space between a pill and the screen edge
def taskbar_edge():
    """The screen edge the side bar (Start, desks and dock) sits on: Settings > Personalization > Taskbar position.
    Automatic is the main monitor's right edge. A change restarts the shell, the same as plugging in a monitor."""
    e = conf().get("taskbar_position", "auto"); return e if e in ("left", "top", "bottom") else "right"
EDGE = taskbar_edge()
ORIGIN = [0, 0]   # top-left of the main monitor in the whole multi-monitor screen; the shell lives there
RADIUS = 24   # panels and menus; the strips are capsules
def mk(t, px, S, bold=False, color="#f5f5f7"):
    """Pango markup for bar text; px is the size on a normal-density screen."""
    return f'<span font_family="Mercury UI" font_size="{int(px * min(S, 1.5) * pt() * 1024)}" weight="{"bold" if bold else "normal"}" foreground="{color}">{markup_escape(t)}</span>'
class Strip(Gtk.Window):
    """One floating pill of dark glass. Override-redirect, so it can slide in above fullscreen windows.
    It is as big as its contents. anchor is left, center or right along the top, or side: a vertical pill on the right edge."""
    def __init__(self, S, W, anchor, top=0, H=0):
        super().__init__(type=Gtk.WindowType.POPUP); self.S = S; self.W = W; self.H = H; self.anchor = anchor; self.side = anchor == "side"; self.vert = self.side and EDGE in ("left", "right"); self.h = max(30, int(BAR_H * S)); self.top = top; self.off = 0.0
        self.notch_r = int(18 * S) if anchor == "center" else 0   # the notch starts this far above the screen, hiding its top corners
        AQ.glass_window(self, radius=self.notch_r or self.h // 2, clear=True); m = int(self.h * .3)   # contents stay clear of the capsule ends
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if self.vert else Gtk.Orientation.HORIZONTAL, spacing=int(4 * S))
        if self.vert: self.box.set_margin_top(m); self.box.set_margin_bottom(m); self.box.set_halign(Gtk.Align.CENTER)
        else: self.box.set_margin_start(m); self.box.set_margin_end(m); self.box.set_valign(Gtk.Align.CENTER) if self.side else None
        if self.notch_r: self.box.set_margin_top(self.notch_r + int(7 * S)); self.box.set_margin_bottom(int(9 * S))
        f = Gtk.Box(); f.get_style_context().add_class("aq-strip"); f.get_style_context().add_class("aq-notch") if anchor == "center" else None; f.get_style_context().add_class("aq-vert") if self.vert else None; f.pack_start(self.box, True, True, 0); self.add(f); self.set_size_request(self.h if self.side else -1, -1 if self.side else -1 if anchor == "center" else self.h)
        self.connect("size-allocate", lambda *_: self.place()); self.connect("realize", lambda *_: self.place())
        self.connect("configure-event", self._stay)   # a KWin reload or restart moves these popups to the screen corner
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK); self.connect("button-press-event", lambda w, e: (self.on_menu(e), True)[1] if e.button == 3 and getattr(self, "on_menu", None) else False)
    def _stay(self, w, e):
        x, y = self.target()
        if (e.x, e.y) != (x, y) and not getattr(self, "_restaying", False):
            self._restaying = True; GLib.idle_add(lambda: (self.place(), setattr(self, "_restaying", False), False)[-1])
        return False
    def target(self):
        w = self.get_allocated_width(); g = int(GAP * self.S)
        if self.side:
            x, y, _w, h = self.home(); o = self.off
            if EDGE == "right": x += int(o * (w + g + 4))
            elif EDGE == "left": x -= int(o * (w + g + 4))
            elif EDGE == "bottom": y += int(o * (h + g + 4))
            else: y -= int(o * (y + h + 4))
            return ORIGIN[0] + x, ORIGIN[1] + y
        x = g if self.anchor == "left" else (self.W - w) // 2 if self.anchor == "center" else self.W - w - g
        return ORIGIN[0] + x, ORIGIN[1] + (-self.notch_r if self.anchor == "center" else g) - int(self.off * (self.get_allocated_height() + g + 4))
    def place(self):
        """off slides the pill out of sight: top pills go up, side pills go off their own edge."""
        self.move(*self.target())  # always: GTK can reset a popup's position when the style reloads
    def home(self):
        """Where the pill sits when shown, in main-monitor coordinates: (x, y, w, h)."""
        w, h = self.get_allocated_width(), self.get_allocated_height(); g = int(GAP * self.S)
        if self.side:   # top is the distance along the edge
            if EDGE == "right": return self.W - w - g, self.top, w, h
            if EDGE == "left": return g, self.top, w, h
            if EDGE == "bottom": return self.top, self.H - h - g, w, h
            return self.top, self.h + 3 * g, w, h   # under the top pills
        return (g if self.anchor == "left" else (self.W - w) // 2 if self.anchor == "center" else self.W - w - g), 0, w, h
    def shrink(self): self.resize(1, 1)
class Tour(Gtk.Window):
    """First sign-in: a card next to each pill saying what it is. Shown once per account."""
    STEPS = (("left", "The app in front", "Its icon, its name and its menus. Start (apps, files and search) is the trident at the top of the side bar."),
             ("center", "Time and media", "Click the time for the date and what's playing. The arrow plays or pauses."),
             ("right", "Status and Mercury Assistant", "Memory in use, Mercury Assistant, then Wi-Fi, sound and quick settings."),
             ("desks", "Desks", "Start is here too. Under it are your desks: click a number, or press Mercury+D."),
             ("dock", "Your apps", "Open apps and pinned apps. Right-click one to pin, close or uninstall it."),
             (None, "That's it", "Mercury+Space searches everything. Settings changes the look, the bars and the dock."))
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.POPUP); self.shell = shell; S = shell.S; self.S = S; self.set_keep_above(True); AQ.glass_window(self, radius=int(22 * S)); self.get_style_context().add_class("aq-solid"); self.i = 0
        self.o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(8 * S)); self.o.set_size_request(int(340 * S), -1); self.add(framed("aq-panel", self.o, 18 * S)); self.show_step()
    def show_step(self):
        S = self.S; anchor, title, body = self.STEPS[self.i]
        for c in self.o.get_children(): c.destroy()
        self.o.pack_start(text(f"{self.i + 1} of {len(self.STEPS)}", 12, S=S, color="#a8a8a4"), False, False, 0); self.o.pack_start(text(title, 17, bold=True, S=S), False, False, 0); self.o.pack_start(text(body, 13, S=S, color="#d8d8dc", width=320), False, False, 0)
        row = Gtk.Box(spacing=int(8 * S)); skip = Gtk.Button(label="Skip"); skip.connect("clicked", lambda *_: self.finish()); row.pack_start(skip, False, False, 0)
        nxt = Gtk.Button(label="Done" if self.i == len(self.STEPS) - 1 else "Next"); nxt.get_style_context().add_class("suggested-action"); nxt.connect("clicked", lambda *_: self.next()); row.pack_end(nxt, False, False, 0)
        if self.i == len(self.STEPS) - 1: skip.hide(); skip.set_no_show_all(True)
        self.o.pack_start(row, False, False, 0); self.show_all(); self.resize(1, 1); GLib.idle_add(self.place, anchor)
    def place(self, anchor):
        w, h = self.get_size(); g = int(14 * self.S); W, H = self.shell.W, self.shell.H
        st = getattr(self.shell.bar, anchor) if anchor else None
        if st is None: x, y = (W - w) // 2, (H - h) // 2
        else:
            sx, sy = st.get_position(); sw, sh = st.get_size(); sx -= ORIGIN[0]; sy -= ORIGIN[1]
            if st.side: x, y = {"right": (sx - w - g, sy), "left": (sx + sw + g, sy), "bottom": (sx, sy - h - g)}.get(EDGE, (sx, sy + sh + g))
            else: x, y = min(max(g, sx + (sw - w) // 2 if st.anchor == "center" else sx if st.anchor == "left" else sx + sw - w), W - w - g), sy + sh + g
        self.move(ORIGIN[0] + max(g, x), ORIGIN[1] + max(g, min(y, H - h - g))); return False
    def next(self):
        self.i += 1
        if self.i >= len(self.STEPS): self.finish()
        else: self.show_step()
    def finish(self): conf_set(toured=True); self.destroy()
class Bar:
    """The pills from Homescreen.png (three along the top, desks and the dock down the right edge) plus a 1-pixel dock window
    that reserves the top pills' space, so maximised windows sit below them."""
    def __init__(self, W, H, S):
        self.S = S; self.W = W; self.left = Strip(S, W, "left"); self.center = Strip(S, W, "center"); self.right = Strip(S, W, "right")
        L = H if EDGE in ("left", "right") else W
        self.desks = Strip(S, W, "side", top=int(L * .21), H=H); self.dock = Strip(S, W, "side", top=int(L * .36), H=H); self.strips = [self.left, self.center, self.right, self.desks, self.dock]
        self.L = H if EDGE in ("left", "right") else W
        for st in (self.desks, self.dock): st.connect("size-allocate", lambda *_: self._stack())   # desks then dock, centred along the edge together
        self.h = self.left.h + int(2 * GAP * S); self.y = 0
        self.strut = Gtk.Window(); self.strut.set_type_hint(Gdk.WindowTypeHint.DOCK); self.strut.set_decorated(False); self.strut.set_skip_taskbar_hint(True); self.strut.set_skip_pager_hint(True); self.strut.stick()
        v = self.strut.get_screen().get_rgba_visual()
        if v: self.strut.set_visual(v)
        self.strut.set_app_paintable(True); self.strut.connect("draw", lambda w_, cr: (cr.set_source_rgba(0, 0, 0, 0), cr.set_operator(cairo.OPERATOR_SOURCE), cr.paint(), True)[-1]); self.strut.set_default_size(1, 1); self.strut.move(*ORIGIN); self.strut.set_accept_focus(False)
        self.reserve_on = None; self.strut.connect("realize", lambda *_: self.reserve(True)); self.strut.show()
    def adapt(self):
        """Adaptive glass: each pill samples a thin band of the screen right beside it and tints itself to match, darker over
        bright content and clearer over dark content, so it stays readable on any wallpaper or window."""
        st_ = AQ.settings()
        if st_.get("increase_contrast") or st_.get("reduce_transparency") or not st_.get("adaptive_glass", True) or PF.current() != "full": return True
        base = AQ.bar_alpha(st_); r, g, b = AQ.rgb(st_["accent"]) if st_.get("tint_accent") else (8, 9, 12); root = Gdk.get_default_root_window(); band = int(8 * self.S)
        for st in self.strips:
            if not st.get_visible() or st.off > .5 or not st.get_window(): continue
            (x, y), (w, h) = st.get_position(), st.get_size()
            area = {"right": (x - band - 3, y, band, h), "left": (x + w + 3, y, band, h), "bottom": (x, y - band - 3, w, band)}.get(EDGE, (x, y + h + 3, w, band)) if st.side else (x, max(0, y + h + 3), w, band)
            pb = Gdk.pixbuf_get_from_window(root, *area) if area[2] > 0 and area[3] > 0 else None
            if pb is None: continue
            px, n, step = pb.get_pixels(), pb.get_n_channels(), max(1, (pb.get_width() * pb.get_height()) // 400)
            lum = [(.2126 * px[i] + .7152 * px[i + 1] + .0722 * px[i + 2]) / 255 for i in range(0, len(px) - n + 1, n * step)]
            a = round(min(.72, max(.24, base - .14 + .40 * (sum(lum) / len(lum)))), 2) if lum else base
            if abs(a - getattr(st, "_tint", -1)) < .03: continue
            st._tint = a; prov = st.__dict__.setdefault("_prov", Gtk.CssProvider())
            prov.load_from_data(f".aq-strip {{ background-color: rgba({r},{g},{b},{a}); transition: background-color 700ms ease; }}".encode())
            ctx = st.get_child().get_style_context()
            if not getattr(st, "_prov_on", False): ctx.add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 5); st._prov_on = True
        return True
    def _stack(self):
        n = (lambda st: st.get_allocated_height() if st.vert else st.get_allocated_width()); g = int(GAP * self.S)
        a = max(g, (self.L - n(self.desks) - g - n(self.dock)) // 2); b = a + n(self.desks) + g
        for st, t in ((self.desks, a), (self.dock, b)):
            if t != st.top: st.top = t; st.place()
    def show_all(self):
        for s in self.strips: s.show_all()
    def raise_(self):
        for s in self.strips:
            if s.get_window(): s.get_window().raise_()
    def reserve(self, on):
        if on == self.reserve_on or not self.strut.get_window(): return
        self.reserve_on = on; xid = self.strut.get_window().get_xid(); H = self.h if on else 0
        subprocess.Popen(["xprop", "-id", str(xid), "-f", "_NET_WM_STRUT_PARTIAL", "32c", "-set", "_NET_WM_STRUT_PARTIAL", f"0,0,{ORIGIN[1] + H if on else 0},0,0,0,0,0,{ORIGIN[0]},{ORIGIN[0] + self.W - 1},0,0"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.Popen(["xprop", "-id", str(xid), "-f", "_NET_WM_STRUT", "32c", "-set", "_NET_WM_STRUT", f"0,0,{ORIGIN[1] + H if on else 0},0"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def slide_to(self, shown, only=None):
        """Slides the pills in or out over about a quarter of a second. only: show just these (a peek at one edge); the rest stay away."""
        t0 = time.monotonic(); self.y = 0 if shown else -1
        start = {st: st.off for st in self.strips}; target = {st: 0.0 if shown and (only is None or st in only) else 1.0 for st in self.strips}
        if getattr(self, "_anim", None): GLib.source_remove(self._anim)
        def step():
            k = min(1, (time.monotonic() - t0) / .26) if ANIMATE else 1; e = 1 - (1 - k) ** 3
            for st in self.strips: st.off = start[st] + (target[st] - start[st]) * e; st.place()
            if k >= 1: self._anim = None; return False
            return True
        self._anim = GLib.timeout_add(12, step)
class StartMenu(Gtk.Window):
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.POPUP); self.shell = shell; S = shell.S; self.S = S; self.set_decorated(False); self.set_skip_taskbar_hint(True); self.set_keep_above(True); self.set_type_hint(Gdk.WindowTypeHint.UTILITY); self.stick(); self.set_default_size(int(600 * S), int(700 * S)); self.move(int(GAP * S), int((BAR_H + 2 * GAP) * S)); AQ.glass_window(self, radius=int(RADIUS * S))
        o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(10 * S)); self.add(framed("aq-panel", o, 18 * S))
        self.search = Gtk.SearchEntry(); self.search.get_style_context().add_class("aq-search"); self.search.set_placeholder_text("Search"); self.search.connect("search-changed", self.refresh); self.search.connect("activate", self.first); upper = Gtk.Box(spacing=int(6 * S)); left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(10 * S)); left.pack_start(self.search, False, False, 0)
        self.story = self.story_card(); left.pack_start(self.story, False, False, 0); upper.pack_start(left, True, True, 0)
        self.show_col = ShowColumn(S, lambda: shell.start_btn if hasattr(shell, "start_btn") else None, lambda: shell.toggle_desks()); upper.pack_start(self.show_col, False, False, 0); o.pack_start(upper, False, False, 0)
        sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); sc.add(self.list); o.pack_start(sc, True, True, 0)
        foot = Gtk.Box(spacing=int(4 * S)); foot.get_style_context().add_class("aq-foot"); user = os.environ.get("USER", ""); ub = self.btn(os.path.expanduser("~/.face") if os.path.exists(os.path.expanduser("~/.face")) else "avatar-default", user, lambda: launch("trident-settings --page accounts")); foot.pack_start(ub, False, False, 0)
        for icon, lbl, fn in (("system-lock-screen", "Lock", lambda: launch("dm-tool lock")), ("system-users", "Switch user (your apps stay open)", lambda: launch("dm-tool switch-to-greeter")), ("weather-clear-night", "Sleep", lambda: launch(["/usr/lib/mercury/power", "suspend"])), ("system-log-out", "Log out", lambda: self.shell.logout()), ("system-reboot", "Restart", lambda: self.shell.confirm_power("reboot")), ("system-shutdown", "Shut down", lambda: self.shell.confirm_power("poweroff"))):
            foot.pack_end(self.btn(icon, None, fn, tip=lbl), False, False, 0)
        o.pack_start(foot, False, False, 0); self.apps = []; self.connect("key-press-event", self.key); self.search_seq = 0
        # An unmanaged window: the window manager can't re-place it, so it always opens under the start button.
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK); self.connect("button-press-event", self.outside); self.seat = Gdk.Display.get_default().get_default_seat()
    def outside(self, w, e):
        ww, wh = self.get_size()
        if e.window.get_effective_toplevel() != self.get_window() or not (0 <= e.x < ww and 0 <= e.y < wh): self.hide(); return True
        return False
    def hide(self):
        try: self.seat.ungrab()
        except Exception: pass
        if getattr(self, "_closing", False) or not self.get_visible(): return
        if isinstance(getattr(self, "beside", None), SideStart): self.beside.retract()
        self._closing = True; AQ.fade_out(self, lambda: (Gtk.Window.hide(self), setattr(self, "_closing", False)), dy=-int(12 * self.S))
    def key(self, w, e):
        if e.keyval == Gdk.KEY_Escape: self.hide(); return True
        if e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter): self.first(); return True
        return False
    def btn(self, icon, label, fn, tip=None):
        b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); r = Gtk.Box(spacing=int(10 * self.S)); r.set_margin_start(6); r.set_margin_end(6); r.set_margin_top(4); r.set_margin_bottom(4); sz = int(22 * self.S)
        if icon: 
            im = Gtk.Image(); 
            if icon.startswith("/"):
                try: im.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(icon, sz, sz, True))
                except GLib.Error: pass
            else: im.set_from_pixbuf(AQ.tinted_icon(Gio.ThemedIcon.new(icon), sz))
            r.pack_start(im, False, False, 0)
        if label: r.pack_start(text(label, 15, S=self.S), False, False, 0)
        b.add(r); b.connect("clicked", lambda *_: (self.hide(), fn())); 
        if tip: b.set_tooltip_text(tip)
        return b
    def load_apps(self):
        self.apps = sorted([a for a in Gio.AppInfo.get_all() if a.should_show()], key=lambda a: a.get_display_name().lower())
    def by_id(self, aid): return next((a for a in self.apps if a.get_id() == aid), None)
    def app_button(self, a):
        b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); r = Gtk.Box(spacing=int(12 * self.S)); r.set_margin_start(6); r.set_margin_end(6); r.set_margin_top(5); r.set_margin_bottom(5); im = Gtk.Image.new_from_pixbuf(AQ.tinted_icon(a.get_icon(), int(20 * self.S))); r.pack_start(im, False, False, 0); r.pack_start(text(a.get_display_name(), 14, S=self.S), False, False, 0); b.add(r)
        def go(*_): self.hide(); self.shell.usage.hit(a.get_id()); a.launch([], None)
        b.connect("clicked", go); b.connect("button-press-event", lambda _b, e: (self.shell.app_menu(e, a, [], before=self.hide), True)[1] if e.button == 3 else False); b.app = a; return b
    def heading(self, s): l = text(s, 15, S=self.S, bold=True, color="#f5f5f7"); l.set_margin_top(int(8 * self.S)); l.set_margin_start(int(8 * self.S)); return l
    def file_tile(self, path):
        """A recent file as a tile: its type's icon and its name; opens with the default app."""
        S = self.S; b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.get_style_context().add_class("lp-tile"); b.set_size_request(int(104 * S), int(118 * S)); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(6 * S))
        ct, _ = Gio.content_type_guess(path, None); v.pack_start(Gtk.Image.new_from_pixbuf(AQ.tinted_icon(Gio.content_type_get_icon(ct), int(46 * S))), False, False, 0)
        l = Gtk.Label(); l.set_markup(f"<span size='small'>{GLib.markup_escape_text(os.path.basename(path))}</span>"); l.set_ellipsize(Pango.EllipsizeMode.MIDDLE); l.set_max_width_chars(13); v.pack_start(l, False, False, 0); b.add(v); b.set_tooltip_text(path)
        b.connect("clicked", lambda *_: (self.hide(), launch("xdg-open " + shlex.quote(path)))); return b
    def recent_files(self, n):
        try: items = Gtk.RecentManager.get_default().get_items()
        except Exception: return []
        items = sorted((i for i in items if i.get_uri().startswith("file://")), key=lambda i: -i.get_modified())
        out = []
        for i in items:
            p = GLib.filename_from_uri(i.get_uri())[0]
            if os.path.exists(p) and p not in out: out.append(p)
            if len(out) >= n: break
        return out
    def story_card(self):
        """Story of the day: Wikipedia's featured article (Wikimedia's public feed), fetched once a day. Off in Settings."""
        S = self.S; card = Gtk.Button(); card.get_style_context().add_class("aq-story"); card.set_no_show_all(True)
        h = Gtk.Box(spacing=int(14 * S)); self.story_img = Gtk.Image(); h.pack_start(self.story_img, False, False, 0)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(3 * S)); v.set_valign(Gtk.Align.CENTER); self.story_kick = text("Story of the day", 11, S=S, bold=True, color="#9fc6ff"); self.story_title = Gtk.Label(xalign=0); self.story_title.set_ellipsize(Pango.EllipsizeMode.END)
        self.story_text = Gtk.Label(xalign=0); self.story_text.set_line_wrap(True); self.story_text.set_lines(2); self.story_text.set_ellipsize(Pango.EllipsizeMode.END); self.story_text.get_style_context().add_class("dim-label")
        for w in (self.story_kick, self.story_title, self.story_text): v.pack_start(w, False, False, 0)
        h.pack_start(v, True, True, 0); h.show_all(); card.add(h); card.connect("clicked", lambda *_: getattr(self, "story_url", None) and (self.hide(), launch("xdg-open " + shlex.quote(self.story_url)))); return card
    def load_story(self):
        if not conf().get("start_story", True): self.story.hide(); return
        path = os.path.expanduser("~/.cache/mercury/story.json"); today = datetime.date.today().isoformat()
        def fetch():
            try:
                d = json.load(open(path))
                if d.get("date") == today: return d
            except (OSError, ValueError): pass
            import urllib.request
            os.makedirs(os.path.dirname(path), exist_ok=True); ua = {"User-Agent": "Mercury-Trident/1.0 (start menu)"}
            j = json.load(urllib.request.urlopen(urllib.request.Request("https://api.wikimedia.org/feed/v1/wikipedia/en/featured/" + today.replace("-", "/"), headers=ua), timeout=8))
            t = j.get("tfa") or ((j.get("mostread") or {}).get("articles") or [None])[0]
            if not t: return None
            img = None; th = (t.get("thumbnail") or {}).get("source")
            if th:
                img = os.path.expanduser("~/.cache/mercury/story-img"); open(img, "wb").write(urllib.request.urlopen(urllib.request.Request(th, headers=ua), timeout=8).read())
            d = dict(date=today, title=t["titles"]["normalized"], text=t.get("extract", ""), url=t["content_urls"]["desktop"]["page"], img=img)
            json.dump(d, open(path, "w")); return d
        def show(d):
            if not d: return
            S = self.S; self.story_url = d["url"]; self.story_title.set_markup(f"<b>{GLib.markup_escape_text(d['title'])}</b>"); self.story_text.set_text(d["text"])
            try: pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(d["img"], int(64 * S), int(64 * S), True) if d.get("img") else None
            except GLib.Error: pb = None
            if pb: self.story_img.set_from_pixbuf(pb); self.story_img.show()
            else: self.story_img.hide()
            self.story.show()
        run_async(fetch, show, lambda e: print("story of the day:", e, file=sys.stderr))
    def fill(self, widgets):
        for c in self.list.get_children(): self.list.remove(c)
        for w in widgets: self.list.pack_start(w, False, False, 0)
        self.list.show_all()
    def first(self, *_):
        for c in self.list.get_children():
            if isinstance(c, Gtk.FlowBox) and c.get_children(): c.get_children()[0].get_child().clicked(); return
            if isinstance(c, Gtk.Button): c.clicked(); return
    def tile(self, a):
        """A Launchpad tile: a big icon with the name underneath."""
        S = self.S; b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.get_style_context().add_class("lp-tile"); b.set_size_request(int(104 * S), int(118 * S)); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(6 * S)); v.set_valign(Gtk.Align.START)
        v.pack_start(Gtk.Image.new_from_pixbuf(AQ.tinted_icon(a.get_icon(), int(46 * S))), False, False, 0)
        l = Gtk.Label(); l.set_markup(f"<span size='small'>{GLib.markup_escape_text(a.get_display_name())}</span>"); l.set_justify(Gtk.Justification.CENTER); l.set_line_wrap(True); l.set_lines(2); l.set_ellipsize(Pango.EllipsizeMode.END); l.set_max_width_chars(13); v.pack_start(l, False, False, 0); b.add(v); b.set_tooltip_text(a.get_display_name())
        def go(*_): self.hide(); self.shell.usage.hit(a.get_id()); a.launch([], Gdk.Display.get_default().get_app_launch_context())
        b.connect("clicked", go); b.connect("button-press-event", lambda _b, e: (self.shell.app_menu(e, a, [], before=self.hide), True)[1] if e.button == 3 else False); b.app = a; return b
    def grid(self, apps):
        fb = Gtk.FlowBox(); fb.set_selection_mode(Gtk.SelectionMode.NONE); fb.set_homogeneous(True); fb.set_min_children_per_line(5); fb.set_max_children_per_line(5); fb.set_column_spacing(int(2 * self.S)); fb.set_row_spacing(int(6 * self.S))
        for a in apps: fb.add(self.tile(a))
        return fb
    def refresh(self, *_):
        q = self.search.get_text().strip().lower(); self.search_seq += 1
        if q:
            hits = [a for a in self.apps if q in a.get_display_name().lower() or q in (a.get_description() or "").lower() or q in (a.get_id() or "").lower()]
            out = ([self.heading("Apps"), self.grid(hits[:12])] if hits else [])
            self.file_head = self.heading("Files"); out.append(self.file_head); self.fill(out); seq = self.search_seq
            if len(q) >= 2:
                from mercury.paths import search_tree
                run_async(lambda: search_tree(os.path.expanduser("~"), q, limit=40000, exact=False, hidden=False)[:12], lambda r: self.show_files(seq, r))
            return
        out = []
        if conf().get("start_recommended", True):
            rec = [x for x in (self.by_id(a) for a in self.shell.usage.recent(3)) if x]; files = self.recent_files(5 - len(rec))
            if rec or files:
                fb = self.grid([]); [fb.add(self.tile(a)) for a in rec]; [fb.add(self.file_tile(p)) for p in files]; out += [self.heading("Recommended"), fb]
        from trident import quicksilver_link as QL
        ho = QL.handoff()
        if ho: out += [self.heading("Continue browsing")] + [self.btn("quicksilver", f"{t[:48]}  ·  {where}", lambda u=u: QL.open_url(u), tip=u) for t, u, where in ho]
        out += [self.heading("All apps"), self.grid(self.apps)]; self.fill(out)
    def show_files(self, seq, res):
        if seq != self.search_seq: return
        out = list(self.list.get_children())
        for p in res:
            b = self.btn("text-x-generic" if not os.path.isdir(p) else "folder", os.path.basename(p), lambda p=p: launch("xdg-open " + shlex.quote(p)), tip=p); self.list.pack_start(b, False, False, 0)
        if not res: self.list.pack_start(text("No matching files", 13, S=self.S, color="#a8a8a4"), False, False, 0)
        self.list.show_all()
    def toggle(self, beside=None):
        """beside: the dock's start button on the right edge; the menu then opens to its left instead of under the top bar."""
        if self.get_visible(): self.hide(); return
        self.load_apps(); self.search.set_text(""); self.refresh(); self.load_story(); self.show_all()
        if beside is not None and beside.get_window():
            _o, bx, by = beside.get_window().get_origin(); a = beside.get_allocation(); w, h = self.get_size(); mon = Gdk.Display.get_default().get_monitor_at_window(beside.get_window()).get_geometry(); g = int(GAP * self.S)
            top = beside.get_toplevel().get_window(); ty = top.get_origin()[2] if top else by + a.y   # the menu's top lines up with the side bar's
            tx = top.get_origin()[1] if top else bx + a.x   # a clear gap from the side bar, not just from the trident
            tw, th = (top.get_width(), top.get_height()) if top else (a.width, a.height); cy = min(max(mon.y + g, ty), mon.y + mon.height - h - g); cx = min(max(mon.x + g, tx), mon.x + mon.width - w - g)
            at = {"right": (max(mon.x + g, tx - w - g), cy), "left": (tx + tw + g, cy), "bottom": (cx, ty - h - g)}.get(EDGE, (cx, ty + th + g)); dy = 0
        else: at = (ORIGIN[0] + int(GAP * self.S), ORIGIN[1] + int((BAR_H + 2 * GAP) * self.S)); dy = -int(14 * self.S)
        self.move(*at); self.search.grab_focus(); AQ.fade_in(self, dy=dy, at=at); self.beside = beside
        if isinstance(beside, SideStart): beside.on_reached = self.show_col.queue_draw; beside.poke_into(at[0] + self.get_size()[0])
        GLib.timeout_add(60, lambda: (self.seat.grab(self.get_window(), Gdk.SeatCapabilities.ALL, True, None, None, None, None) if self.get_visible() else None, False)[1])
def first_ink_col(pb):
    """The first column with visible pixels: where a picture's drawing really starts."""
    px, rs, n = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
    return next((x for x in range(pb.get_width()) if any(px[y * rs + x * n + 3] > 40 for y in range(pb.get_height()))), 0)
class ShowColumn(Gtk.DrawingArea):
    """SHO in Start's right edge, lying on its side under the head of the trident that reaches in from the side bar, so it
    reads upward S-H-O and the trident is the W. The letters' tops line up with the prong tips. Clicking shows or hides the desks."""
    def __init__(self, S, side, click):
        super().__init__(); self.S = S; self.side = side; self.hover = False
        self.lay = self.create_pango_layout("SHO"); self.lay.set_font_description(Pango.FontDescription(f"Mercury UI Bold {max(8, int(19 * S * pt()))}"))
        self.ink = self.lay.get_pixel_extents()[0]; self.set_size_request(int(34 * S), -1); self.set_tooltip_text("Show or hide the desks")
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK); self.connect("draw", self.draw)
        self.connect("button-release-event", lambda w, e: (click(), True)[1] if e.button == 1 else False)
        for sig, on in (("enter-notify-event", True), ("leave-notify-event", False)): self.connect(sig, lambda *_, on=on: (setattr(self, "hover", on), self.queue_draw()))
    def draw(self, w, cr):
        head = getattr(self.side(), "head_at", None); win = self.get_window()
        if not head or not win: return False
        ox, oy = win.get_origin()[1:]; tip, bottom = head[0] - ox, head[1] - oy; ink = self.ink
        cr.translate(tip - ink.y, bottom + int(3 * self.S) + ink.x + ink.width); cr.rotate(-math.pi / 2)
        cr.set_source_rgba(1, 1, 1, 1.0 if self.hover else .95); PangoCairo.show_layout(cr, self.lay); return False
class SideStart(Gtk.DrawingArea):
    """Start on the side bar: the trident lying on its side, prongs pointing into the screen, its stalk running to the bar's
    edge. Opening Start pushes it out: the stalk grows and the head reaches into the menu."""
    def __init__(self, S, px, click, tip):
        super().__init__(); self.S = S; self.px = px; self.click = click; self.poke = None; self.hover = False
        self.set_size_request(int((px + 14) * S), int((px + 14) * S)); self.set_tooltip_text(tip); self.set_halign(Gtk.Align.FILL)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.draw); self.connect("button-release-event", lambda w, e: (self.click(), True)[1] if e.button == 1 else False)
        self.connect("enter-notify-event", lambda *_: (setattr(self, "hover", True), self.queue_draw())); self.connect("leave-notify-event", lambda *_: (setattr(self, "hover", False), self.queue_draw()))
    def colour(self, pb):
        col = AQ.settings()["icon_color"]; return AQ.recolor(pb, "#ffffff" if col == "original" else col)
    def head(self): return int(self.px * self.S * 231 / 212)   # the upright trident's height = its length lying down
    def right_edge(self):
        """x of the bar's inner rim, in this widget's coordinates: the stalk ends there."""
        top = self.get_toplevel(); xy = self.translate_coordinates(top, 0, 0)
        return (top.get_allocated_width() - (xy[0] if xy else 0)) - max(2, int(3 * self.S))
    def pixbuf(self, length):
        h0 = self.head()
        if EDGE == "right": return self.colour(long_trident("trident-outline.png", h0, max(0, length - h0), sideways=True))
        turn = {"left": GdkPixbuf.PixbufRotation.CLOCKWISE, "top": GdkPixbuf.PixbufRotation.UPSIDEDOWN, "bottom": GdkPixbuf.PixbufRotation.NONE}[EDGE]
        return self.colour(long_trident("trident-outline.png", h0, max(0, length - h0)).rotate_simple(turn))
    def draw(self, w, cr):
        """The prongs point away from the bar's edge, into the screen, and the stalk runs back to the bar's rim."""
        if self.poke: return False   # the trident is out, drawn by the poke window
        a = self.get_allocation(); i = int(6 * self.S)
        if EDGE == "right": pb = self.pixbuf(self.right_edge() - i); x, y = i, (a.height - pb.get_height()) / 2
        else:
            top = self.get_toplevel(); xy = self.translate_coordinates(top, 0, 0) or (0, 0); r = max(2, int(3 * self.S))
            if EDGE == "left": pb = self.pixbuf(a.width - i + xy[0] - r); x, y = a.width - i - pb.get_width(), (a.height - pb.get_height()) / 2
            elif EDGE == "top": pb = self.pixbuf(a.height - i + xy[1] - r); x, y = (a.width - pb.get_width()) / 2, a.height - i - pb.get_height()
            else: pb = self.pixbuf(top.get_allocated_height() - xy[1] - r - i); x, y = (a.width - pb.get_width()) / 2, i
        Gdk.cairo_set_source_pixbuf(cr, pb, x, y); cr.paint_with_alpha(1.0 if self.hover else .95)
        return False
    def poke_into(self, menu_right):
        """Slide the head into the menu that just opened at x = menu_right (root coordinates)."""
        win = self.get_window()
        if EDGE != "right" or not win or not self.get_screen().is_composited(): return
        _o, rx, ry = win.get_origin(); a = self.get_allocation(); x0 = rx + int(6 * self.S); end = rx + self.right_edge()
        reach = x0 - (menu_right - int(46 * self.S))   # how far the head travels into the menu
        if reach <= 0: return
        p = Gtk.Window(type=Gtk.WindowType.POPUP); p.set_app_paintable(True); v = p.get_screen().get_rgba_visual()
        if v: p.set_visual(v)
        hh = self.pixbuf(end - x0).get_height(); p.move(x0 - reach, ry + (a.height - hh) // 2); self.head_at = (x0 - reach + first_ink_col(self.pixbuf(end - x0 + reach)), ry + (a.height + hh) // 2); p.set_default_size(end - x0 + reach, hh); p.resize(end - x0 + reach, hh)
        st = {"t": 0.0, "dir": 1, "start": GLib.get_monotonic_time()}; self.poke = p; self.queue_draw()
        def draw(_w, cr):
            cr.set_operator(cairo.OPERATOR_SOURCE); cr.set_source_rgba(0, 0, 0, 0); cr.paint(); cr.set_operator(cairo.OPERATOR_OVER)
            e = 1 - (1 - st["t"]) ** 3; length = int(end - x0 + reach * e); pb = self.pixbuf(length)
            Gdk.cairo_set_source_pixbuf(cr, pb, (end - x0 + reach) - length, 0); cr.paint()
        def tick():
            if self.poke is not p: return False
            el = (GLib.get_monotonic_time() - st["start"]) / 1000 / (220 if st["dir"] > 0 else 160); t = min(1.0, el) if st["dir"] > 0 else max(0.0, 1 - el)
            st["t"] = t; p.queue_draw()
            if st["dir"] < 0 and t <= 0: self.poke = None; p.destroy(); self.queue_draw(); return False
            if st["dir"] > 0 and t >= 1: self.get_toplevel() and getattr(self, "on_reached", None) and self.on_reached(); return False
            return True
        p.connect("draw", draw); p.connect("realize", lambda *_: p.input_shape_combine_region(cairo.Region())); p.show(); GLib.timeout_add(16, tick)
        self._poke_state = (st, tick)
    def retract(self):
        if not self.poke: return
        st, tick = self._poke_state; st["dir"] = -1; st["start"] = GLib.get_monotonic_time(); GLib.timeout_add(16, tick)
class ShakeCursor:
    """Shake the mouse to find it: a few quick left-right swings show a big pointer there for a moment."""
    def __init__(self, S):
        self.S = S; self.pts = []; self.win = None; self.t0 = 0; self.dev = Gdk.Display.get_default().get_default_seat().get_pointer()
        GLib.timeout_add(25, self.poll)
    def poll(self):
        _s, x, y = self.dev.get_position(); now = time.monotonic(); self.pts.append((now, x, y)); self.pts = [p for p in self.pts if now - p[0] < .6]
        if self.win is None and len(self.pts) > 6:
            dx = [d for d in (b[1] - a[1] for a, b in zip(self.pts, self.pts[1:])) if abs(d) > 4]; dist = sum(abs(d) for d in dx)
            turns = sum(1 for a, b in zip(dx, dx[1:]) if a * b < 0)
            span = max(p[1] for p in self.pts) - min(p[1] for p in self.pts)
            if turns >= 3 and dist > 900 * self.S and span < 600 * self.S: self.show()
        if self.win is not None: self.follow(x, y, now)
        return True
    def show(self):
        w = Gtk.Window(type=Gtk.WindowType.POPUP); w.set_app_paintable(True); v = w.get_screen().get_rgba_visual()
        if not v or not w.get_screen().is_composited(): return
        w.set_visual(v); self.size = int(140 * self.S); w.set_default_size(self.size, self.size); w.connect("draw", self.draw)
        w.connect("realize", lambda *_: w.input_shape_combine_region(cairo.Region())); self.win = w; self.t0 = time.monotonic(); self.k = 0; w.show()
    def follow(self, x, y, now):
        t = now - self.t0; k = min(1, t / .18) if t < .9 else max(0, 1 - (t - .9) / .25)
        if t > 1.15: self.win.destroy(); self.win = None; self.pts = []; return
        self.k = 1 - (1 - k) ** 3; self.win.move(int(x - 2), int(y - 2)); self.win.queue_draw()
    def draw(self, w, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE); cr.set_source_rgba(0, 0, 0, 0); cr.paint(); cr.set_operator(cairo.OPERATOR_OVER)
        z = (1 + 4 * self.k) * self.S * 1.1; cr.translate(2, 2); cr.scale(z, z)
        cr.move_to(0, 0); cr.line_to(0, 19); cr.line_to(4.6, 14.6); cr.line_to(8, 22); cr.line_to(11, 20.8); cr.line_to(7.7, 13.6); cr.line_to(13.6, 13.6); cr.close_path()
        cr.set_source_rgba(1, 1, 1, .97 * min(1, self.k * 1.5)); cr.fill_preserve(); cr.set_line_width(1.2); cr.set_source_rgba(0, 0, 0, .9 * min(1, self.k * 1.5)); cr.stroke()
class Spotlight(Gtk.Window):
    """Mercury+Space: one centred search bar for apps, files, settings pages and Mercury commands."""
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL); self.shell = shell; S = shell.S; self.S = S; self.set_decorated(False); self.set_skip_taskbar_hint(True); self.set_keep_above(True); self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_default_size(int(680 * S), -1); AQ.glass_window(self, radius=int(28 * S)); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(6 * S)); self.add(framed("aq-panel", o, 12 * S))
        self.e = Gtk.SearchEntry(); self.e.get_style_context().add_class("spot-entry"); self.e.set_placeholder_text("Spotlight: apps, files, settings, or a Mercury command"); o.pack_start(self.e, False, False, 0)
        self.res = Gtk.ListBox(); self.res.set_selection_mode(Gtk.SelectionMode.BROWSE); self.res.set_activate_on_single_click(True); o.pack_start(self.res, False, False, 0)
        self.e.connect("search-changed", self.search); self.e.connect("activate", lambda *_: self.go(self.res.get_selected_row() or self.res.get_row_at_index(0))); self.res.connect("row-activated", lambda _l, r: self.go(r))
        self.connect("key-press-event", self.key); self.connect("focus-out-event", lambda *_: (GLib.timeout_add(150, lambda: (self.hide() if not self.has_toplevel_focus() else None, False)[1]), False)[1]); self.seq = 0
    PAGES = ["personalization", "display", "sound", "network", "bluetooth", "devices", "storage", "applications", "accounts", "security", "privacy", "accessibility", "power", "updates", "system", "recovery", "developer"]
    def key(self, w, e):
        if e.keyval == Gdk.KEY_Escape: self.hide(); return True
        if e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter): self.first(); return True
        if e.keyval in (Gdk.KEY_Down, Gdk.KEY_Up):
            r = self.res.get_selected_row(); i = (r.get_index() if r else -1) + (1 if e.keyval == Gdk.KEY_Down else -1); n = self.res.get_row_at_index(max(0, i))
            if n: self.res.select_row(n)
            return True
        return False
    def row(self, gicon, title, sub, action):
        r = Gtk.ListBoxRow(); b = Gtk.Box(spacing=int(12 * self.S)); b.set_margin_start(8); b.set_margin_end(8); b.set_margin_top(5); b.set_margin_bottom(5)
        b.pack_start(Gtk.Image.new_from_pixbuf(AQ.tinted_icon(gicon, int(26 * self.S))), False, False, 0); l = Gtk.Label(xalign=0); l.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>" + (f"  <span foreground='#a9adb7'>{GLib.markup_escape_text(sub)}</span>" if sub else "")); l.set_ellipsize(Pango.EllipsizeMode.END); b.pack_start(l, True, True, 0); r.add(b); r.action = action; return r
    def search(self, *_):
        q = self.e.get_text().strip().lower(); self.seq += 1; seq = self.seq
        for c in self.res.get_children(): self.res.remove(c)
        if not q: self.res.hide(); self.resize(1, 1); return
        from trident.answers import answer
        ans = answer(self.e.get_text())   # instant answer on top; Enter copies the result
        if ans: self.res.add(self.row(Gio.ThemedIcon.new("accessories-calculator"), ans[0], "Enter to copy", lambda v=ans[1]: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(v.replace(",", ""), -1)))
        apps = [a for a in Gio.AppInfo.get_all() if a.should_show() and (q in a.get_display_name().lower() or q in (a.get_description() or "").lower())][:6]
        for a in apps: self.res.add(self.row(a.get_icon(), a.get_display_name(), "App", lambda a=a: (self.shell.usage.hit(a.get_id()), a.launch([], None))))
        from trident import quicksilver_link as QL
        for t, u, k in QL.search(q, 4): self.res.add(self.row(Gio.ThemedIcon.new("quicksilver"), t, f"Quicksilver {k.lower()} · {u[:60]}", lambda u=u: QL.open_url(u)))
        for pg in [p for p in self.PAGES if q in p][:3]: self.res.add(self.row(Gio.ThemedIcon.new("preferences-system"), f"{pg.capitalize()} settings", "Settings", lambda pg=pg: launch(f"trident-settings --page {pg}")))
        from mercury.engine import _plain_english
        if _plain_english(self.e.get_text()):   # a sentence goes to Mercury Assistant; first when nothing else matched
            ask = self.row(Gio.ThemedIcon.new("trident-assistant"), "Ask Mercury Assistant: " + self.e.get_text().strip(), "Answers on this computer, offline", lambda t=self.e.get_text().strip(): launch(["trident-assistant", "--query", t]))
            self.res.insert(ask, 0 if not (ans or apps) else -1)
        self.res.add(self.row(Gio.ThemedIcon.new("utilities-terminal"), self.e.get_text().strip(), "Run as a Mercury command in Terminal", lambda t=self.e.get_text().strip(): launch(["trident-terminal", "--run", t])))
        self.res.show_all(); self.res.select_row(self.res.get_row_at_index(0))
        if len(q) >= 2:
            from mercury.paths import search_tree
            def files(rs):
                if seq != self.seq: return
                for p in rs: self.res.add(self.row(Gio.ThemedIcon.new("folder" if os.path.isdir(p) else "text-x-generic"), os.path.basename(p), p.replace(os.path.expanduser("~"), "~", 1), lambda p=p: launch(["xdg-open", p])))
                self.res.show_all()
            run_async(lambda: search_tree(os.path.expanduser("~"), q, limit=30000, exact=False, hidden=False)[:6], files)
    def go(self, r):
        if r is None: return
        self.hide(); r.action()
    def toggle(self):
        if self.get_visible(): self.hide(); return
        self.e.set_text(""); self.res.hide(); self.show_all(); self.res.hide(); self.move(ORIGIN[0] + int((self.shell.W - 680 * self.S) / 2), ORIGIN[1] + int(self.shell.H * .22)); self.present(); self.e.grab_focus()
NOTIF_XML = """<node><interface name="org.freedesktop.Notifications">
<method name="GetCapabilities"><arg direction="out" type="as"/></method>
<method name="Notify"><arg direction="in" type="s"/><arg direction="in" type="u"/><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="as"/><arg direction="in" type="a{sv}"/><arg direction="in" type="i"/><arg direction="out" type="u"/></method>
<method name="CloseNotification"><arg direction="in" type="u"/></method>
<method name="GetServerInformation"><arg direction="out" type="s"/><arg direction="out" type="s"/><arg direction="out" type="s"/><arg direction="out" type="s"/></method>
<signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal><signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface></node>"""
class PlayPause(Gtk.DrawingArea):
    """The notch's one play+pause glyph from the design: a triangle and two bars. The half for the current state is bright."""
    def __init__(self, S):
        super().__init__(); self.S = S; self.playing = False; self.set_size_request(int(50 * S), int(36 * S)); self.connect("draw", self.draw)
    def set_playing(self, v):
        if v != self.playing: self.playing = v; self.queue_draw()
    def draw(self, w, cr):
        W, H = self.get_allocated_width(), self.get_allocated_height(); S = self.S * 1.2; h = 22 * S; y = (H - h) / 2; x = (W - 36 * S) / 2
        cr.set_source_rgba(1, 1, 1, 1 if self.playing else .5); cr.move_to(x, y); cr.line_to(x + 17 * S, y + h / 2); cr.line_to(x, y + h); cr.close_path(); cr.fill()
        cr.set_source_rgba(1, 1, 1, .5 if self.playing else 1)
        for bx in (x + 21 * S, x + 30 * S): cr.rectangle(bx, y + 1 * S, 6 * S, h - 2 * S); cr.fill()
class Shell:
    def __init__(self):
        first = not os.path.exists(CONF)
        pins = conf().get("pinned")
        if pins and "firefox-esr" in pins and not app_exists("firefox-esr"): conf_set(pinned=["quicksilver" if p == "firefox-esr" else p for p in pins])   # Firefox was replaced by Quicksilver
        g = main_monitor(); ORIGIN[:] = [g.x, g.y]; self.W, self.H, _ = screen_scale(); self.S = ui_scale(); apply_css(SHELL_CSS); AQ.install(); AQ.ONESHOT_MENUS = True; self.dnd = False; self.launching = {}; self.btns = {}; self.usage = Usage(); self.notes = []; self.nid = 0; self.popups = []
        self.desktop = Desktop(self); self.desktop.show_all(); self.walls = [Wall(m) for m in other_monitors()]; self.bar = Bar(self.W, self.H, self.S); GLib.timeout_add(900, self.bar.adapt)
        for st in self.bar.strips: st.on_menu = self.strip_menu
        self.menu = StartMenu(self); self.spotlight = Spotlight(self); self.shake = ShakeCursor(self.S) if conf().get("shake_cursor", True) else None
        self.wn = Wnck.Screen.get_default(); self.wn.force_update(); self._rt = None
        self.build_left(); self.build_center(); self.build_right(); self.build_desks(); self.bar.show_all(); self.hidden = False
        for sig in ("window-opened", "window-closed", "active-window-changed"): self.wn.connect(sig, lambda *_: self.queue_tasks())
        for sig in ("window-opened", "window-closed", "active-workspace-changed"): self.wn.connect(sig, lambda *_: GLib.timeout_add(250, self.retile))
        self.wn.connect("window-opened", lambda _s, w: w.connect("state-changed", lambda _w, ch, _n: ch & Wnck.WindowState.MINIMIZED and self.retile()))
        self.wn.connect("window-opened", lambda _s, w: w.connect("state-changed", lambda *_: self.queue_tasks()))
        for w in self.wn.get_windows(): w.connect("state-changed", lambda *_: self.queue_tasks())
        self.wn.connect("window-opened", lambda _s, w: self.watch_side(w))
        if self.desktop.video or any(getattr(x, "video", None) for x in self.walls):
            for sig in ("window-opened", "window-closed", "active-window-changed", "active-workspace-changed", "window-stacking-changed"): self.wn.connect(sig, self.video_check)
            self.wn.connect("window-opened", lambda _s, w: self.watch_video(w)); [self.watch_video(w) for w in self.wn.get_windows()]
        for w in self.wn.get_windows(): self.watch_side(w)
        AQ.watch(self.restyle)
        if "toured" not in conf():   # new accounts get the tour; accounts from before it existed are marked as seen
            if first: GLib.timeout_add_seconds(3, lambda: (Tour(self), False)[1])
            else: conf_set(toured=True)
        self.refresh_tasks(); self.clock_tick(); GLib.timeout_add_seconds(1, self.clock_tick); GLib.timeout_add_seconds(5, self.status_tick); self.status_tick(); self.mac_setup(); self.bus_setup(); self.hotkeys(); self.watch_conf()
    def queue_tasks(self):
        """Window events arrive in bursts; rebuild the bar once per burst."""
        if self._rt: return
        def go(): self._rt = None; self.refresh_tasks(); return False
        self._rt = GLib.timeout_add(40, go)
    def restyle(self):
        AQ.clear_icon_cache(); self.refresh_tasks(); self.menu.load_apps()
    # ---- fullscreen: the bar slides away and comes back when the pointer touches the top edge
    def fullscreen_check(self):
        act = self.wn.get_active_window()   # a maximised or fullscreen window gets the whole screen; the strips slide in from the top edge
        fs = bool(act and (act.is_fullscreen() or act.is_maximized()) and act.get_window_type() == Wnck.WindowType.NORMAL and not act.is_minimized() and self.on_main(act)) or conf().get("autohide_always", False)
        self.video_check()
        if fs and not self.hidden:
            self.hidden = True; self.bar.reserve(False); self.bar.slide_to(False)
            if not getattr(self, "_poll", None): self._poll = GLib.timeout_add(90, self.edge_poll)
        elif not fs and self.hidden:
            self.hidden = False; self.bar.reserve(True); self.bar.slide_to(True)
    def covered(self, x, y, w, h):
        """Whether windows on this desk hide all of this area: one maximised or full screen, or several together."""
        area = cairo.Region(cairo.RectangleInt(x, y, w, h)); ws = self.wn.get_active_workspace()
        for win in self.wn.get_windows_stacked():
            if win.is_minimized() or win.is_shaded() or win.get_window_type() not in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG) or (ws and not win.is_visible_on_workspace(ws)): continue
            gx, gy, gw, gh = win.get_geometry(); cx, cy = gx + gw // 2, gy + gh // 2
            if win.is_fullscreen() and x <= cx < x + w and y <= cy < y + h: return True
            area.subtract(cairo.RectangleInt(gx, gy, gw, gh))
            if area.is_empty(): return True
        return False
    def open_area(self):
        """The main monitor's wallpaper that windows can cover: below the space the top bars reserve and left of the side bar,
        where a wide window stops (see clear_side)."""
        try:
            m = Gdk.Display.get_default().get_monitor_at_point(ORIGIN[0] + 1, ORIGIN[1] + 1); top = max(ORIGIN[1], m.get_workarea().y * m.get_scale_factor())
            right = ORIGIN[0] + self.bar.desks.home()[0] - int(GAP * self.S)
        except Exception: return (ORIGIN[0], ORIGIN[1], self.W, self.H)
        return (ORIGIN[0], top, right - ORIGIN[0], ORIGIN[1] + self.H - top)
    def video_check(self, *_):
        """Video wallpapers pause while nobody can see them and play again as soon as any of the desktop shows."""
        vids = [(self.desktop.video, self.open_area())] + [(x.video, x.geom) for x in getattr(self, "walls", []) if getattr(x, "video", None)]
        if not any(v for v, _ in vids): return False
        act = self.wn.get_active_window(); full = bool(act and act.is_fullscreen())
        for v, g in vids:
            if v: v.hold("fullscreen", full); v.hold("covered", self.covered(*g))
        return False
    def watch_video(self, w):
        for sig in ("geometry-changed", "state-changed", "workspace-changed"): w.connect(sig, self.video_check)
    def on_main(self, win):
        x, y, w, h = win.get_geometry(); cx, cy = x + w // 2 - ORIGIN[0], y + h // 2 - ORIGIN[1]
        return 0 <= cx < self.W and 0 <= cy < self.H
    def edge_poll(self):
        if not self.hidden: self._poll = None; return False
        seat = Gdk.Display.get_default().get_default_seat(); _, x, y = seat.get_pointer().get_position()
        x -= ORIGIN[0]; y -= ORIGIN[1]
        if (y <= 1 or x >= self.W - 2) and 0 <= x < self.W and 0 <= y < self.H:
            def near(st):   # distance along the edge from the pointer to this pill
                hx, hy, hw, hh = st.home()
                return max(hy - y, 0, y - hy - hh) if st.side else max(hx - x, 0, x - hx - hw)
            edge = [st for st in self.bar.strips if st.side == (y > 1) and st.get_visible()]
            pick = min(edge, key=near) if edge else None
            if pick and pick.off > .5: self.bar.slide_to(True, only=[pick]); self.bar.raise_()
        elif y > self.bar.h + int(24 * self.S) and x < self.W - self.bar.h - int(24 * self.S) and self.bar.y >= 0 and not self.popups and not self.menu.get_visible(): self.bar.slide_to(False)
        return True
    def watch_conf(self):
        os.makedirs(os.path.dirname(CONF), exist_ok=True); f = Gio.File.new_for_path(CONF); self.mon = f.monitor(Gio.FileMonitorFlags.NONE, None); self.mon.connect("changed", lambda *_: GLib.timeout_add(200, self.apply_conf))
    def apply_conf(self):
        c = conf(); w = c.get("wallpaper")
        if w and w != getattr(self, "_wall", None):
            self._wall = w; self.desktop.set_wallpaper(w); [x.destroy() for x in self.walls]; self.walls = [Wall(m) for m in other_monitors()]
        self.desktop.icons(); self._t = self._d = None; self.clock_tick(); self.refresh_tasks(); return False
    def retile(self):
        """Tiling mode (Control Center): the windows on this desk share the screen, one large on the left and the rest stacked on the right.
        Runs when a window opens, closes, is minimised or the desk changes; turning it off leaves windows where they are."""
        if not conf().get("tiling"): return False
        ws = self.wn.get_active_workspace(); wins = [w for w in self.wn.get_windows() if w.get_window_type() == Wnck.WindowType.NORMAL and not w.is_minimized() and not w.is_skip_tasklist() and ws and w.is_visible_on_workspace(ws)]
        if not wins: return False
        a = Gdk.Display.get_default().get_primary_monitor().get_workarea(); g = int(10 * self.S); dock = int(78 * self.S)   # the dock on the right isn't a reserved edge, so leave it room here
        x0, y0, W, H = a.x + g, a.y + g, a.width - 2 * g - dock, a.height - 2 * g; n = len(wins); mw = W if n == 1 else W // 2
        boxes = [(x0, y0, mw, H)] + [(x0 + mw + g, y0 + i * (H + g) // (n - 1), W - mw - g, (H + g) // (n - 1) - g) for i in range(n - 1)]
        M = Wnck.WindowMoveResizeMask
        for w, (x, y, ww, hh) in zip(wins, boxes):
            if w.is_maximized(): w.unmaximize()
            w.set_geometry(Wnck.WindowGravity.STATIC, M.X | M.Y | M.WIDTH | M.HEIGHT, x, y, ww, hh)
        return False
    TITLES = {"org.vinegarhq.sober": "Roblox", "sober": "Roblox"}   # apps whose window title is their engine's name, not the game's
    def retitle(self, w):
        want = self.TITLES.get((w.get_class_group_name() or "").lower()) or self.TITLES.get((w.get_class_instance_name() or "").lower())
        if want and w.get_name() != want and (w.get_name() or "").lower() in ("sober", ""):
            for prop, fmt in (("_NET_WM_NAME", "8u"), ("WM_NAME", "8s")): subprocess.Popen(["xprop", "-id", str(w.get_xid()), "-f", prop, fmt, "-set", prop, want], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    def watch_side(self, w):
        self.retitle(w); w.connect("name-changed", lambda w_: self.retitle(w_))
        for sig in ("geometry-changed", "state-changed"): w.connect(sig, lambda w_, *_: GLib.timeout_add(60, lambda: (self.clear_side(w_), False)[1]))
        w.connect("state-changed", lambda w_, *_: self.max_to_full(w_)); self.max_to_full(w)
        GLib.timeout_add(300, lambda: (self.clear_side(w), False)[1])
    def max_to_full(self, w):
        """Maximise is full screen in Mercury: the maximise button, a title-bar double-click, Mercury+Up and apps that ask to
        be maximised all end in the same full screen, and the bars slide away for it (fullscreen_check)."""
        if w.get_window_type() == Wnck.WindowType.NORMAL and (w.is_maximized_horizontally() or w.is_maximized_vertically()) and not w.is_fullscreen():
            w.unmaximize(); w.set_fullscreen(True)
    def clear_side(self, w, settled=False):
        """The main monitor's right edge is often shared with another monitor, and X can't reserve space on a shared edge:
        a window an app opened wider than that would slide under the side bar, so it stops at the bar instead.
        Maximised and full-screen windows are never touched: the bars slide away for them (fullscreen_check), and a window
        covering the whole monitor without a frame is a game or video in full screen."""
        if EDGE != "right": return   # only the right edge can be shared with another monitor
        try:
            if w.get_window_type() != Wnck.WindowType.NORMAL or w.is_fullscreen() or w.is_minimized() or w.is_maximized_horizontally() or w.is_maximized_vertically(): return
            x, y, ww, hh = w.get_geometry(); sx = self.bar.desks.home()[0]; lim = ORIGIN[0] + sx - int(GAP * self.S)
        except Exception: return
        if not (ORIGIN[0] - 4 <= x < lim and x + ww > lim and ORIGIN[1] <= y < ORIGIN[1] + self.H): return
        if ww < self.W * .9: return   # a window placed by hand is left where it is
        if x <= ORIGIN[0] and y <= ORIGIN[1] and ww >= self.W and hh >= self.H: return
        if not settled: GLib.timeout_add(400, lambda: (self.clear_side(w, True), False)[1]); return
        now = time.monotonic()
        tr = self.__dict__.setdefault("_trimmed", {})
        if now - tr.get(w.get_xid(), 0) < .4: return
        tr[w.get_xid()] = now; M = Wnck.WindowMoveResizeMask
        w.set_geometry(Wnck.WindowGravity.STATIC, M.X | M.WIDTH, ORIGIN[0], y, lim - ORIGIN[0], hh)
    def snap(self, side):
        """Mercury+Left/Right: the active window takes that half of the screen. Mercury+Up makes it full screen, Mercury+Down puts it back or minimises."""
        w = self.wn.get_active_window()
        if not w or w.get_window_type() != Wnck.WindowType.NORMAL: return
        if side == "up": w.set_fullscreen(True); return
        if side == "down": w.set_fullscreen(False) if w.is_fullscreen() else w.minimize(); return
        a = Gdk.Display.get_default().get_primary_monitor().get_workarea(); g = int(10 * self.S); W = a.width - 3 * g - int(78 * self.S); M = Wnck.WindowMoveResizeMask
        if w.is_fullscreen(): w.set_fullscreen(False)
        w.set_geometry(Wnck.WindowGravity.STATIC, M.X | M.Y | M.WIDTH | M.HEIGHT, a.x + g + (0 if side == "left" else W // 2 + g), a.y + g, W // 2, a.height - 2 * g)
    def super_tap(self):
        """The Mercury key opens the start menu when it is let go on its own, not when it is part of Mercury+E and the like."""
        if getattr(self, "_tap", False): return
        self._tap, self._combo = True, False; km = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
        def up():
            if km.get_modifier_state() & Gdk.ModifierType.MOD4_MASK: return True
            self._tap = False
            if not self._combo: self.menu.toggle(beside=getattr(self, "start_btn", None))
            return False
        GLib.timeout_add(30, up)
    def hotkeys(self):
        Keybinder.init()
        # Ctrl+R turns the screen (it also works in Merloader, the login screen and text screens). Settings can give Ctrl+R back to apps; Ctrl+Alt+R always works.
        Keybinder.bind("<Ctrl><Alt>r", lambda *_: rotate_next())
        Keybinder.bind("<Super>space", lambda *_: None if lockdown_on() else (setattr(self, "_combo", True), self.spotlight.toggle()))
        if conf().get("ctrl_r_rotates", True): Keybinder.bind("<Ctrl>r", lambda *_: rotate_next())
        on_screen_change(self.desktop, lambda: os.execv(sys.executable, [sys.executable, "-m", "trident.shell"]))
        # A compositor that starts or stops after the desktop did changes what glass can look like: draw everything again.
        t0 = time.monotonic(); self.desktop.get_screen().connect("composited-changed", lambda *_: os.execv(sys.executable, [sys.executable, "-m", "trident.shell"]) if time.monotonic() - t0 > 3 or True else None)
        for k, f in (("<Super>", self.super_tap), ("Super_L", self.super_tap), ("Print", lambda: launch("trident-screenshot")), ("<Ctrl><Shift>Escape", lambda: launch("trident-taskmanager")), ("<Super>e", lambda: launch("trident-files")), ("<Super>t", lambda: launch("trident-terminal")), ("<Super>l", lambda: launch("dm-tool lock")), ("<Ctrl>Up", self.mission), ("F3", self.mission), ("<Super>Tab", self.mission), ("<Ctrl>Print", lambda: launch(["/usr/lib/mercury/screen-record", "toggle"])), ("<Ctrl><Alt>Print", lambda: launch(["/usr/lib/mercury/instant-replay", "save"])), ("<Super><Alt>r", lambda: launch(["/usr/lib/mercury/screen-record", "toggle"])), ("<Super>a", lambda: launch("trident-assistant")), ("<Super>s", lambda: launch(["/usr/lib/mercury/snip", "area"])), ("<Super>Left", lambda: self.snap("left")), ("<Super>Right", lambda: self.snap("right")), ("<Super>Up", lambda: self.snap("up")), ("<Super>Down", lambda: self.snap("down")), ("<Super>g", lambda: (conf_set(tiling=not conf().get("tiling")), self.retile(), launch(["notify-send", "-a", "Mercury", "Tiling is " + ("on" if conf().get("tiling") else "off"), "Mercury+G switches it."]))), ("<Super>d", lambda: self.next_desk(1)), ("<Super><Shift>d", lambda: self.next_desk(-1))):
            if k.startswith("<Super>") and k != "<Super>": f = lambda f=f: (setattr(self, "_combo", True), f())
            Keybinder.bind(k, lambda _k, f=f: None if lockdown_on() else f())
        # Volume, brightness and media keys, each showing the glass bezel. Keybinder fails quietly on a keyboard without the key.
        for k, f in (("XF86AudioRaiseVolume", lambda: self.media_key("vol", "+5%")), ("XF86AudioLowerVolume", lambda: self.media_key("vol", "-5%")), ("XF86AudioMute", lambda: self.media_key("mute", "")),
                     ("XF86MonBrightnessUp", lambda: self.media_key("bri", "+5%")), ("XF86MonBrightnessDown", lambda: self.media_key("bri", "5%-")),
                     ("XF86AudioPlay", lambda: launch("playerctl play-pause")), ("XF86AudioPause", lambda: launch("playerctl pause")), ("XF86AudioNext", lambda: launch("playerctl next")), ("XF86AudioPrev", lambda: launch("playerctl previous"))):
            try: Keybinder.bind(k, lambda _k, f=f: f())
            except Exception: pass
        self.take_power_keys(); self.auto_lock()
        # Clipboard history (Mercury+V): the last 15 things copied, kept in memory only, so nothing copied is ever written to disk.
        self.clips = []; cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        def copied(_c, t):
            if t and t.strip() and len(t) < 200000: self.clips = ([t] + [x for x in self.clips if x != t])[:15]
        cb.connect("owner-change", lambda c, _e: c.request_text(copied))
        def clip_menu():
            w = Gtk.Window(title="Clipboard"); w.set_decorated(False); w.set_keep_above(True); w.set_skip_taskbar_hint(True); w.set_resizable(False); AQ.glass_window(w, radius=18)
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=12); v.set_size_request(380, -1); h = Gtk.Label(xalign=0); h.set_markup("<b>Clipboard</b>  <small>click one to copy it again</small>"); v.pack_start(h, False, False, 4)
            for t in self.clips:
                b = Gtk.Button(); b.get_style_context().add_class("cc-tile"); l = Gtk.Label(label=" ".join(t.split())[:160], xalign=0); l.set_line_wrap(True); l.set_lines(2); l.set_ellipsize(Pango.EllipsizeMode.END); l.set_max_width_chars(44); b.add(l)
                b.connect("clicked", lambda _b, t=t: (cb.set_text(t, -1), cb.store(), w.destroy())); v.pack_start(b, False, False, 0)
            if not self.clips: v.pack_start(Gtk.Label(label="Nothing copied yet.", xalign=0), False, False, 0)
            else: c = Gtk.Button(label="Clear history"); c.connect("clicked", lambda *_: (self.clips.clear(), w.destroy())); v.pack_start(c, False, False, 4)
            w.add(v); w.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and (w.destroy(), True)[1]); w.connect("focus-out-event", lambda *_: (w.destroy(), False)[1])
            _s, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()[:3]; w.move(max(8, x - 190), max(8, y - 40)); w.show_all(); w.present_with_time(Keybinder.get_current_event_time())
        def emoji():
            w = Gtk.Window(title="Emoji"); w.set_decorated(False); w.set_keep_above(True); w.set_skip_taskbar_hint(True); w.set_resizable(False); AQ.glass_window(w, radius=18); g = Gtk.Grid(margin=12, row_spacing=2, column_spacing=2)
            for n, ch in enumerate("😀😂🥹😊😍😘😎🤔😴😭😡🥳👍👎👏🙏💪👀🔥✨🎉❤️💔💯✅❌⚠️⭐☀️🌙☕🍕🎮🎵📷💻📁🔒💡🚀⏰✉️".replace("\ufe0f", "")):
                b = Gtk.Button(label=ch); b.get_style_context().add_class("cc-tile"); b.connect("clicked", lambda _b, ch=ch: (cb.set_text(ch, -1), cb.store(), w.destroy(), launch(["notify-send", "-a", "Mercury", "-t", "1500", f"{ch} copied", "Paste it with Ctrl+V."]))); g.attach(b, n % 8, n // 8, 1, 1)
            w.add(g); w.connect("key-press-event", lambda _w, e: e.keyval == Gdk.KEY_Escape and (w.destroy(), True)[1]); w.connect("focus-out-event", lambda *_: (w.destroy(), False)[1])
            _s, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()[:3]; w.move(max(8, x - 190), max(8, y - 40)); w.show_all(); w.present_with_time(Keybinder.get_current_event_time())
        Keybinder.bind("<Super>period", lambda *_: (setattr(self, "_combo", True), emoji()))
        Keybinder.bind("<Super>v", lambda *_: (setattr(self, "_combo", True), clip_menu()))
        MAC.grab_key("s", "ctrl+shift", lambda: launch(["/usr/lib/mercury/snip", "area"]))
    def trident_btn(self, px, click, tip):
        S = self.S; b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.set_tooltip_text(tip); b.set_size_request(int((px + 14) * S), int((px + 14) * S)); b.set_valign(Gtk.Align.CENTER); b.set_halign(Gtk.Align.CENTER)
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(asset("trident-small.png"), int(px * S), int(px * S), True); col = AQ.settings()["icon_color"]
        b.add(Gtk.Image.new_from_pixbuf(AQ.recolor(pb, "#ffffff" if col == "original" else col))); b.connect("clicked", lambda *_: click()); return b
    def build_left(self):
        """Top-left pill: the app in front in bold, then the desktop's own menus. Start lives on the side bar only."""
        S = self.S; box = self.bar.left.box
        ab = Gtk.Button(); ab.get_style_context().add_class("aq-btn"); ab.get_style_context().add_class("aq-menu"); ab.set_valign(Gtk.Align.CENTER); ab.set_tooltip_text("This app's menu"); hb = Gtk.Box(); ab.add(hb)
        self.app_img = Gtk.Image(); self.app_img.set_margin_start(int(4 * S)); hb.pack_start(self.app_img, False, False, 0)   # the app in front, where the trident used to be
        self.app_lbl = Gtk.Label(); self.app_lbl.set_margin_start(int(8 * S)); self.app_lbl.set_margin_end(int(10 * S)); hb.pack_start(self.app_lbl, False, False, 0)
        ab.connect("clicked", lambda b_: self.app_top_menu(b_)); box.pack_start(ab, False, False, 0)
        self.app_menus = Gtk.Box(spacing=0); box.pack_start(self.app_menus, False, False, 0); self.menu_btns = {}   # menus the app in front adds
        for name in ("Edit Taskbar", "Window", "View", "Tools", "Help"):
            b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.get_style_context().add_class("aq-menu"); l = Gtk.Label(); l.set_markup(mk(name, 15, S)); b.add(l); b.set_valign(Gtk.Align.CENTER)
            for f in (l.set_margin_start, l.set_margin_end): f(int(9 * S))
            for f in (l.set_margin_top, l.set_margin_bottom): f(int(5 * S))
            b.connect("clicked", lambda b_, n=name: self.top_menu(b_, n)); box.pack_start(b, False, False, 0); self.menu_btns[name] = b
        self.apply_topbar()
        self.tasks = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if EDGE in ("left", "right") else Gtk.Orientation.HORIZONTAL, spacing=int(4 * S)); self.tasks.set_halign(Gtk.Align.CENTER); self.tasks.set_valign(Gtk.Align.CENTER)
    TOP_MENUS = ("Edit Taskbar", "Window", "View", "Tools", "Help")
    def apply_topbar(self):
        hide = set(conf().get("topbar_hide", []))
        for n, b in self.menu_btns.items(): b.set_no_show_all(n in hide); b.set_visible(n not in hide)
        self.app_menus.set_visible("App menus" not in hide); self.bar.left.shrink()
    def front(self):
        act = self.wn.get_active_window()
        if not act or act.get_window_type() != Wnck.WindowType.NORMAL: return None, None
        return act, _app_for(act, {a.get_id(): a for a in Gio.AppInfo.get_all()})
    def topbar_defs(self, ai):
        """What an app adds to the top bar: /usr/share/mercury/topbar/<app>.json, then ~/.config/mercury/topbar/<app>.json.
        {"app": [items], "menus": {"Name": [items]}}; an item is {"label", "exec"} (a command line or a list), {"label", "action"}
        (one of the app's own desktop actions) or "-" for a line."""
        d = {"app": [], "menus": {}}
        if not ai: return d
        aid = ai.get_id()[:-8] if ai.get_id().endswith(".desktop") else ai.get_id()
        for base in ("/usr/share/mercury/topbar", os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mercury/topbar")):
            try: j = json.load(open(os.path.join(base, aid + ".json")))
            except (OSError, ValueError): continue
            d["app"] += [i for i in j.get("app", []) if i == "-" or isinstance(i, dict)]
            for n, items in (j.get("menus") or {}).items(): d["menus"].setdefault(str(n), []).extend(i for i in items if i == "-" or isinstance(i, dict))
        return d
    def menu_items(self, m, items, ai):
        for i in items:
            if i == "-": m.append(Gtk.SeparatorMenuItem()); continue
            it = Gtk.MenuItem(label=str(i.get("label", "")))
            if i.get("action") and ai and hasattr(ai, "launch_action"): it.connect("activate", lambda *_, a=i["action"]: ai.launch_action(a, Gdk.Display.get_default().get_app_launch_context()))
            elif i.get("exec"): it.connect("activate", lambda *_, c=i["exec"]: launch([os.path.expanduser(x) for x in (shlex.split(c) if isinstance(c, str) else c)]))
            else: it.set_sensitive(False)
            m.append(it)
    def rebuild_app_menus(self, ai):
        for c in self.app_menus.get_children(): self.app_menus.remove(c)
        for name, items in self.topbar_defs(ai)["menus"].items():
            b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.get_style_context().add_class("aq-menu"); l = Gtk.Label(); l.set_markup(mk(name, 15, self.S)); b.add(l); b.set_valign(Gtk.Align.CENTER)
            for f in (l.set_margin_start, l.set_margin_end): f(int(9 * self.S))
            for f in (l.set_margin_top, l.set_margin_bottom): f(int(5 * self.S))
            def pop(b_, items=items):
                m = Gtk.Menu(); self.menu_items(m, items, self.front()[1]); m.show_all(); m.popup_at_widget(b_, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
            b.connect("clicked", pop); self.app_menus.pack_start(b, False, False, 0)
        self.app_menus.show_all(); self.apply_topbar()
    def app_top_menu(self, btn):
        """The app name's menu: the app's own actions, then hide, quit and the three ways to stop it."""
        win, ai = self.front(); m = Gtk.Menu(); t = Gtk.get_current_event_time()
        def add(lbl, fn, on=True):
            it = Gtk.MenuItem(label=lbl); it.set_sensitive(on); it.connect("activate", lambda *_: fn()); m.append(it)
        if ai and hasattr(ai, "list_actions"):
            for a in ai.list_actions(): add(ai.get_action_name(a), lambda a=a: ai.launch_action(a, Gdk.Display.get_default().get_app_launch_context()))
        self.menu_items(m, self.topbar_defs(ai)["app"], ai)
        if m.get_children(): m.append(Gtk.SeparatorMenuItem())
        if win:
            name = ai.get_display_name() if ai else (win.get_class_group_name() or win.get_name())
            add(f"Hide {name}", lambda: win.minimize()); add(f"Quit {name}", lambda: win.close(t)); m.append(Gtk.SeparatorMenuItem())
            add("Force quit", lambda: self.stop_app(win, "term")); add("Kill", lambda: self.stop_app(win, "kill")); add("Obliterate…", lambda: self.stop_app(win, "all", name))
            m.append(Gtk.SeparatorMenuItem())
        else: add("New window in Files", lambda: launch("trident-files"))
        add("Customise the top bar…", self.customise_topbar)
        m.show_all(); m.popup_at_widget(btn, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
    def stop_app(self, win, how, name=None):
        """term: asks it to close now (unsaved work may be lost). kill: stops it on the spot. all: every process the app has,
        helpers and background parts included, after asking."""
        pid = win.get_pid()
        if not pid or pid == os.getpid(): return
        if how == "term": os.kill(pid, 15); return
        if how == "kill": os.kill(pid, 9); return
        pids = app_processes(pid); name = name or win.get_class_group_name() or win.get_name() or "this app"
        what = "its only process" if len(pids) == 1 else f"all {len(pids)} of its processes at once, including ones running in the background"
        if AQ.dialog(None, f"Obliterate {name}?", f"Stops {what}. Anything unsaved is lost.", (("Cancel", False), ("Obliterate", True)), danger=True):
            fp = flatpak_id(pid)
            if fp: launch(["flatpak", "kill", fp])
            for p in pids:
                try: os.kill(p, 9)
                except OSError: pass
    def customise_topbar(self):
        hide = set(conf().get("topbar_hide", [])); d = Gtk.Dialog(title="Customise the top bar", modal=True); d.add_button("Done", Gtk.ResponseType.CLOSE)
        box = d.get_content_area(); box.set_spacing(int(8 * self.S)); box.set_border_width(int(16 * self.S))
        box.pack_start(Gtk.Label(label="Menus shown next to the app's name", xalign=0), False, False, 0)
        for n in self.TOP_MENUS + ("App menus",):
            c = Gtk.CheckButton(label=n if n != "App menus" else "Menus the app in front adds"); c.set_active(n not in hide)
            c.connect("toggled", lambda c_, n=n: (conf_set(topbar_hide=sorted((set(conf().get("topbar_hide", [])) - {n}) if c_.get_active() else (set(conf().get("topbar_hide", [])) | {n}))), self.apply_topbar()))
            box.pack_start(c, False, False, 0)
        box.pack_start(Gtk.Label(label="Developers: add menus for an app in ~/.config/mercury/topbar/<app id>.json", xalign=0), False, False, 0)
        d.show_all(); d.run(); d.destroy()
    def top_menu(self, btn, name):
        """The menus in the top-left pill. They act on the window in front and on the desktop itself."""
        t = Gtk.get_current_event_time(); act = self.wn.get_active_window(); win = act if act and act.get_window_type() == Wnck.WindowType.NORMAL else None
        if name == "Edit Taskbar": m = self.taskbar_menu()
        else:
            m = Gtk.Menu()
            def add(lbl, fn, on=True):
                it = Gtk.MenuItem(label=lbl); it.set_sensitive(on); it.connect("activate", lambda *_: fn()); m.append(it)
            sep = lambda: m.append(Gtk.SeparatorMenuItem())
            if name == "Window":
                add("Minimise", lambda: win.minimize(), bool(win))
                add("Leave full screen" if win and win.is_fullscreen() else "Full screen", lambda: win.set_fullscreen(not win.is_fullscreen()), bool(win)); add("Close", lambda: win.close(t), bool(win)); sep()
                for n, ws in enumerate(self.wn.get_workspaces()): add(f"Move to desk {n + 1}", lambda ws=ws: win.move_to_workspace(ws), bool(win) and ws != self.wn.get_active_workspace())
            elif name == "View":
                add("Show all windows", self.mission); add("Show the desktop", lambda: self.wn.toggle_showing_desktop(not self.wn.get_showing_desktop())); sep()
                add("Next desk  (Mercury+D)", lambda: self.next_desk(1)); add("Previous desk  (Mercury+Shift+D)", lambda: self.next_desk(-1)); sep()
                add("Search  (Mercury+Space)", self.spotlight.toggle); add("Notifications", lambda: self.pop_notes(self.bell if self.bell.get_visible() else self.bri_btn)); add("Control Center", lambda: self.pop_cc(self.vol_btn))
            elif name == "Tools":
                for lbl, cmd in (("Mercury Assistant  (Mercury+A)", "trident-assistant"), ("Terminal  (Mercury+T)", "trident-terminal"), ("Files  (Mercury+E)", "trident-files"), ("Task Manager", "trident-taskmanager"), ("Settings", "trident-settings")): add(lbl, lambda c=cmd: launch(c))
                sep(); add("Screenshot  (Print)", lambda: launch("trident-screenshot")); add("Snip an area  (Mercury+S)", lambda: launch(["/usr/lib/mercury/snip", "area"])); add("Record the screen  (Ctrl+Print)", lambda: launch(["/usr/lib/mercury/screen-record", "toggle"]))
            else:
                add("Mercury documentation", lambda: launch("xdg-open /usr/share/doc/mercury")); add("Keyboard shortcuts", lambda: AQ.dialog(None, "Keyboard shortcuts", "Mercury  ·  start menu\nMercury+Space  ·  search\nMercury+A  ·  Mercury Assistant\nMercury+S  ·  snip part of the screen\nPrint  ·  screenshot tool\nMercury+V  ·  clipboard history\nMercury+.  ·  emoji\nMercury+G  ·  tiling on or off\nMercury+Left / Right  ·  window to that half\nMercury+Up / Down  ·  fill the screen / put back\nMercury+D / Mercury+Shift+D  ·  next or previous desk\nMercury+Tab or F3  ·  all windows\nMercury+E  ·  Files\nMercury+T  ·  Terminal\nMercury+L  ·  lock\nCtrl+Print  ·  record the screen\nCtrl+Shift+Esc  ·  Task Manager", (("OK", True),))); add("Ask Mercury Assistant", lambda: launch("trident-assistant")); sep(); add("About this computer", lambda: launch("trident-settings --page system"))
        m.show_all(); m.popup_at_widget(btn, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)
    def next_desk(self, step):
        ws = self.wn.get_workspaces(); cur = self.wn.get_active_workspace()
        if len(ws) > 1 and cur in ws: ws[(ws.index(cur) + step) % len(ws)].activate(Gtk.get_current_event_time() or GLib.get_monotonic_time() // 1000)
    def build_desks(self):
        """Right edge: the trident (every window at once) over the desk numbers. Click a number, scroll, or press Mercury+D."""
        S = self.S; box = self.bar.desks.box; sb = self.start_btn = SideStart(S, 30, lambda: self.menu.toggle(beside=sb), "Start (Mercury key)"); box.pack_start(sb, False, False, 0)
        self.desk_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if EDGE in ("left", "right") else Gtk.Orientation.HORIZONTAL, spacing=int(4 * S)); self.desk_rev = Gtk.Revealer(); self.desk_rev.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN if EDGE in ("left", "right") else Gtk.RevealerTransitionType.SLIDE_RIGHT); self.desk_rev.set_transition_duration(240 if AQ.motion() else 0)
        self.desk_rev.add(self.desk_box); self.desk_rev.set_reveal_child(not conf().get("desks_hidden")); box.pack_start(self.desk_rev, False, False, 0)
        for sig in ("active-workspace-changed", "workspace-created", "workspace-destroyed"): self.wn.connect(sig, lambda *_: self.refresh_desks())
        self.bar.desks.add_events(Gdk.EventMask.SCROLL_MASK); self.bar.desks.connect("scroll-event", lambda w, e: (self.next_desk(-1 if e.direction == Gdk.ScrollDirection.UP else 1), True)[1]); self.refresh_desks()
        self.bar.dock.box.pack_start(self.tasks, False, False, 0)
    def toggle_desks(self):
        """SHOW in Start: the desk numbers slide away under the trident, or slide back out."""
        on = not self.desk_rev.get_reveal_child(); conf_set(desks_hidden=not on); self.desk_rev.set_reveal_child(on); self.follow_pill()
    def follow_pill(self):
        """The pill follows its contents' size while they slide."""
        t0 = time.monotonic()
        def follow(): self.bar.desks.shrink(); return time.monotonic() - t0 < .4
        GLib.timeout_add(16, follow)
    def refresh_desks(self):
        """One number per desk, the one you are on boxed, then the chevron with Add a desk. Right-click a number to delete that desk."""
        S = self.S; cur = self.wn.get_active_workspace(); all_ws = self.wn.get_workspaces()
        for c in self.desk_box.get_children(): self.desk_box.remove(c)
        for n, ws in enumerate(all_ws):
            b = Gtk.Button(); b.get_style_context().add_class("aq-desk"); b.set_size_request(int(34 * S), int(34 * S)); b.set_halign(Gtk.Align.CENTER); l = Gtk.Label(); l.set_markup(mk(str(n + 1), 15, S, bold=ws == cur, color="#ffffff" if ws == cur else "#c4c6cc")); b.add(l)
            if ws == cur: b.get_style_context().add_class("active")
            b.set_tooltip_text(f"Desk {n + 1} (right-click to delete)"); b.connect("clicked", lambda _b, ws=ws: ws.activate(Gtk.get_current_event_time()))
            b.connect("button-press-event", lambda _b, e, n=n: (self.desk_menu(e, n), True)[1] if e.button == 3 else False); self.desk_box.pack_start(b, False, False, 0)
        b = Gtk.Button(); b.get_style_context().add_class("aq-desk"); b.set_size_request(int(34 * S), int(18 * S)); b.set_halign(Gtk.Align.CENTER)   # the design's chevron: desk actions
        im = Gtk.DrawingArea(); im.set_size_request(int(14 * S), int(10 * S)); b.add(im)
        def chev(w, cr): W, H = w.get_allocated_width(), w.get_allocated_height(); cr.set_source_rgba(1, 1, 1, .85); cr.set_line_width(max(1.2, 1.4 * S)); cr.move_to(W / 2 - 4 * S, H / 2 - 2 * S); cr.line_to(W / 2, H / 2 + 2 * S); cr.line_to(W / 2 + 4 * S, H / 2 - 2 * S); cr.stroke()
        im.connect("draw", chev)
        b.set_tooltip_text("Desks"); b.connect("clicked", lambda b: self.desks_menu(b)); self.desk_box.pack_start(b, False, False, 0)
        self.desk_box.show_all(); self.bar.desks.shrink()
    def desks_menu(self, btn):
        m = Gtk.Menu(); count = self.wn.get_workspace_count(); cap = LIC.perk("desks"); cur = self.wn.get_active_workspace(); ws = self.wn.get_workspaces()
        it = Gtk.MenuItem(label="Add a desk" if count < cap else f"All {cap} desks are in use"); it.set_sensitive(count < cap); it.connect("activate", lambda *_: self.add_desk()); m.append(it)   # 3 on Home, 6 on Pro, 9 on Ultimate
        if count > 1 and cur in ws:
            n = ws.index(cur); it = Gtk.MenuItem(label=f"Delete desk {n + 1}"); it.connect("activate", lambda *_: self.delete_desk(n)); m.append(it)
        m.show_all(); m.popup_at_widget(btn, Gdk.Gravity.WEST, Gdk.Gravity.EAST, None)
    def add_desk(self):
        n = self.wn.get_workspace_count(); self.wn.change_workspace_count(n + 1)
        def go():   # switch to the new desk once the window manager has made it
            ws = self.wn.get_workspaces()
            if len(ws) > n: ws[-1].activate(GLib.get_monotonic_time() // 1000)
            return False
        GLib.timeout_add(250, go)
    def desk_menu(self, e, n):
        m = Gtk.Menu(); count = self.wn.get_workspace_count()
        it = Gtk.MenuItem(label=f"Delete desk {n + 1}" if count > 1 else "This is the only desk"); it.set_sensitive(count > 1); it.connect("activate", lambda *_: self.delete_desk(n)); m.append(it)
        m.show_all(); m.popup_at_pointer(e)
    def delete_desk(self, n):
        """Removes desk n. Its windows move to the desk before it (or the next one, for desk 1); later desks close up the gap."""
        ws = self.wn.get_workspaces()
        if len(ws) < 2 or n >= len(ws): return
        for w in self.wn.get_windows():
            cur = w.get_workspace()
            if cur is None or w.is_pinned(): continue
            k = ws.index(cur) if cur in ws else -1
            if k > n or (k == n and n > 0): w.move_to_workspace(ws[k - 1])   # desk 1's windows stay at number 1, joined by desk 2's
        GLib.timeout_add(150, lambda: (self.wn.change_workspace_count(len(ws) - 1), False)[1])
    def task_btn(self, gicon, pix, tip, active, running, click, menu=None, pin_id=None):
        S = self.S; b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.set_tooltip_text(tip); b.set_size_request(int(40 * S), int(40 * S)); b.set_halign(Gtk.Align.CENTER)
        if active: b.get_style_context().add_class("active")
        sz = int(self.icon_px * S); o = Gtk.Overlay()
        if pix is not None and gicon is None: im = Gtk.Image.new_from_pixbuf(AQ.recolor(pix.scale_simple(sz, sz, GdkPixbuf.InterpType.BILINEAR), AQ.settings()["icon_color"]) if AQ.settings()["icon_color"] != "original" else pix.scale_simple(sz, sz, GdkPixbuf.InterpType.BILINEAR))
        else: im = Gtk.Image.new_from_pixbuf(AQ.tinted_icon(gicon, sz))
        im.set_halign(Gtk.Align.CENTER); im.set_valign(Gtk.Align.CENTER); o.add(im)
        if running:
            d = Gtk.Box(); d.get_style_context().add_class("aq-run"); d.set_size_request(max(3, int(3 * S)), int((16 if active else 6) * S)); d.set_halign(Gtk.Align.START); d.set_valign(Gtk.Align.CENTER); d.set_margin_start(1); o.add_overlay(d)
        b.add(o); b._img = im; b.connect("clicked", lambda *_: click()); b._pin = pin_id
        b.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK)
        def press(_b, e):
            if e.button == 3 and menu: menu(e); return True
            if e.button == 1: b._drag = (e.y_root, False)
            return False
        def motion(_b, e):
            d = getattr(b, "_drag", None)
            if d and b._pin and not d[1] and abs(e.y_root - d[0]) > 12 * S: b._drag = (d[0], True); b.get_style_context().add_class("active")
            return False
        def release(_b, e):
            d = getattr(b, "_drag", None); b._drag = None
            if d and d[1]: self.drop_pinned(b._pin, e.y_root); return True   # a drag, not a click
            return False
        b.connect("button-press-event", press); b.connect("motion-notify-event", motion); b.connect("button-release-event", release)
        # dock-style magnify: the icon grows a little under the pointer and settles back
        def grow(target):
            if not ANIMATE: return
            if getattr(b, "_anim", None): GLib.source_remove(b._anim)
            def step():
                cur = b._px + (1 if target > b._px else -1) * 2
                b._px = min(target, cur) if target > b._px else max(target, cur); im.set_from_pixbuf(b._pix(b._px))
                if b._px == target: b._anim = None; return False
                return True
            b._anim = GLib.timeout_add(16, step)
        b._px = sz; full = sz + int(5 * S)
        b._pix = (lambda n: AQ.tinted_icon(gicon, n)) if not (pix is not None and gicon is None) else (lambda n: im.get_pixbuf().scale_simple(n, n, GdkPixbuf.InterpType.BILINEAR))
        b.connect("enter-notify-event", lambda *_: (grow(full), False)[1]); b.connect("leave-notify-event", lambda *_: (grow(sz), False)[1]); return b
    def refresh_tasks(self):
        for c in self.tasks.get_children(): self.tasks.remove(c)
        wins = [w for w in self.wn.get_windows() if not w.is_skip_tasklist() and w.get_window_type() == Wnck.WindowType.NORMAL]; act = self.wn.get_active_window(); seen = set(); apps = {a.get_id(): a for a in Gio.AppInfo.get_all()}
        pinned = [apps[p + ".desktop"] for p in conf().get("pinned", PINNED) if p + ".desktop" in apps]
        # The bar grows with the apps; past half the screen the icons shrink instead of scrolling.
        n = len(pinned) + len([w for w in wins]); room = (self.H / self.S) * .52; self.icon_px = 26 if n * 44 < room else max(14, int(room / max(n, 1)) - 16)
        for a in pinned:
            pid = a.get_id()[:-8]; keys = _akeys(a, name=True)
            mine = [w for w in wins if _wkeys(w) & keys]; seen |= {w.get_xid() for w in mine}
            if mine: self.launching.pop(a.get_id(), None)
            self.tasks.pack_start(self.task_btn(a.get_icon(), None, a.get_display_name(), any(w == act for w in mine), bool(mine), lambda a=a, mine=mine: self.toggle_app(a, mine), menu=lambda e, a=a, mine=mine: self.app_menu(e, a, mine), pin_id=a.get_id()[:-8]), False, False, 0); self.btns[a.get_id()] = self.tasks.get_children()[-1]; self.btns[a.get_id()]._wins = mine
        for w in wins:
            if w.get_xid() in seen: continue
            ai = _app_for(w, apps)
            self.tasks.pack_start(self.task_btn(ai.get_icon() if ai else None, w.get_icon(), w.get_name(), w == act, True, lambda w=w: self.toggle_app(None, [w]), menu=lambda e, ai=ai, w=w: self.app_menu(e, ai, [w])), False, False, 0); self.tasks.get_children()[-1]._wins = [w]
        self.tasks.show_all(); self.bar.dock.shrink(); GLib.timeout_add(120, self.icon_geometry)
        ai = _app_for(act, apps) if act and act.get_window_type() == Wnck.WindowType.NORMAL else None   # the app in front names the top-left pill
        name = (ai.get_display_name() if ai else (lambda n: act.get_name() if not n or n.lower().endswith(".py") else n)(act.get_class_group_name())) if act and act.get_window_type() == Wnck.WindowType.NORMAL else "homescreen"
        if act and act.get_window_type() == Wnck.WindowType.NORMAL and _is_browser(act, ai): name = BROWSER.sub("", act.get_name() or "").strip() or name   # browsers: the tab in front
        gi_ = ai.get_icon() if ai else (Gio.ThemedIcon.new("user-desktop") if name == "homescreen" else None)
        key = (gi_.to_string() if gi_ else "", act.get_xid() if act and not gi_ else 0)
        if key != getattr(self, "_app_icon", None):
            self._app_icon = key; px = int(24 * self.S)
            pb = AQ.tinted_icon(gi_, px) if gi_ else (act.get_icon() if act and act.get_window_type() == Wnck.WindowType.NORMAL else None)
            if pb is not None and pb.get_width() != px: pb = pb.scale_simple(px, px, GdkPixbuf.InterpType.BILINEAR)
            self.app_img.set_from_pixbuf(pb) if pb is not None else self.app_img.clear()
        aid = ai.get_id() if ai else ""
        if aid != getattr(self, "_menus_for", None): self._menus_for = aid; self.rebuild_app_menus(ai)
        if name != getattr(self, "_app", None): self._app = name; self.app_lbl.set_markup(mk(name if len(name) <= 26 else name[:25] + "…", 20, self.S, bold=True)); self.bar.left.shrink()
        self.fullscreen_check()
    def icon_geometry(self):
        """Tells the window manager where each window's dock icon is, so the lamp animation pours into the right one."""
        dw = self.bar.dock.get_window()
        if not dw: return False
        _, ox, oy = dw.get_origin()
        for b in self.tasks.get_children():
            al = b.get_allocation()
            for w in getattr(b, "_wins", ()):
                try: w.set_icon_geometry(ox + al.x, oy + al.y, al.width, al.height)
                except Exception: pass
        return False
    def drop_pinned(self, pid, y_root):
        """Drag-to-reorder: the dragged pinned app goes where it was dropped."""
        order = [b._pin for b in self.tasks.get_children() if getattr(b, "_pin", None)]
        if pid not in order: return
        target = len(order) - 1
        for i, b in enumerate([b for b in self.tasks.get_children() if getattr(b, "_pin", None)]):
            oy = b.get_window().get_origin()[-1] + b.get_allocation().y if b.get_window() else 0
            if y_root < oy + b.get_allocation().height / 2: target = i; break
        cur = order.index(pid)
        if target > cur: target -= 1   # the dragged icon's own slot closes up first
        order.remove(pid); order.insert(target, pid); conf_set(pinned=order)
    def app_menu(self, e, a, wins, before=lambda: None):
        """Right-click on an app: open, close, force quit, pin or unpin, uninstall. before() runs first (the start menu closes itself)."""
        m = Gtk.Menu(); name = a.get_display_name() if a else (wins[0].get_name() if wins else "App")
        head = Gtk.MenuItem(label=name); head.set_sensitive(False); m.append(head); m.append(Gtk.SeparatorMenuItem())
        def add(lbl, fn):
            it = Gtk.MenuItem(label=lbl); it.connect("activate", lambda *_: (before(), fn())); m.append(it)
        if a: add("New window" if wins else "Open", lambda: (self.usage.hit(a.get_id()), a.launch([], Gdk.Display.get_default().get_app_launch_context())))
        if wins:
            add("Close window" if len(wins) == 1 else f"Close {len(wins)} windows", lambda: [w.close(Gtk.get_current_event_time()) for w in wins])
            def force():
                pids = {w.get_pid() for w in wins if w.get_pid()}
                if pids and AQ.dialog(None, f"Force quit {name}?", "Unsaved work in it will be lost.", (("Cancel", False), ("Force quit", True)), danger=True):
                    for pid in pids:
                        try: os.kill(pid, 9)
                        except OSError: pass
            add("Force quit", force)
        if a:
            pinned = conf().get("pinned", PINNED); aid = a.get_id()[:-8]
            if aid in pinned: add("Unpin from taskbar", lambda: conf_set(pinned=[x for x in pinned if x != aid]))
            else: add("Pin to taskbar", lambda: conf_set(pinned=pinned + [aid]))
            from trident import uninstall as UN
            m.append(Gtk.SeparatorMenuItem()); add(f"Uninstall {name}…", lambda: UN.uninstall(a, done=self.apps_changed))
            if UN.builtin(a): m.get_children()[-1].set_label("Built into Mercury"); m.get_children()[-1].set_sensitive(False)
        m.append(Gtk.SeparatorMenuItem()); add("Task Manager", lambda: launch("trident-taskmanager"))
        m.show_all(); m.popup_at_pointer(e)
    def apps_changed(self):
        """After an uninstall: drop the pin of any app whose launcher is gone."""
        live = [x for x in conf().get("pinned", PINNED) if app_exists(x)]
        if live != conf().get("pinned", PINNED): conf_set(pinned=live)
    def taskbar_menu(self):
        c = conf(); m = Gtk.Menu()
        def toggle(lbl, key, default=False):
            it = Gtk.CheckMenuItem(label=lbl); it.set_active(c.get(key, default)); it.connect("toggled", lambda i: conf_set(**{key: i.get_active()})); m.append(it)
        toggle("Always hide the bars (show at the top or right edge)", "autohide_always"); toggle("Show seconds on the clock", "clock_seconds"); toggle("24-hour clock", "clock_24h"); toggle("Show files on the desktop", "desktop_icons", True)
        m.append(Gtk.SeparatorMenuItem())
        for lbl, cmd in (("Taskbar and appearance settings", "trident-settings --page personalization"), ("Task Manager", "trident-taskmanager")):
            it = Gtk.MenuItem(label=lbl); it.connect("activate", lambda _i, c_=cmd: launch(c_)); m.append(it)
        return m
    def strip_menu(self, e):
        """Right-click on a pill's empty space: taskbar settings."""
        m = self.taskbar_menu(); m.show_all(); m.popup_at_pointer(e)
    def bounce(self, aid):
        """macOS-style: the icon hops while its app starts, until its window appears (or 15 s pass)."""
        t0 = time.monotonic()
        if not ANIMATE: return
        def step():
            b = self.btns.get(aid)
            if aid not in self.launching or time.monotonic() - t0 > 15:
                self.launching.pop(aid, None)
                if b: b._img.set_margin_end(0)
                return False
            if b: b._img.set_margin_end(int(abs(math.sin((time.monotonic() - t0) * 7)) * 8 * self.S))   # the dock is on the right edge: the icon hops left
            return True
        GLib.timeout_add(16, step)
    def toggle_app(self, a, mine):
        t = Gtk.get_current_event_time()
        if not mine:
            aid = a.get_id()
            if time.monotonic() - self.launching.get(aid, -99) < 15: return   # still starting: one click, one window
            self.launching[aid] = time.monotonic(); self.usage.hit(aid); self.bounce(aid)
            a.launch([], Gdk.Display.get_default().get_app_launch_context()); return
        act = self.wn.get_active_window()
        if len(mine) == 1 and mine[0] == act: mine[0].minimize(); return
        target = mine[0]
        if act in mine: target = mine[(mine.index(act) + 1) % len(mine)]
        ws = target.get_workspace()
        if ws and ws != self.wn.get_active_workspace(): ws.activate(t)
        target.activate(t)
    def icon_btn(self, box, name, tip, fn):
        S = self.S; b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.set_tooltip_text(tip); b.set_size_request(int(34 * S), int(34 * S)); b.set_valign(Gtk.Align.CENTER)
        im = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU); im.set_pixel_size(int(19 * S)); b.add(im); b.img = im; b.connect("clicked", lambda *_: fn(b)); box.pack_start(b, False, False, 0); return b
    def build_center(self):
        """The notch, as in the design: time over date and play/pause, hanging from the top edge. Click the time and it slides down to show the weekday, the exact time and what is playing."""
        S = self.S; v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); self.bar.center.box.pack_start(v, True, True, 0)
        top = Gtk.Box(spacing=int(14 * S)); v.pack_start(top, False, False, 0)
        ck = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); self.t_lbl = Gtk.Label(xalign=0); self.d_lbl = Gtk.Label(xalign=0); ck.pack_start(self.t_lbl, False, False, 0); ck.pack_start(self.d_lbl, False, False, 0); ck.set_margin_start(int(10 * S)); ck.set_margin_end(int(10 * S)); ck.set_margin_top(int(2 * S)); ck.set_margin_bottom(int(2 * S))   # the hover pill needs room around the text
        cb = Gtk.Button(); cb.get_style_context().add_class("aq-btn"); cb.get_style_context().add_class("aq-clock"); cb.add(ck); cb.set_valign(Gtk.Align.CENTER); top.pack_start(cb, True, True, 0)
        media = lambda c: lambda b: (launch("playerctl " + c), GLib.timeout_add(400, lambda: (self.status_tick(), False)[1]))
        self.play_btn = b = Gtk.Button(); b.get_style_context().add_class("aq-btn"); b.set_tooltip_text("Play or pause"); b.set_valign(Gtk.Align.CENTER); b.img = PlayPause(S); b.add(b.img); b.connect("clicked", media("play-pause")); top.pack_start(b, False, False, 0)
        self.notch = Gtk.Revealer(); self.notch.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN); self.notch.set_transition_duration(280 if ANIMATE else 0); self.notch.set_no_show_all(True); v.pack_start(self.notch, False, False, 0)
        d = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(4 * S)); d.set_margin_top(int(6 * S)); d.set_margin_bottom(int(14 * S)); d.set_size_request(int(330 * S), -1); self.notch.add(d); d.show()
        self.w_lbl = Gtk.Label(); self.x_lbl2 = Gtk.Label(); db = Gtk.Button(); db.get_style_context().add_class("aq-btn"); db.set_tooltip_text("Calendar and notifications"); dv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); dv.pack_start(self.w_lbl, False, False, 0); dv.pack_start(self.x_lbl2, False, False, 0); dv.set_margin_start(int(10 * S)); dv.set_margin_end(int(10 * S)); db.add(dv); db.connect("clicked", self.pop_cal); d.pack_start(db, False, False, 0)
        d.pack_start(Gtk.Separator(), False, False, int(4 * S))
        self.acts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(6 * S)); d.pack_start(self.acts_box, False, False, 0); self._acts = None
        row = Gtk.Box(spacing=int(8 * S)); d.pack_start(row, False, False, 0); self.icon_btn(row, "media-skip-backward-symbolic", "Previous", media("previous"))
        sv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); sv.set_valign(Gtk.Align.CENTER); self.song_lbl = Gtk.Label(); self.song_lbl.set_ellipsize(3); self.song_lbl.set_max_width_chars(26); self.artist_lbl = Gtk.Label(); self.artist_lbl.set_ellipsize(3); self.artist_lbl.set_max_width_chars(30); sv.pack_start(self.song_lbl, False, False, 0); sv.pack_start(self.artist_lbl, False, False, 0); row.pack_start(sv, True, True, 0)
        self.icon_btn(row, "media-skip-forward-symbolic", "Next", media("next"))
        def toggle(*_):
            on = not self.notch.get_reveal_child()
            if on: self.notch.show(); d.show_all()
            self.notch.set_reveal_child(on); self.clock_tick()
            if on: self.status_tick()
            else: GLib.timeout_add(320, lambda: (self.notch.get_reveal_child() or (self.notch.hide(), self.bar.center.shrink()), False)[1])   # let it slide shut, then give the space back
        cb.connect("clicked", toggle)
    def build_right(self):
        """Top-right pill: memory in use, the Mercury Assistant field, then Wi-Fi, Ethernet, volume and brightness."""
        S = self.S; box = self.bar.right.box
        mk_ = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); mk_.set_valign(Gtk.Align.CENTER); self.m_lbl = Gtk.Label(); self.x_lbl = Gtk.Label(); mk_.pack_start(self.m_lbl, False, False, 0); mk_.pack_start(self.x_lbl, False, False, 0)
        self.mem_btn = Gtk.Button(); self.mem_btn.get_style_context().add_class("aq-btn"); self.mem_btn.add(mk_); mk_.set_margin_start(int(8 * S)); mk_.set_margin_end(int(8 * S)); self.mem_btn.set_valign(Gtk.Align.CENTER); self.mem_btn.connect("clicked", lambda b: launch("trident-taskmanager")); box.pack_start(self.mem_btn, False, False, 0)
        fb = Gtk.Button(); fb.get_style_context().add_class("aq-field"); fb.set_valign(Gtk.Align.CENTER); fb.set_tooltip_text("Ask Mercury Assistant (Mercury+A)"); r = Gtk.Box(spacing=int(8 * S))
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(asset("trident-small.png"), int(18 * S), int(18 * S), True); r.pack_start(Gtk.Image.new_from_pixbuf(pb), False, False, 0); l = Gtk.Label(xalign=0); l.set_markup(mk("Mercury Assistant", 14, S)); r.pack_start(l, True, True, 0)
        fb.add(r); fb.set_size_request(int(220 * S), int(34 * S)); fb.connect("clicked", lambda *_: launch("trident-assistant")); box.pack_start(fb, False, False, int(4 * S))
        self.net_btn = self.icon_btn(box, "network-wireless-offline-symbolic", "Wi-Fi", self.pop_cc); self.eth_btn = self.icon_btn(box, "network-wired-disconnected-symbolic", "Ethernet", self.pop_cc)
        self.vol_btn = self.icon_btn(box, "audio-volume-medium-symbolic", "Volume", self.pop_cc); self.bri_btn = self.icon_btn(box, "weather-clear-symbolic", "Brightness, Settings and Control Center", self.pop_cc)   # the design's sun
        self.bat_btn = self.icon_btn(box, "battery-full-symbolic", "Battery", lambda b: launch("trident-power")); self.bell = self.icon_btn(box, "preferences-system-notifications-symbolic", "Notifications", self.pop_notes)
        for b in (self.net_btn, self.eth_btn, self.vol_btn, self.bri_btn, self.bat_btn, self.bell): b.img.set_pixel_size(int(24 * S)); b.set_size_request(int(36 * S), int(36 * S))   # larger, as in the design
        self.mem_tick(); GLib.timeout_add_seconds(2, self.mem_tick)
    def clock_tick(self):
        follow_zone(); n = datetime.datetime.now(); S = self.S; c = conf(); hm = "%H:%M" if c.get("clock_24h") else "%-I:%M"
        t = n.strftime(hm + (":%S" if c.get("clock_seconds") else "")); d = f"{n:%B} {n.day}{ordinal(n.day)}, {n.year}"; opened = self.notch.get_reveal_child()
        if t != getattr(self, "_t", None):
            self.t_lbl.set_markup(mk(t, 25, S, bold=True)); self._t = t
            if not opened: self.bar.center.shrink()
        if opened: self.x_lbl2.set_markup(mk(n.strftime(hm + ":%S" + ("" if c.get("clock_24h") else " %p")) + "  ·  " + (time.tzname[time.localtime().tm_isdst > 0] or "local time"), 14, S, color="#e3e4e8")); self.w_lbl.set_markup(mk(f"{n:%A}, week {n.isocalendar()[1]}", 16, S, bold=True))
        try: end, what = open(os.path.expanduser("~/.cache/mercury/timer")).read().split("\n", 1); left = int(float(end) - time.time())
        except (OSError, ValueError): left = 0
        if left > 0:   # a timer from Mercury Assistant counts down where the date is
            self.d_lbl.set_markup(mk(f"Timer  {left // 3600}:{left % 3600 // 60:02d}:{left % 60:02d}" if left >= 3600 else f"Timer  {left // 60}:{left % 60:02d}", 14, S, bold=True)); self._d = None; return True
        acts = NOTCH.active(); self.show_activities(acts, opened)
        if acts:   # the newest live activity takes the date's place
            a = acts[0]; e = int(time.time() - a.get("started", time.time()))
            tail = f"{a['progress'] * 100:.0f}%" if "progress" in a else f"{e // 60}:{e % 60:02d}"
            self.d_lbl.set_markup(mk(f"{a['title']}  {tail}", 14, S, bold=True, color="#ff8f73" if a.get("stop") else "#ffffff")); self._d = None; self.bar.center.shrink(); return True
        if getattr(self, "_playing", None):   # what's playing, while it plays
            if self._d != ("song", self._playing): self.d_lbl.set_markup(mk("♪  " + self._playing[:34], 14, S, color="#e3e4e8")); self._d = ("song", self._playing); self.bar.center.shrink()
            return True
        if d != getattr(self, "_d", None):
            sm = int(9 * min(S, 1.5) * pt() * 1024); self._d = d   # October 29th, 2026 with the raised suffix from the design
            self.d_lbl.set_markup(mk(f"{n:%B} {n.day}", 14, S, color="#e3e4e8") + f'<span font_family="Mercury UI" font_size="{sm}" rise="{int(sm * .6)}" foreground="#e3e4e8">{ordinal(n.day)}</span>' + mk(f", {n.year}", 14, S, color="#e3e4e8"))
        return True
    def show_activities(self, acts, opened):
        """The open notch lists every live activity: icon, name, a progress bar, and Stop where the app offers one."""
        key = [(a["id"], a["title"], a.get("sub"), round(a.get("progress", -1), 2)) for a in acts]
        if not opened or key == self._acts: return
        self._acts = key; S = self.S; [c.destroy() for c in self.acts_box.get_children()]
        for a in acts[:4]:
            r = Gtk.Box(spacing=int(10 * S)); im = Gtk.Image.new_from_icon_name(a.get("icon") or "emblem-synchronizing-symbolic", Gtk.IconSize.DND); im.set_pixel_size(int(22 * S)); r.pack_start(im, False, False, 0)
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(3 * S)); t = Gtk.Label(xalign=0); t.set_ellipsize(3); t.set_max_width_chars(30); t.set_markup(mk(a["title"] + (f"  ·  {a['sub']}" if a.get("sub") else ""), 14, S, bold=True)); v.pack_start(t, False, False, 0)
            if "progress" in a: pb = Gtk.ProgressBar(); pb.set_fraction(a["progress"]); v.pack_start(pb, False, False, 0)
            r.pack_start(v, True, True, 0)
            if a.get("stop"): self.icon_btn(r, "media-playback-stop-symbolic", "Stop", lambda b, c=a["stop"], i=a["id"]: (launch(c), NOTCH.clear(i)))
            if a.get("open"):
                eb = Gtk.Button(); eb.get_style_context().add_class("aq-btn"); eb.add(r); eb.set_tooltip_text("Open"); eb.connect("clicked", lambda b, c=a["open"]: launch(c)); self.acts_box.pack_start(eb, False, False, 0)
            else: self.acts_box.pack_start(r, False, False, 0)
        if acts: self.acts_box.pack_start(Gtk.Separator(), False, False, int(2 * S))
        self.acts_box.show_all()
    def mission(self):
        if getattr(self, "_mc", None) and self._mc.get_visible(): self._mc.destroy(); self._mc = None; return
        self.menu.hide(); self._mc = MAC.MissionControl(self.wn, self.S)
    def mac_setup(self):
        """Hot corners and Night Shift: settings live in shell.json, and change as soon as Settings saves them."""
        acts = {"mission": self.mission, "desktop": lambda: self.wn.toggle_showing_desktop(not self.wn.get_showing_desktop()), "launchpad": self.menu.toggle,
                "center": lambda: self.pop_cc(self.net_btn), "lock": lambda: launch("dm-tool lock"), "spotlight": lambda: self.spotlight.toggle()}
        self.corners = MAC.HotCorners(acts, {**MAC.DEFAULT_CORNERS, **conf().get("hot_corners", {})}); GLib.timeout_add_seconds(3, self.corners.raise_all)
        self.night = MAC.NightShift(); night = lambda: self.night.tick({**MAC.NIGHT_DEFAULT, **conf().get("night_shift", {})})
        night(); GLib.timeout_add_seconds(30, night)
        def changed(*_):
            c = conf()
            if taskbar_edge() != EDGE: os.execv(sys.executable, [sys.executable, "-m", "trident.shell"])
            self.corners.apply({**MAC.DEFAULT_CORNERS, **c.get("hot_corners", {})}); self.night.tick({**MAC.NIGHT_DEFAULT, **c.get("night_shift", {})})
        self._macmon = Gio.File.new_for_path(CONF).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None); self._macmon.connect("changed", lambda *a: GLib.timeout_add(150, lambda: (changed(), False)[1]))
    def mem_tick(self):
        """RAM in use counting Excursion, and under it the RAM fitted in the PC with Excursion's multiple of it. Click for Task Manager."""
        try: m = MS.read()
        except (OSError, KeyError, ValueError): return True
        top = f"{(m['ram_used'] + m['exc_used']) / 1073741824:.1f}/{(m['ram_total'] + m['exc_size']) / 1073741824:.1f}GB used"
        if not hasattr(self, "_installed"): self._installed = MS.installed()
        bot = f"{self._installed / 1073741824:.0f} GB" + (f" · ×{MS.multiple(m)[0]:.1f}" if m["exc_size"] else " installed")
        if (top, bot) != getattr(self, "_mem", None):
            self.m_lbl.set_markup(mk(top, 14, self.S, bold=True)); self.x_lbl.set_markup(mk(bot, 14, self.S, color="#c9ccd3")); self._mem = (top, bot); self.bar.right.shrink()
            self.mem_btn.set_tooltip_text("\n".join(MS.summary(m)) + "\n\nClick to open Task Manager.")
        return True
    def status_tick(self):
        def read():
            def sh(c):
                try: return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=3).stdout.strip()
                except subprocess.TimeoutExpired: return ""
            return dict(dev=sh("nmcli -t -f TYPE,STATE device 2>/dev/null"), play=sh("playerctl status 2>/dev/null"), song=sh("playerctl metadata --format '{{title}}\t{{artist}}' 2>/dev/null"), sig=sh("nmcli -t -f ACTIVE,SIGNAL device wifi 2>/dev/null | grep '^yes' | cut -d: -f2"), vol=sh("wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null"), bat=sh("cat /sys/class/power_supply/BAT*/capacity 2>/dev/null | head -1"), ac=sh("cat /sys/class/power_supply/BAT*/status 2>/dev/null | head -1"))
        run_async(read, self.apply_status); return True
    def apply_status(self, s):
        dev = dict(l.split(":", 1) for l in s["dev"].splitlines() if ":" in l and l.split(":")[0] in ("wifi", "ethernet") and not l.endswith(":unmanaged")) if s["dev"] else {}
        wifi, eth = dev.get("wifi"), dev.get("ethernet"); q = int(s["sig"] or 0)
        self.net_btn.set_visible(wifi is not None or eth is None)   # a PC with no Wi-Fi card shows only Ethernet
        self.net_btn.img.set_from_icon_name(f"network-wireless-signal-{'excellent' if q > 75 else 'good' if q > 50 else 'ok' if q > 25 else 'weak'}-symbolic" if wifi == "connected" else "network-wireless-offline-symbolic", Gtk.IconSize.DND); self.net_btn.set_tooltip_text("Wi-Fi: connected" if wifi == "connected" else "Wi-Fi: not connected")
        self.eth_btn.set_visible(eth is not None); self.eth_btn.img.set_from_icon_name("network-wired-symbolic" if eth == "connected" else "network-wired-disconnected-symbolic", Gtk.IconSize.DND); self.eth_btn.set_tooltip_text("Ethernet: connected" if eth == "connected" else "Ethernet: not connected")
        self.play_btn.img.set_playing(s["play"] == "Playing"); self.play_btn.set_tooltip_text({"Playing": "Pause", "Paused": "Play"}.get(s["play"], "Nothing is playing"))
        title, _, artist = (s.get("song") or "").partition("\t"); self._playing = title if s["play"] == "Playing" else None
        self.song_lbl.set_markup(mk(title or "Nothing is playing", 15, self.S, bold=True)); self.artist_lbl.set_markup(mk(artist or ("" if title else "Music and video show up here"), 14, self.S, color="#c4c6cc"))
        self.bell.set_visible(bool(self.notes))
        m = re.search(r"([\d.]+)", s["vol"]); muted = "MUTED" in s["vol"]; v = float(m.group(1)) if m else 0
        self.vol_btn.img.set_from_icon_name("audio-volume-muted-symbolic" if muted or not m else f"audio-volume-{'high' if v > .66 else 'medium' if v > .33 else 'low'}-symbolic", Gtk.IconSize.DND)
        if s["bat"]:
            self.bat_btn.show(); p = int(s["bat"]); self.bat_btn.img.set_from_icon_name(f"battery-{'full' if p > 80 else 'good' if p > 40 else 'low' if p > 15 else 'caution'}{'-charging' if s['ac'] == 'Charging' else ''}-symbolic", Gtk.IconSize.DND); self.bat_btn.set_tooltip_text(f"Battery: {p}%")
            low = 10 if p <= 10 else 20 if p <= 20 else None; charging = s["ac"] in ("Charging", "Full")
            if low and not charging and getattr(self, "_bat_warned", None) != low:   # once per level; plugging in re-arms it
                self._bat_warned = low; self.notify("Battery", f"Battery low: {p}%", "Plug in soon or save your work." if low == 10 else "Plug in your PC, or lower the screen brightness to last longer.", 10000, icon="battery-caution-symbolic")
            if charging: self._bat_warned = None
        else: self.bat_btn.hide()
        self.bar.right.shrink()
    def popover(self, anchor, child):
        """A glass panel under the icon that opened it, behaving like a menu: it holds the pointer and keyboard,
        and closes on Escape or a click outside. (GtkPopover can't be used: on X it is clipped to the 40 px strip.)"""
        self.close_popups(); S = self.S; w = Gtk.Window(type=Gtk.WindowType.POPUP)
        AQ.glass_window(w, radius=int(24 * S)); child.set_border_width(int(14 * S)); w.add(framed("aq-panel", child, 2)); w.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        seat = Gdk.Display.get_default().get_default_seat()
        def close(*_):
            if w in self.popups: self.popups.remove(w)
            try: seat.ungrab()
            except Exception: pass
            AQ.fade_out(w, w.destroy)
        def place():   # after the caller has filled the panel, so it opens at its full size
            if w not in self.popups: return False
            o = anchor.get_toplevel().get_window().get_origin(); ax = o[-2]; al = anchor.get_allocation(); want = ax + al.x + al.width // 2
            def reposition(*_):   # the panel can widen once its contents fill in; keep it under the icon and on screen
                pw = w.get_allocated_width(); x = max(ORIGIN[0] + int(GAP * S), min(ORIGIN[0] + self.W - pw - int(GAP * S), want - pw // 2)); y = ORIGIN[1] + int((BAR_H + 2 * GAP) * S)
                if w.get_position() != (x, y): w.move(x, y)
            w.connect("size-allocate", reposition); w.show_all(); reposition(); AQ.fade_in(w)
            GLib.timeout_add(60, lambda: (seat.grab(w.get_window(), Gdk.SeatCapabilities.ALL, True, None, None, None, None) if w.get_window() else None, False)[1]); return False
        def press(_w, e):
            ww, wh = w.get_size()
            if not (0 <= e.x < ww and 0 <= e.y < wh) or e.window != w.get_window() and not e.window.get_effective_toplevel() == w.get_window(): close(); return True
            return False
        w.connect("button-press-event", press); w.connect("key-press-event", lambda _w, e: (close(), True)[1] if e.keyval == Gdk.KEY_Escape else False)
        w.popdown = close; self.popups.append(w); GLib.idle_add(place); return w
    def close_popups(self):
        for p in self.popups:
            try: p.popdown()
            except Exception: pass
        self.popups = []
    def pop_cc(self, b):
        """Control Center: the everyday switches and sliders in one glass panel, like macOS."""
        S = self.S; v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(10 * S)); v.set_size_request(int(340 * S), -1); self.popover(b, v)
        grid = Gtk.Grid(column_spacing=int(10 * S), row_spacing=int(10 * S), column_homogeneous=True); v.pack_start(grid, False, False, 0)
        def sh_(c):
            try: return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=3).stdout.strip()
            except subprocess.TimeoutExpired: return ""
        def tile(icon, title, state_fn, toggle_fn, col, row):
            t = Gtk.ToggleButton(); t.get_style_context().add_class("cc-tile"); bx = Gtk.Box(spacing=int(8 * S)); im = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR); lb = Gtk.Label(xalign=0); bx.pack_start(im, False, False, 0); bx.pack_start(lb, True, True, 0); t.add(bx)
            def show(st):
                on, sub = st; t.handler_block(t._hid); t.set_active(on); t.handler_unblock(t._hid); lb.set_markup(f"<b>{title}</b>\n<small>{GLib.markup_escape_text(sub)}</small>")
            def refresh(): run_async(state_fn, show)   # state checks run off the main thread: a slow tool must never freeze the desktop
            def clicked(btn): run_async(lambda: toggle_fn(btn.get_active()), lambda _r: refresh())
            lb.set_markup(f"<b>{title}</b>\n<small>…</small>"); t._hid = t.connect("toggled", clicked); grid.attach(t, col, row, 1, 1); refresh()
        def wifi_state():
            on = sh_("nmcli -t radio wifi") == "enabled"; con = sh_("nmcli -t -f TYPE,STATE,CONNECTION device | grep -E '^(wifi|ethernet):connected' | head -1 | cut -d: -f3")
            return on, con or ("Wi-Fi on" if on else "Wi-Fi off")
        tile("network-wireless-symbolic", "Network", wifi_state, lambda on: sh_(f"nmcli radio wifi {'on' if on else 'off'}"), 0, 0)
        tile("bluetooth-active-symbolic", "Bluetooth", lambda: ((lambda o: (o, "On" if o else "Off"))("Powered: yes" in sh_("timeout 5 bluetoothctl show 2>/dev/null"))), lambda on: sh_(f"timeout 5 bluetoothctl power {'on' if on else 'off'}"), 1, 0)
        tile("notifications-disabled-symbolic", "Do Not Disturb", lambda: (self.dnd, "On" if self.dnd else "Off"), lambda on: setattr(self, "dnd", on), 0, 1)
        tile("weather-clear-night-symbolic", "Dark glass", lambda: (AQ.settings()["glass"] <= 40, "More tint" if AQ.settings()["glass"] <= 40 else "Clearer"), lambda on: AQ.save(glass=30 if on else 65), 1, 1)
        ns = lambda: {**MAC.NIGHT_DEFAULT, **conf().get("night_shift", {})}
        tile("night-light-symbolic", "Night Shift", lambda: (MAC.night_active(ns()), "On" if MAC.night_active(ns()) else (f"From {ns()['from']}" if ns()["scheduled"] else "Off")), lambda on: conf_set(night_shift={**ns(), "on": on, "paused": "" if on else MAC.pause_until(ns())}), 0, 2)
        rec = lambda: subprocess.run(["/usr/lib/mercury/screen-record", "status"], capture_output=True, text=True).stdout.startswith("Recording")
        tile("media-record-symbolic", "Screen Recording", lambda: (rec(), "Recording" if rec() else "Ctrl+Print"), lambda on: launch(["/usr/lib/mercury/screen-record", "start" if on else "stop"]), 1, 2)
        def awake(on):   # held by one systemd-inhibit process: stopping it (or the shell) lets the PC sleep again
            p = getattr(self, "_awake", None)
            if on and not (p and p.poll() is None): self._awake = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=Mercury", "--why=Keep Awake is on", "sleep", "infinity"])
            if not on and p: p.terminate(); self._awake = None; sh_("xset s on +dpms")
            if on: sh_("xset s off -dpms")
        is_awake = lambda: bool(getattr(self, "_awake", None) and self._awake.poll() is None)
        tile("preferences-desktop-screensaver-symbolic", "Keep Awake", lambda: (is_awake(), "Screen stays on" if is_awake() else "Off"), awake, 0, 3)
        air = lambda: "enabled" not in sh_("nmcli -t radio all")
        tile("airplane-mode-symbolic", "Airplane Mode", lambda: (air(), "All radios off" if air() else "Off"), lambda on: sh_(f"nmcli radio all {'off' if on else 'on'}; timeout 5 bluetoothctl power {'off' if on else 'on'} >/dev/null 2>&1"), 1, 3)
        tile("view-grid-symbolic", "Tiling", lambda: (bool(conf().get("tiling")), "Windows share the screen" if conf().get("tiling") else "Off"), lambda on: (conf_set(tiling=on), GLib.idle_add(self.retile)), 0, 4)
        def slider(icon, get, setf):
            r = Gtk.Box(spacing=int(8 * S)); r.get_style_context().add_class("cc-row"); im = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR); sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1); sc.set_draw_value(False); sc.set_hexpand(True)
            try: sc.set_value(get())
            except Exception: pass
            sc.connect("value-changed", lambda w: setf(int(w.get_value()))); r.pack_start(im, False, False, 0); r.pack_start(sc, True, True, 0); v.pack_start(r, False, False, 0)
        def vol():
            m = re.search(r"([\d.]+)", sh_("wpctl get-volume @DEFAULT_AUDIO_SINK@")); return float(m.group(1)) * 100 if m else 0
        slider("audio-volume-high-symbolic", vol, lambda n: subprocess.Popen(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{n}%"]))
        def bri():
            cur, mx = sh_("brightnessctl -c backlight g 2>/dev/null"), sh_("brightnessctl -c backlight m 2>/dev/null"); return int(cur) * 100 / int(mx) if cur.isdigit() and mx.isdigit() and int(mx) else 100
        slider("display-brightness-symbolic", bri, lambda n: subprocess.Popen(["sh", "-c", f"brightnessctl -c backlight set {max(n, 5)}% >/dev/null 2>&1 || for o in $(xrandr | awk '/ connected/{{print $1}}'); do xrandr --output $o --brightness {max(n, 20) / 100}; done"]))
        slider("applications-graphics-symbolic", lambda: AQ.settings()["glass"], lambda n: AQ.save(glass=n))
        row = Gtk.Box(spacing=int(8 * S), homogeneous=True)
        for icon, tip, fn in (("applets-screenshooter-symbolic", "Screenshot", lambda: launch("trident-screenshot")), ("preferences-system-symbolic", "Settings", lambda: launch("trident-settings")), ("system-lock-screen-symbolic", "Lock", lambda: launch("dm-tool lock")), ("view-refresh-symbolic", "Rotate screen (Ctrl+R)", rotate_next)):
            bt = Gtk.Button(); bt.get_style_context().add_class("cc-tile"); bt.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR)); bt.set_tooltip_text(tip); bt.connect("clicked", lambda _b, fn=fn: (self.close_popups(), fn())); row.pack_start(bt, True, True, 0)
        v.pack_start(row, False, False, 0); v.show_all()
    def _resize_popup(self):
        for p in self.popups:
            if p.get_window(): p.resize(1, 1)
    def pop_net(self, b):
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); self.popover(b, v); v.pack_start(text("Network", 15, bold=True, S=self.S), False, False, 0); st = text("Reading…", 13, S=self.S); v.pack_start(st, False, False, 0)
        o = Gtk.Button(label="Open Network Manager"); o.connect("clicked", lambda *_: (self.close_popups(), launch("trident-network"))); v.pack_end(o, False, False, 0); v.show_all()
        run_async(lambda: subprocess.run("nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device | grep -v ':loopback:' | cut -d: -f2-4 | tr ':' ' '", shell=True, capture_output=True, text=True).stdout.strip() or "No network devices were found.", lambda t: st.set_text(t))
    def pop_vol(self, b):
        from trident import audio as AU
        S = self.S; v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(6 * S)); self.popover(b, v); v.pack_start(text("Sound", 15, bold=True, S=S), False, False, 0)
        st = AU.volume("sink")
        if st is None: v.pack_start(text("No sound device was found.", 13, S=S), False, False, 0)
        else:
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1); sc.set_draw_value(False); sc.set_size_request(int(320 * S), -1); sc.set_value(st[0]); sc.connect("value-changed", lambda s_: AU.set_volume("sink", s_.get_value())); v.pack_start(sc, False, False, 0)
            mu = Gtk.CheckButton(label="Mute"); mu.set_active(st[1]); mu.connect("toggled", lambda c: AU.set_mute("sink", c.get_active())); v.pack_start(mu, False, False, 0)
        for kind, title in (("sink", "Output"), ("source", "Input")):
            devs = AU.devices(kind)
            if not devs: continue
            h = text(title, 12, bold=True, S=S); h.set_margin_top(int(8 * S)); v.pack_start(h, False, False, 0); grp = None
            for d in devs:
                rb = Gtk.RadioButton.new_with_label_from_widget(grp, d["label"]); grp = grp or rb; rb.set_active(d["default"])
                rb.connect("toggled", lambda w, d=d, k=kind: w.get_active() and AU.use(k, d)); v.pack_start(rb, False, False, 0)
        o = Gtk.Button(label="Sound settings"); o.set_margin_top(int(8 * S)); o.connect("clicked", lambda *_: (self.close_popups(), launch("trident-settings --page sound"))); v.pack_end(o, False, False, 0); v.show_all()
    def media_key(self, what, step):
        """Change volume or brightness, then show the macOS-style bezel: a glass square with the icon and a level bar."""
        def sh_(c):
            try: return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=3).stdout.strip()
            except subprocess.TimeoutExpired: return ""
        def work():
            if what == "bri":
                if not sh_("brightnessctl -c backlight -q set " + step + " >/dev/null 2>&1 && echo ok"): return None   # no backlight (most desktops): nothing to show
                cur, mx = sh_("brightnessctl -c backlight g"), sh_("brightnessctl -c backlight m"); return ("display-brightness-symbolic", int(cur) / int(mx) if cur.isdigit() and mx.isdigit() and int(mx) else 0)
            if what == "mute": sh_("wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle")
            else: sh_(f"wpctl set-mute @DEFAULT_AUDIO_SINK@ 0; wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ {step}")
            r = sh_("wpctl get-volume @DEFAULT_AUDIO_SINK@"); m = re.search(r"([\d.]+)", r)
            if not m: return None
            v = float(m.group(1)); return ("audio-volume-muted-symbolic" if "MUTED" in r or v == 0 else f"audio-volume-{'high' if v > .66 else 'medium' if v > .33 else 'low'}-symbolic", 0 if "MUTED" in r else v)
        run_async(work, lambda r: r and self.bezel(*r))
    def bezel(self, icon, level):
        S = self.S; w = getattr(self, "_bezel", None)
        if w is None:
            w = self._bezel = Gtk.Window(type=Gtk.WindowType.POPUP); AQ.glass_window(w, radius=int(28 * S)); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(14 * S)); v.set_size_request(int(180 * S), int(180 * S))
            w.img = Gtk.Image(); w.img.set_pixel_size(int(72 * S)); w.img.set_vexpand(True); w.bar = Gtk.LevelBar(); w.bar.set_min_value(0); w.bar.set_max_value(16); w.bar.set_size_request(int(140 * S), int(6 * S)); w.bar.set_halign(Gtk.Align.CENTER)
            for o in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, Gtk.LEVEL_BAR_OFFSET_FULL): w.bar.remove_offset_value(o)   # one colour, not traffic lights
            v.pack_start(w.img, True, True, 0); v.pack_start(w.bar, False, False, 0); w.add(framed("aq-panel", v, 18 * S)); w.set_size_request(int(200 * S), int(200 * S)); w.set_resizable(False); w._t = 0
        w.img.set_from_icon_name(icon, Gtk.IconSize.DIALOG); w.img.set_pixel_size(int(72 * S)); w.bar.set_value(round(min(1, max(0, level)) * 16))
        if not w.get_visible():
            w.show_all(); ww, wh = w.get_size(); w.move(ORIGIN[0] + (self.W - ww) // 2, ORIGIN[1] + int(self.H * .72)); AQ.fade_in(w)
        if w._t: GLib.source_remove(w._t)
        def hide(): w._t = 0; AQ.fade_out(w, w.hide); return False
        w._t = GLib.timeout_add(1300, hide)
    def pop_cal(self, b): self.pop_center(b)
    def pop_notes(self, b): self.pop_center(b)
    def note_icon(self, n):
        """The sender's own icon when it sent one or has an app of the same name, else a generic bell."""
        th = Gtk.IconTheme.get_default()
        for c in (n.get("icon"), (n["app"] or "").lower().replace(" ", "-"), "preferences-system-notifications"):
            if c and (c.startswith("/") and os.path.exists(c) or th.has_icon(c)): return Gio.FileIcon.new(Gio.File.new_for_path(c)) if c.startswith("/") else Gio.ThemedIcon.new(c)
        return Gio.ThemedIcon.new("preferences-system-notifications")
    def pop_center(self, b):
        """Notification Center, like macOS: today's date and a month calendar on the left, notification cards
        grouped by app on the right, each with its own dismiss button."""
        S = self.S; h = Gtk.Box(spacing=int(16 * S)); self.popover(b, h); now = datetime.datetime.now()
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(8 * S)); h.pack_start(left, False, False, 0)
        left.pack_start(text(now.strftime("%A").upper(), 12, bold=True, S=S, color="#ff6b5e"), False, False, 0); left.pack_start(text(now.strftime("%B %-d"), 26, bold=True, S=S), False, False, 0)
        cal = Gtk.Calendar(); cal.get_style_context().add_class("nc-cal"); left.pack_start(framed("cc-tile", cal, 6 * S), False, False, 0)
        def sysw():   # a small "at a glance" widget: only facts read from this PC
            try: bat = open(next(iter(sorted(__import__("glob").glob("/sys/class/power_supply/BAT*/capacity"))))).read().strip() + "% battery"
            except (StopIteration, OSError): bat = "Plugged in"
            st = os.statvfs(os.path.expanduser("~")); free = st.f_bavail * st.f_frsize / 1e9
            up = float(open("/proc/uptime").read().split()[0]); return f"{bat}\n{free:,.0f} GB free\nUp {int(up // 3600)} h {int(up % 3600 // 60)} min"
        try: glance = sysw()
        except OSError: glance = ""
        if glance: left.pack_start(framed("cc-tile", text(glance, 13, S=S), 10 * S), False, False, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(8 * S)); right.set_size_request(int(400 * S), -1); h.pack_start(right, True, True, 0)
        head = Gtk.Box(); head.pack_start(text("Notifications", 15, bold=True, S=S), False, False, 0); right.pack_start(head, False, False, 0)
        sw = Gtk.ScrolledWindow(); sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sw.set_propagate_natural_height(True); sw.set_max_content_height(int(560 * S)); right.pack_start(sw, True, True, 0)
        lst = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(8 * S)); sw.add(lst)
        def fill():
            for c in lst.get_children(): c.destroy()
            if not self.notes:
                e = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(6 * S)); e.set_margin_top(int(40 * S)); im = Gtk.Image.new_from_icon_name("notifications-disabled-symbolic", Gtk.IconSize.DIALOG); im.set_opacity(.5); e.pack_start(im, False, False, 0); e.pack_start(text("No new notifications", 14, S=S, color="#a9adb7"), False, False, 0); lst.pack_start(e, False, False, 0)
            groups = {}
            for n in reversed(self.notes[-40:]): groups.setdefault(n["app"] or "Mercury", []).append(n)
            for app, ns in groups.items():
                for k, n in enumerate(ns[:3]):   # newest three per app; the rest are counted on the last card
                    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(3 * S)); top = Gtk.Box(spacing=int(8 * S)); card.pack_start(top, False, False, 0)
                    top.pack_start(Gtk.Image.new_from_pixbuf(AQ.tinted_icon(self.note_icon(n), int(20 * S))), False, False, 0); top.pack_start(text(app.upper(), 11, bold=True, S=S, color="#c9ccd3"), False, False, 0)
                    x = Gtk.Button(); x.get_style_context().add_class("aq-btn"); x.set_relief(Gtk.ReliefStyle.NONE); x.add(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)); x.set_tooltip_text("Dismiss")
                    x.connect("clicked", lambda _b, n=n: (self.notes.remove(n) if n in self.notes else None, fill(), self.bell.set_visible(bool(self.notes)), self._resize_popup())); top.pack_end(x, False, False, 0); top.pack_end(text(n["t"], 11, S=S, color="#a9adb7"), False, False, 0)
                    card.pack_start(text(n["sum"], 14, bold=True, S=S, width=360), False, False, 0)
                    if n["body"]: card.pack_start(text(n["body"], 13, S=S, width=360, color="#c9ccd3"), False, False, 0)
                    acts = self.note_buttons(n, lambda: (fill(), self._resize_popup()), 360)
                    if acts: card.pack_start(acts, False, False, int(4 * S))
                    if k == 2 and len(ns) > 3: card.pack_start(text(f"{len(ns) - 3} more from {app}", 12, S=S, color="#a9adb7"), False, False, 0)
                    lst.pack_start(framed("cc-tile", card, 10 * S), False, False, 0)
            lst.show_all()
        fill()
        if self.notes:
            c = Gtk.Button(label="Clear all"); c.get_style_context().add_class("aq-btn"); c.connect("clicked", lambda *_: (self.notes.clear(), self.bell.hide(), self.close_popups())); head.pack_end(c, False, False, 0)
        h.show_all()
    # ---- notifications server
    def bus_setup(self):
        self.ni = Gio.DBusNodeInfo.new_for_xml(NOTIF_XML).interfaces[0]; Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.Notifications", Gio.BusNameOwnerFlags.REPLACE, self.on_bus, None, None)
    def on_bus(self, conn, name): self.conn = conn; conn.register_object("/org/freedesktop/Notifications", self.ni, self.on_call, None, None)
    def on_call(self, conn, sender, path, iface, method, params, inv):
        p = params.unpack()
        if method == "GetCapabilities": inv.return_value(GLib.Variant("(as)", (["body", "actions"],)))
        elif method == "GetServerInformation": inv.return_value(GLib.Variant("(ssss)", ("Trident", "Metalworks", "1.0", "1.2")))
        elif method == "Notify":
            self.nid += 1; nid = p[1] or self.nid; self.notify(p[0], p[3], p[4], p[7], icon=p[2], nid=nid, actions=list(zip(p[5][0::2], p[5][1::2]))); inv.return_value(GLib.Variant("(u)", (nid,)))
        elif method == "CloseNotification": inv.return_value(None)
    def note_signal(self, name, nid, arg):
        """ActionInvoked (nid, key) / NotificationClosed (nid, reason), so the app that sent it hears back."""
        conn = getattr(self, "conn", None)
        if conn and nid: conn.emit_signal(None, "/org/freedesktop/Notifications", "org.freedesktop.Notifications", name, GLib.Variant("(us)" if name == "ActionInvoked" else "(uu)", (nid, arg)))
    def note_buttons(self, n, after, width):
        row = Gtk.Box(spacing=int(8 * self.S))
        for key, label in n.get("actions", []):
            if key == "default": continue
            b = Gtk.Button(label=label); b.get_style_context().add_class("aq-btn"); row.pack_start(b, True, True, 0)
            def hit(_b, key=key):
                if n in self.notes: self.notes.remove(n)
                self.bell.set_visible(bool(self.notes)); self.note_signal("ActionInvoked", n["nid"], key); self.note_signal("NotificationClosed", n["nid"], 2); after()
            b.connect("clicked", hit)
        return row if row.get_children() else None
    def notify(self, app, summary, body, timeout, icon="", nid=0, actions=()):
        self.notes.append(dict(app=app, sum=summary, body=body, icon=icon, nid=nid, actions=list(actions), t=datetime.datetime.now().strftime("%-I:%M %p"))); S = self.S; self.bell.show(); note = self.notes[-1]
        if self.dnd: return
        w = Gtk.Window(); w.set_type_hint(Gdk.WindowTypeHint.DOCK); w.stick(); w.set_decorated(False); w.set_keep_above(True); w.set_accept_focus(False); w.set_skip_taskbar_hint(True); b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=int(14 * S))
        top = Gtk.Box(spacing=int(8 * S)); top.pack_start(Gtk.Image.new_from_pixbuf(AQ.tinted_icon(self.note_icon(self.notes[-1]), int(18 * S))), False, False, 0); top.pack_start(text((app or "Mercury").upper(), 11, bold=True, S=S, color="#c9ccd3"), False, False, 0); top.pack_end(text("now", 11, S=S, color="#a9adb7"), False, False, 0); b.pack_start(top, False, False, 0)   # macOS-style: who sent it, then what
        b.pack_start(text(summary, 15, bold=True, S=S, width=540), False, False, 0)
        if body: b.pack_start(text(body, 13, S=S, width=540, color="#c9ccd3"), False, False, 0)
        acts = self.note_buttons(note, lambda: w.destroy(), 540)
        if acts: b.pack_start(acts, False, False, int(4 * S))
        AQ.glass_window(w, radius=int(22 * S)); live = self.__dict__.setdefault("toasts", [])
        y0, x = ORIGIN[1] + int((BAR_H + 2 * GAP + 4) * S), ORIGIN[0] + self.W - int(660 * S)   # left of the dock
        at = (x, y0 + sum(t.get_allocated_height() + int(10 * S) for t in live if t.get_visible())); live.append(w)   # stack under the ones still showing
        def reflow(*_):
            if w in live: live.remove(w)
            y = y0
            for t in live: t.move(x, y); y += t.get_allocated_height() + int(10 * S)   # the rest slide up into the gap
        w.connect("destroy", reflow); o = Gtk.Box(); o.add(b); w.add(o); w.add_events(Gdk.EventMask.BUTTON_PRESS_MASK); w.connect("button-press-event", lambda *_: (w.destroy(), True)[1]); w.set_tooltip_text("Click to dismiss"); w.move(*at); w.show_all();   # the window's first box is the glass pill, so the padded box goes inside it
        w.move(*at); AQ.fade_in(w, dy=-int(16 * S), at=at); acts and timeout == 0 or GLib.timeout_add(timeout if timeout and timeout > 0 else 6000, lambda: (w in live and AQ.fade_out(w, w.destroy, dy=-int(12 * S)), False)[1])   # clicked away already: nothing to fade
    def menu_focus_lost(self):
        GLib.timeout_add(120, lambda: (self.menu.hide() if not self.menu.has_toplevel_focus() else None, False)[1]); return False
    def take_power_keys(self):
        """The power, sleep and hibernate keys and the lid go through Mercury's own screens ("Mercury is going to sleep....").
        A logind inhibitor holds them only while this shell runs; if it stops, logind handles them again as before."""
        def power(what): subprocess.Popen(["/usr/lib/mercury/power", what])
        def can(m):
            try: return Gio.bus_get_sync(Gio.BusType.SYSTEM).call_sync("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", m, None, GLib.VariantType("(s)"), 0, 2000).unpack()[0] == "yes"
            except GLib.Error: return False
        keys = {"XF86PowerOff": lambda: power("poweroff"), "XF86Sleep": lambda: power("suspend"), "XF86Suspend": lambda: power("suspend"),
                "XF86Hibernate": lambda: power("hibernate" if can("CanHibernate") else "suspend")}
        bound = []
        for k, f in keys.items():
            try:
                if Keybinder.bind(k, lambda _k, f=f: f()): bound.append(k)
            except Exception: pass
        what = ["handle-power-key"] * ("XF86PowerOff" in bound) + ["handle-suspend-key"] * any(k in bound for k in ("XF86Sleep", "XF86Suspend")) + ["handle-hibernate-key"] * ("XF86Hibernate" in bound)
        try:   # the lid, through UPower; logind keeps it when there's no lid or no UPower
            up = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SYSTEM, 0, None, "org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower", None)
            if up.get_cached_property("LidIsPresent") and up.get_cached_property("LidIsPresent").unpack():
                def lid(p, changed, _inv):
                    c = changed.unpack()
                    if c.get("LidIsClosed") and not self.docked(): power("suspend")
                up.connect("g-properties-changed", lid); self._upower = up; what.append("handle-lid-switch")
        except GLib.Error: pass
        if not what: return
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
            r, fds = bus.call_with_unix_fd_list_sync("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "Inhibit",
                                                     GLib.Variant("(ssss)", (":".join(what), "Mercury", "Mercury shows its own shutdown and sleep screens", "block")), GLib.VariantType("(h)"), 0, 3000, None, None)
            self._power_inhibit = fds.get(r.unpack()[0])   # held open for the life of the shell
        except GLib.Error as e: print("power keys stay with logind:", e.message)
    def lock(self): self._idle_locked = True; launch("dm-tool lock")   # the idle timer must not lock again over a lock screen that is already up
    def auto_lock(self):
        """Locks before the computer sleeps or hibernates (a logind delay holds sleep back until the lock is up), and after the
        idle time chosen in Settings > Lock screen. Keep Awake, and any app holding an idle inhibitor (a video, a call), stop the idle lock."""
        import ctypes
        try:
            xss = ctypes.CDLL("libXss.so.1"); xlib = ctypes.CDLL("libX11.so.6")
            class Info(ctypes.Structure): _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int), ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("eventMask", ctypes.c_ulong)]
            xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(Info); xlib.XOpenDisplay.restype = ctypes.c_void_p; xlib.XDefaultRootWindow.restype = ctypes.c_ulong; xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Info)]
            dpy = xlib.XOpenDisplay(None); info = xss.XScreenSaverAllocInfo()
            def idle_ms(): return info.contents.idle if dpy and xss.XScreenSaverQueryInfo(dpy, xlib.XDefaultRootWindow(dpy), info) else 0
        except OSError: idle_ms = lambda: 0
        try: bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        except GLib.Error: bus = None
        def held():
            try: return "idle" in bus.call_sync("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.freedesktop.login1.Manager", "BlockInhibited")), None, 0, 2000).unpack()[0]
            except (GLib.Error, AttributeError): return False
        self._idle_locked = False
        def tick():
            mins = float(conf().get("lock_minutes", 10)); ms = idle_ms(); awake = getattr(self, "_awake", None)
            if ms < min(5000, mins * 30000): self._idle_locked = False
            elif mins and not self._idle_locked and ms >= mins * 60000 and not (awake and awake.poll() is None) and not held(): self._idle_locked = True; self.lock()
            return True
        GLib.timeout_add_seconds(int(os.environ.get("MERCURY_IDLE_TICK", 10)), tick)
        if not bus: return
        def delay():
            try:
                r, fds = bus.call_with_unix_fd_list_sync("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "Inhibit",
                                                         GLib.Variant("(ssss)", ("sleep", "Mercury", "Locks the screen before sleep", "delay")), GLib.VariantType("(h)"), 0, 3000, None, None)
                self._sleep_delay = fds.get(r.unpack()[0])
            except GLib.Error as e: self._sleep_delay = None; print("no lock before sleep:", e.message)
        def sleeping(_c, _s, _p, _i, _sig, args):
            if args.unpack()[0]:
                self.lock(); fd = getattr(self, "_sleep_delay", None); self._sleep_delay = None
                if fd is not None: GLib.timeout_add(1200, lambda: (os.close(fd), False)[1])   # the lock screen is up by then; sleep may go ahead
            else: delay()
        bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep", "/org/freedesktop/login1", None, 0, sleeping); delay()
    def docked(self):
        """An external screen is connected (logind's Docked): closing the lid then doesn't sleep, as before."""
        try: return Gio.bus_get_sync(Gio.BusType.SYSTEM).call_sync("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.freedesktop.login1.Manager", "Docked")), None, 0, 2000).unpack()[0]
        except GLib.Error: return False
    def confirm_power(self, what):
        self.menu.hide()
        title, body, ok = {"reboot": ("Restart now?", "Apps will close. Unsaved work will be lost.", "Restart"), "poweroff": ("Shut down now?", "Apps will close. Unsaved work will be lost.", "Shut down")}[what]
        from trident import systems as SY
        other = SY.others() if what == "reboot" else []
        if other: body += " To start " + " or ".join(n for _, n in other[:2]) + " instead, pick it below. The restart after that comes back to Mercury."
        r = AQ.dialog(None, title, body, (("Cancel", False), *((f"Restart into {n}", num) for num, n in other[:2]), (ok, True)), icon={"reboot": "system-reboot-symbolic", "poweroff": "system-shutdown-symbolic"}[what], danger=True)
        if r is True: subprocess.Popen(["/usr/lib/mercury/power", what])
        elif r: err = SY.restart_into(r); err and AQ.dialog(None, "That didn't work", err, (("OK", True),))
    def logout(self):
        self.menu.hide()
        if AQ.dialog(None, "Log out now?", "Apps will close. Unsaved work will be lost.", (("Cancel", False), ("Log out", True)), icon="system-log-out-symbolic", danger=True): subprocess.Popen(["/usr/lib/mercury/power", "logout"])
def _akeys(a, name=False):
    """What a launcher's windows are called. A launcher that opens a page in a browser (Cinnabar Docs, EyeCandy...) is
    matched by its own id only: matching on the program would claim every window of that browser."""
    web = re.search(r"(quicksilver|https?)://", a.get_commandline() or "")
    k = {a.get_id()[:-8].lower(), (a.get_startup_wm_class() or "").lower()} | (set() if web else {(a.get_executable() or "").split("/")[-1].lower()}) | ({a.get_display_name().lower()} if name else set())
    return k - {""}
def app_processes(pid):
    """The app's whole family: the window's process, everything it started, and its other processes (same program, same user)."""
    kids = {}; exe = {}
    for d in os.listdir("/proc"):
        if not d.isdigit(): continue
        try:
            st = open(f"/proc/{d}/stat").read(); kids.setdefault(int(st[st.rindex(")") + 2:].split()[1]), []).append(int(d))
            if os.stat(f"/proc/{d}").st_uid == os.getuid(): exe[int(d)] = os.readlink(f"/proc/{d}/exe")
        except (OSError, ValueError): pass
    out, todo = set(), [pid]
    while todo:
        p = todo.pop()
        if p in out: continue
        out.add(p); todo += kids.get(p, [])
    mine = exe.get(pid)
    if mine and not mine.startswith(("/usr/bin/python", "/usr/bin/bash", "/bin/bash", "/usr/bin/sh")): out |= {p for p, e in exe.items() if e == mine}
    out.discard(os.getpid()); return sorted(out)
def flatpak_id(pid):
    try:
        for l in open(f"/proc/{pid}/cgroup"):
            m = re.search(r"app-flatpak-([\w.]+)-\d+\.scope", l)
            if m: return m.group(1)
    except OSError: pass
    return None
def _app_for(w, apps):
    k = _wkeys(w)
    return next((a for a in apps.values() if _akeys(a) & k), None)
BROWSER = re.compile(r"\s[—–-]\s(Quicksilver|Google Chrome|Chromium|Mozilla Firefox|Firefox|Brave|Microsoft\s?Edge|Vivaldi|Opera)( \(Private\))?$")
def _is_browser(w, ai):
    return bool(BROWSER.search(w.get_name() or "")) or bool(_wkeys(w) & {"quicksilver", "org.mercury.quicksilver", "google-chrome", "chromium", "firefox", "firefox-esr", "brave-browser", "microsoft-edge", "vivaldi-stable", "opera"})
def _wkeys(w):
    k = set()
    for x in (w.get_class_group_name(), w.get_class_instance_name(), w.get_application().get_name() if w.get_application() else None):
        if x: k.add(x.lower().replace(" ", "-"))
    return k
def main():
    Shell()
    try: ver = open("/etc/mercury/version").read().strip() or "1"
    except OSError: ver = "1"
    seen = os.path.expanduser(f"~/.config/mercury/seen-whatsnew-{ver}")   # once per account per release
    if not os.path.exists(seen) and not os.path.exists("/etc/mercury/live"):
        os.makedirs(os.path.dirname(seen), exist_ok=True); open(seen, "w").close(); GLib.timeout_add_seconds(4, lambda: (launch([sys.executable, "-m", "trident.apps.whatsnew"]), False)[1])
    Gtk.main()
if __name__ == "__main__": main()
