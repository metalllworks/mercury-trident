#!/usr/bin/env python3
"""The lock screen (Lock screen (GUI).png and Lock screen (Device Info).png). A real LightDM greeter: sign-in goes through PAM,
never through this code. Each user can pick its wallpaper in Settings; it lands in LightDM's shared folder for that user."""
import datetime, grp, math, os, pwd, subprocess, sys, time
from trident.ui import *
gi.require_version("LightDM", "1")
from gi.repository import LightDM
HIDDEN = {"oobe", "lightdm", "root"}  # system accounts never belong on the lock screen
class Circle(Gtk.DrawingArea):
    def __init__(self, size, letter=None, plus=False, picture=None):
        super().__init__(); self.d, self.letter, self.plus = size, letter, plus; self.pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(picture, size, size, False) if picture and os.path.exists(picture) else None; self.set_size_request(size, size); self.connect("draw", self.draw)
    def draw(self, w, cr):
        d = self.d; r = d / 2; lw = max(2.0, d * .022); cr.arc(r, r, r - lw / 2, 0, 2 * math.pi); cr.set_source_rgb(0, 0, 0); cr.fill_preserve(); cr.set_source_rgb(1, 1, 1); cr.set_line_width(lw); cr.stroke()
        if self.pb: cr.save(); cr.arc(r, r, r - lw, 0, 2 * math.pi); cr.clip(); Gdk.cairo_set_source_pixbuf(cr, self.pb, 0, 0); cr.paint(); cr.restore()
        elif self.plus: cr.set_line_width(max(2.0, d * .02)); cr.move_to(r, r - d * .075); cr.line_to(r, r + d * .075); cr.move_to(r - d * .075, r); cr.line_to(r + d * .075, r); cr.stroke()
        elif self.letter:
            lay = w.create_pango_layout(self.letter); lay.set_font_description(Pango.FontDescription(f"Mercury UI {int(d * .3)}")); tw, th = lay.get_pixel_size(); cr.move_to(r - tw / 2, r - th / 2); PangoCairo.show_layout(cr, lay)
class Entrance(Gtk.DrawingArea):
    """The tail of the start-up animation (21.png): the darkness fades out while the grey trident slides from the middle of
    the screen to its place behind the tips, where it stays."""
    def __init__(self, S):
        super().__init__(); self.S = S; self.t0 = None; self.k = 0.0; self.connect("draw", self.draw)
        self.pb = GdkPixbuf.Pixbuf.new_from_file(asset("trident-outline.png")); GLib.timeout_add(16, self.step)
    def step(self):
        if self.t0 is None: self.t0 = time.monotonic()
        self.k = min(1.0, (time.monotonic() - self.t0) / .8); self.queue_draw(); return self.k < 1
    def draw(self, w, cr):
        S = self.S; W, H = self.get_allocated_width(), self.get_allocated_height(); e = 1 - (1 - self.k) ** 3
        dark = max(0.0, 1 - self.k / .55)
        if dark: cr.set_source_rgba(0, 0, 0, dark); cr.paint()
        h0, h1 = H * .32, 112 * S; h = h0 + (h1 - h0) * e; sw = self.pb.get_width() * h / self.pb.get_height()
        x0, y0, x1, y1 = W / 2 - self.pb.get_width() * h0 / self.pb.get_height() / 2, H / 2 - h0 / 2, 5 * S, H - h1 + 2 * S
        cr.save(); cr.translate(x0 + (x1 - x0) * e, y0 + (y1 - y0) * e); s = h / self.pb.get_height(); cr.scale(s, s); Gdk.cairo_set_source_pixbuf(cr, self.pb, 0, 0); cr.paint_with_alpha(.5 - .2 * e); cr.restore()
        return False
def AQ_fade(w, ms=180):
    """A widget eases in."""
    t0 = time.monotonic(); w.set_opacity(0)
    def step(): k = min(1, (time.monotonic() - t0) * 1000 / ms); w.set_opacity(1 - (1 - k) ** 3); return k < 1
    GLib.timeout_add(12, step)
TIPS = ("Tip: The Win/Super key is called the Mercury key on here.", "Tip: Click Mercury+D to switch between desks quickly.",
        "Tip: Press Mercury+Space to search apps, files and settings.", "Tip: Press Mercury+V to see what you copied and copy it again.",
        "Tip: Press Mercury+L to lock the computer.", "Tip: Press Mercury+E to open the File Manager.", "Tip: Press Mercury+Period for emoji.")
class Greeter(Gtk.Window):
    def __init__(self):
        super().__init__(); self.W, self.H, self.S = screen_scale(); self.set_default_size(self.W, self.H); self.set_decorated(False); self.fullscreen(); apply_css(); self.get_screen().get_root_window().set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "default"))
        self.gr = LightDM.Greeter(); self.gr.connect("show-prompt", self.on_prompt); self.gr.connect("show-message", self.on_message); self.gr.connect("authentication-complete", self.on_auth)
        try: self.gr.connect_to_daemon_sync()
        except GLib.Error as e: print("no daemon:", e, file=sys.stderr)
        self.stage = Stage(Background(self.wallpaper())); self.add(self.stage); self.intro = Entrance(self.S); self.stage.add_overlay(self.intro); self.stage.set_overlay_pass_through(self.intro, True)
        self.sel = None; self.password_pending = None; self.draw_static(); GLib.timeout_add_seconds(1, self.tick); self.tick(); self.connect("key-press-event", self.on_key); on_screen_change(self, self.relayout)
    def wallpaper(self):
        """The lock-screen picture the user chose in Settings (LightDM's shared folder for them), else the design's blurred branches."""
        us = self.users(); hint = None
        try: hint = self.gr.get_select_user_hint()
        except Exception: pass
        for name in [hint] + [u["name"] for u in us]:
            if not name: continue
            try: d = self.gr.ensure_shared_data_dir_sync(name)
            except Exception: d = None
            if d and os.path.isfile(os.path.join(d, "lock-wallpaper.png")): return os.path.join(d, "lock-wallpaper.png")
        return "background-blur.png"
    def info(self):
        """Device Info, top right: the toggle, and under it the lines from the design, right-aligned on the wallpaper."""
        S = self.S; head = Gtk.Box(spacing=int(10 * S)); chev = Chevron(S * .55, (0, 0, 0)); head.pack_start(chev, False, False, 0); head.pack_start(self.T("Device Info", 22, color="black"), False, False, 0); head.pack_start(InfoIcon(S * .62, (0, 0, 0)), False, False, 0)
        row = Gtk.Box(); row.set_size_request(int(500 * S), -1); row.pack_end(head, False, False, 0); lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(2 * S)); lines.set_size_request(int(900 * S), -1); lines.set_no_show_all(True)
        def fill():
            from mercury import deviceinfo as DI
            info = dict(DI.summary()); lines.pack_start(self.T(info.get("OS", "Mercury 1").rsplit(" ", 1)[0] + " Trident.", 31, bold=True, color="black", align="right"), False, False, 0)
            for k, v in DI.summary():
                if k in ("CPU", "GPU", "RAM") or k.startswith("Storage"): lines.pack_start(self.T(f"{k if not k.startswith('Storage') else 'Drive #' + k.rstrip(')').split()[-1]}: {v}", 28, color="black", align="right"), False, False, 0)
            for lbl, fn in self.power_items(): lines.pack_start(clickable(self.T(lbl, 24, underline=True, color="black", align="right"), fn), False, False, int(4 * S))
        def toggle():
            if not lines.get_children(): fill()
            on = not lines.get_visible(); chev.set_down(on); lines.set_visible(on); [c.show_all() for c in lines.get_children()] if on else None
        self.info_toggle = toggle; self.stage.put(clickable(row, toggle), 1384, 18); self.stage.put(lines, 984, 70)
    def T(self, s, size, **k): return text(s, size, S=self.S, **k)
    def users(self):
        try: lst = LightDM.UserList.get_instance().get_users()
        except Exception: lst = []
        return [dict(name=u.get_name(), display=u.get_display_name() or u.get_name(), image=u.get_image()) for u in lst if u.get_name() not in HIDDEN] or [dict(name=p.pw_name, display=(p.pw_gecos.split(",")[0] or p.pw_name), image=None) for p in pwd.getpwall() if 1000 <= p.pw_uid < 60000 and p.pw_name not in HIDDEN]
    def row(self, label, circle, on_click):
        """One person on the right edge, as in the design's Add User: the name, then the round button."""
        S = self.S; r = Gtk.Box(spacing=int(36 * S)); r.set_size_request(int(700 * S), -1); circle.set_valign(Gtk.Align.CENTER); r.pack_end(circle, False, False, 0)
        slot = Gtk.Box(); slot.set_valign(Gtk.Align.CENTER); slot.pack_end(label, False, False, 0); r.pack_end(slot, False, False, 0); r.slot = slot
        return clickable(r, on_click), r
    def draw_static(self):
        S = self.S; self.clock = Gtk.Label(); self.date = Gtk.Label(); self.clock.set_xalign(1); self.date.set_xalign(1); self.clock.set_size_request(int(900 * S), -1); self.date.set_size_request(int(900 * S), -1)
        self.stage.put(self.clock, 984, 893); self.stage.put(self.date, 984, 997); self.rows = {}
        w, _r = self.row(self.T("Add User", 30), Circle(int(146 * S), plus=True), self.add_user); self.stage.put(w, 1184, 744); y = 744
        for u in self.users():
            y -= 176; w, r = self.row(self.T(u["display"], 30), Circle(int(146 * S), letter=u["display"][:1].upper(), picture=u["image"]), lambda u=u: self.select(u)); self.stage.put(w, 1184, y); self.rows[u["name"]] = r
        self.top_y = y
        self.tip_labels = [self.T(t, 22) for t in TIPS[:2]]; self.tip_i = 0
        for i, l in enumerate(self.tip_labels): self.stage.put(l, 25, 982 + i * 38)
        if not getattr(self, "_tip_timer", 0): self._tip_timer = GLib.timeout_add_seconds(8, self.next_tips)
        self.info()
    def next_tips(self):
        """The two tips move on to the next two in TIPS; with five or more the lines never show the same tip."""
        self.tip_i = (self.tip_i + 2) % len(TIPS)
        for k, l in enumerate(self.tip_labels): l.set_markup(self.T(TIPS[(self.tip_i + k) % len(TIPS)], 22).get_label()); AQ_fade(l, 400)
        return True
    def power_items(self): return [("Restart", lambda: self.safe(LightDM.restart)), ("Shut down", lambda: self.safe(LightDM.shutdown))]
    def safe(self, fn):
        try: fn()
        except GLib.Error as e: self.say(e.message)
    def tick(self):
        follow_zone(); n = datetime.datetime.now(); S = self.S
        self.clock.set_markup(f'<span font_family="Mercury UI" font_size="{int(84 * S * pt() * 1024)}" weight="bold" foreground="white">{time_text(n)}</span>'); self.date.set_markup(date_markup(n, 31, S)); return True
    def select(self, u):
        """The person's name turns into the password box, right where it was."""
        if self.sel and self.sel["name"] == u["name"]: self.pw.grab_focus(); return   # a click on the box itself: keep it and what is typed
        self.unselect(); self.sel = u; S = self.S; r = self.rows.get(u["name"])
        self.pw = Gtk.Entry(); self.pw.set_visibility(False); self.pw.set_placeholder_text("Password"); self.pw.get_style_context().add_class("keybox"); self.pw.set_size_request(int(420 * S), int(56 * S)); self.pw.connect("activate", lambda *_: self.submit())
        if r: r._name = r.slot.get_children()[0]; r.slot.remove(r._name); r.slot.pack_end(self.pw, False, False, 0); r.get_parent().set_above_child(False); self.pw.show(); AQ_fade(self.pw)   # clicks reach the box
        self.msg = self.T("", 24, width=700, align="right"); self.form = [self.stage.put(self.msg, 1184, self.top_y - 60)]; self.pw.grab_focus(); self.password_pending = None; self.prompted = False
        try: self.gr.authenticate(u["name"])
        except GLib.Error as e: self.say(e.message)
    def unselect(self):
        for x in getattr(self, "form", []): self.stage.fixed.remove(x)
        self.form = []
        r = self.rows.get(self.sel["name"]) if self.sel else None
        if r and getattr(r, "_name", None): r.slot.remove(self.pw); r.slot.pack_end(r._name, False, False, 0); r._name = None; r.get_parent().set_above_child(True)
        self.sel = None
    def submit(self):
        if self.sel is None: return
        v = self.pw.get_text(); self.say("Signing in…")
        try:
            if self.gr.get_is_authenticated(): self.start()
            elif self.gr.get_in_authentication() and self.prompted: self.prompted = False; self.gr.respond(v)
            elif self.gr.get_in_authentication(): self.password_pending = v   # typed before PAM asked: answer when it does
            else: self.gr.authenticate(self.sel["name"]); self.password_pending = v
        except GLib.Error as e: self.say(e.message)
    def say(self, m): 
        if hasattr(self, "msg"): self.msg.set_markup(f'<span font_family="Mercury UI" font_size="{int(24 * self.S * pt() * 1024)}" foreground="white"><b>{markup_escape(m)}</b></span>')
    def on_prompt(self, g, t, ty):
        if self.password_pending is not None: v, self.password_pending = self.password_pending, None; g.respond(v)
        else: self.prompted = True
    def on_message(self, g, t, ty): self.say(t)
    def on_auth(self, g):
        if g.get_is_authenticated(): self.start()
        else:
            self.say("That password isn't right."); self.pw.set_text(""); self.pw.grab_focus(); self.prompted = False; g.authenticate(self.sel["name"])
    def start(self):
        try: self.gr.start_session_sync("trident")
        except GLib.Error as e: self.say("Mercury couldn't start your session: " + e.message)
    def add_user(self):
        """Add User opens the account part of setup. New accounts here aren't administrators."""
        self.hide(); subprocess.call(["python3", "-m", "trident.oobe", "adduser"]); self.show_all(); self.stage.clear(); self.sel = None; self.form = []; self.draw_static(); self.tick()
    def relayout(self):
        self.W, self.H, self.S = screen_scale(); self.stage.S = self.S; self.resize(self.W, self.H); self.stage.bg.cache = None
        self.stage.clear(); self.form = []; self.sel = None; self.draw_static(); self.tick()
    def on_key(self, w, e):
        if is_rotate_key(e): rotate_next(); return True
        if e.keyval == Gdk.KEY_Escape and self.sel: self.unselect()
        elif e.keyval == Gdk.KEY_Return and not self.sel:
            us = self.users()
            if len(us) == 1: self.select(us[0]); return True   # this Return opened the box; it must not also send an empty password
        return False
def main(): w = Greeter(); w.connect("destroy", Gtk.main_quit); w.show_all(); Gtk.main()
if __name__ == "__main__": main()
