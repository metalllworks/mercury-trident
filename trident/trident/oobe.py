#!/usr/bin/env python3
"""First-time setup, following OOBE 1-7. Modes:
   live      from the install media: 1 welcome, 2 network, 3 storage, 4 edition, summary, install
   firstboot on the installed drive: account (5 if online), 6 apps, 7 welcome
   adduser   from the lock screen's Add User button: account, 7 welcome"""
import json, os, re, shlex, subprocess, sys, threading, time
from trident.ui import *
from mercury import accounts
from trident import license as LIC
MIN_GB = 26   # the installer's MIN_ROOT plus the EFI partition, rounded up
HELPER = ["sudo", "-n", "/usr/lib/mercury/oobe-helper"]
INSTALLER = ["sudo", "-n", "/usr/lib/mercury/mercury-install"]
CARD_K = 0.9   # the glass pane covers this much of the screen
FAMILIES = [("Professional Versions.", "Pro", [("Ult. For Pros", "ultimate"), ("Pro. but MORE Pro", "pro"), ("Home For Pros", "home")]), ("Cybersecurity Versions.", "CS", [("Ult. For CS", "ultimate"), ("Pro. For CS", "pro"), ("Home For CS", "home")]),
            ("Home versions.", "", [("Mercury 1 Ultimate", "ultimate"), ("Mercury 1 Pro", "pro"), ("Mercury 1 Home", "home")]), ("Education Versions.", "Edu", [("Ult. For Education", "ultimate"), ("Pro. For Education", "pro"), ("Home For Education", "home")])]
def online():
    r = subprocess.run("nmcli -t -f CONNECTIVITY general status 2>/dev/null", shell=True, capture_output=True, text=True).stdout.strip()
    if r == "full": return True
    return subprocess.run(["curl", "-fsS", "-m", "6", "-o", "/dev/null", "https://deb.debian.org/"], capture_output=True).returncode == 0
class Setup(Gtk.Window):
    def __init__(self, mode):
        super().__init__(); self.mode = mode; self.W, self.H, self.S = screen_scale(); self.S0 = self.S; self.S *= CARD_K; self.set_default_size(self.W, self.H); self.fullscreen(); self.set_decorated(False); apply_css()
        self.bg = Background("background-blur.png"); self.stage = Stage(self.bg); self.add(self.stage); self.fit_card(); self.offline = False; self.sel_disk = None; self.sel_mode = None; self.sel_region = None; self.edition = ("Mercury 1 Home", "home", "", "logo-home.png"); self.key = ""; self.nvram = False; self.disks = None; self.plan = None; self.username = None; self.fullname = None
        self.connect("key-press-event", self.on_key); self.enter_handler = None; on_screen_change(self, self.relayout)
        self.setup_mode = "mercury.setup=1" in open("/proc/cmdline").read().split()   # started by Mercury Setup from another system
        if self.setup_mode: self.nvram = True
        first = {"live": self.s1_welcome, "live-install": self.s2_network, "firstboot": self.first_account, "adduser": self.first_account}[mode]
        if mode == "live-install": self.mode = "live"
        if mode in ("live", "live-install") and os.environ.get("MERCURY_SKIP_HWCHECK") != "1":
            from trident import perf as PF
            self.hw = PF.check(with_gl=False)
            if not self.hw["meets_minimum"]: first = self.unsupported
        first()
    def unsupported(self):
        """Below the minimum specs: Mercury can't be tried or installed here. Only shut down or restart."""
        from trident import perf as PF
        self.page(dark=True, info=False)
        self.put(self.T("This PC can't run Mercury.", 66, bold=True), 46, 300)
        self.put(self.T("\n".join(self.hw["problems"]), 28, width=1500), 46, 420)
        self.put(self.T("Minimum:  " + "   ·   ".join(PF.MINIMUM.values()), 20, width=1700), 46, 640)
        self.put(self.T("Recommended:  " + "   ·   ".join(PF.RECOMMENDED.values()), 20, width=1700), 46, 720)
        self.put(Arrow("Shut down", 1, lambda: subprocess.Popen(["/usr/lib/mercury/power", "poweroff"]), self.S), 1500, 954)
        self.put(Arrow("Restart", -1, lambda: subprocess.Popen(["/usr/lib/mercury/power", "reboot"]), self.S, h=112), 1100, 946)
    def relayout(self):
        """After Ctrl+R turns the screen: resize to the new shape and redraw the current page."""
        self.W, self.H, self.S = screen_scale(); self.S0 = self.S; self.S *= CARD_K; self.fit_card(); self.resize(self.W, self.H); self.bg.cache = None
        cur = getattr(self, "_cur", None)
        if cur and not any(k in cur for k in ("install", "apps", "progress")):
            try: getattr(self, cur)()
            except TypeError: pass
    def on_key(self, w, e):
        if is_rotate_key(e): rotate_next(); return True
        if e.keyval == Gdk.KEY_Return and self.enter_handler: self.enter_handler(); return True
        if e.keyval in (Gdk.KEY_a, Gdk.KEY_A) and e.state & Gdk.ModifierType.MOD4_MASK: self.open_assistant(); return True   # Mercury+A works in setup too, offline
        if e.keyval == Gdk.KEY_Escape and self.mode == "adduser": Gtk.main_quit(); return True
        return False
    def fit_card(self):
        """Every setup screen sits on one pane of glass: the pages keep their 1920x1080 layout, drawn a little smaller inside it."""
        S0 = self.S0; cw, ch = 1920 * self.S, 1080 * self.S; x, y = (self.W - cw) / 2, (self.H - ch) / 2
        self.stage.S = self.S; self.stage.off = (x, y); self.bg.card = (x, y, cw, ch, 40 * S0); self.bg.queue_draw()
    def page(self, dark=False, tint=None, info=True):
        import inspect; self._cur = inspect.stack()[1].function
        self.enter_handler = None; self.stage.clear(); self.bg.__init__ if False else None
        new = "background-dark.png" if dark else "background-blur.png"
        if getattr(self, "_bg", "background-blur.png") != new: self.bg.pb = GdkPixbuf.Pixbuf.new_from_file(asset(new)); self.bg.cache = None; self._bg = new; self.bg.queue_draw()
        if info: device_info_panel(self.stage, self.S, True)   # always white: it sits on the dark glass
    def put(self, w, x, y): return self.stage.put(w, x, y)
    def T(self, s, size, **k): return text(s, size, S=self.S, **k)
    def nav(self, cont=None, back=None, alt=None, alt_label=None, cont_label="Continue"):
        out = {}
        if cont:
            a = Arrow(cont_label, 1, cont, self.S); out["cont"] = self.put(a, 1880 - a.W / self.S, 845 if alt else 954)   # alone, it sits on Back's row
        if back: self.put(Arrow(getattr(self, "_relabel_back", None) or "Back", -1, back, self.S, h=112), 1418, 946); self._relabel_back = None
        if alt:
            a = Arrow(alt_label, 1, alt, self.S); a.danger = alt_label.startswith("Wipe"); self.put(a, 1880 - a.W / self.S, 954)
        return out
    # ---- OOBE 1
    def s1_welcome(self):
        self.page()
        self.put(Picture("trident-outline.png", int(118 * self.S)), 30, 832); self.put(self.T("elcome to your new Mercury device.", 66, bold=True), 144, 858)   # the trident is the W
        self.put(self.T("In this setup, you’ll modify some settings, sign in with an account, then you’re all set. This will take approx. 15 minutes and needs your computer to be on. Also, for the love of god PLEASE don’t turn off your computer mid setup", 27, width=1270), 138, 940)
        a = Arrow("Continue", 1, self.s2_network, self.S); self.put(a, 1880 - a.W / self.S, 954); self.enter_handler = self.s2_network   # same spot as every other Continue
        if self.mode == "live" and os.path.exists("/etc/mercury/live") or os.environ.get("MERCURY_SHOW_TRY"):
            t = self.T("Just try it from this USB", 27, underline=True); tw = t.get_layout().get_pixel_size()[0] / self.S   # measured, so a bigger font can't run into Continue
            self.put(clickable(t, self.try_live), 1880 - tw, 880)   # its own line above Continue: beside it, it ran into the long body text
    def try_live(self):
        """Runs the full desktop from the USB without touching any drive."""
        self.page(info=False); self.put(self.T("Starting Mercury from your USB\u2026", 54, bold=True, align="center", width=1920), 0, 518); self.show_all(); subprocess.Popen([*HELPER, "start-live"])
    # ---- OOBE 2
    def s2_network(self):
        self.page(); self.net_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(14 * self.S)); self.net_scroll = Gtk.ScrolledWindow(); self.net_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); self.net_scroll.set_size_request(int(1200 * self.S), int(620 * self.S)); self.net_scroll.add(self.net_box); self.net_scroll.set_valign(Gtk.Align.END); self.net_scroll.set_placement(Gtk.CornerType.BOTTOM_LEFT); self.put(self.net_scroll, 46, 205)
        self.put(Rule(1212, self.S), 41, 843); self.put(self.T("Let’s get connected.", 66, bold=True), 44, 862)
        after = getattr(self, "after_net", None)
        self.put(self.T("Connect to sign in to Cinnabar. You can also use a local account without internet." if after else "An internet connection would be nice beyond this point, so why don’t you connect to your ethernet or home internet?", 33, width=1220), 46, 945)
        self.nav(self.net_continue, None if after else self.s1_welcome, self.net_offline, "I don’t have internet"); self.enter_handler = self.net_continue; self.show_all(); self.refresh_networks()
    def net_continue(self):
        self.offline = not online(); after = getattr(self, "after_net", None)
        if not after: return self.s3_storage()
        self.after_net = None; self.first_account()
    def net_offline(self):
        self.offline = True; after = getattr(self, "after_net", None)
        if not after: return self.s3_storage()
        self.after_net = None; self.local_account()
    def refresh_networks(self):
        run_async(self._scan, self._show_networks, lambda e: self._show_networks(([], [])))
    def _scan(self):
        sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout
        wifi = []
        for l in sh("nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY device wifi list --rescan yes 2>/dev/null").splitlines():
            f = re.split(r"(?<!\\):", l)
            if len(f) >= 4 and f[1]: wifi.append(dict(active=f[0] == "*", ssid=f[1].replace("\\:", ":"), signal=f[2], sec=f[3]))
        eth = []
        for l in sh("nmcli -t -f DEVICE,TYPE,STATE device 2>/dev/null").splitlines():
            f = l.split(":")
            if len(f) >= 3 and f[1] == "ethernet": eth.append((f[0], f[2].split(" ")[0]))
        return wifi, eth
    def _show_networks(self, r):
        wifi, eth = r
        for c in self.net_box.get_children(): self.net_box.remove(c)
        seen = set(); self.net_box.pack_end(Gtk.Box(), False, False, 0)
        rows = []
        for w in sorted(wifi, key=lambda w: -int(w["signal"] or 0)):
            if w["ssid"] in seen: continue
            seen.add(w["ssid"]); s = "connected" if w["active"] else f"{w['signal']}%" + (", password needed" if w["sec"] and w["sec"] != "--" else ", open")
            l = Gtk.Label(); l.set_xalign(0); l.set_markup(f'<span font_family="Mercury UI" font_size="{int(33 * self.S * pt() * 1024)}" foreground="white"><b>{markup_escape(w["ssid"])}</b>  ({markup_escape(s)})</span>')
            rows.append(clickable(l, lambda w=w: self.wifi_dialog(w)))
        if not wifi: rows.append(self.T("No other networks found." if eth else "No Wi-Fi or Ethernet was detected. You can continue offline.", 48))
        rows.append(clickable(self.T("+ Custom Network", 33, bold=True), lambda: self.wifi_dialog(None)))
        for dev, st in eth:
            l = Gtk.Label(); l.set_xalign(0); l.set_markup(f'<span font_family="Mercury UI" font_size="{int(33 * self.S * pt() * 1024)}" foreground="white">&lt;-&gt; <b>Ethernet</b>  ({markup_escape(st)})</span>'); rows.append(l)
        for w in rows: self.net_box.pack_start(w, False, False, 0)
        self.net_box.set_valign(Gtk.Align.END); self.net_box.show_all()
        adj = self.net_scroll.get_vadjustment(); GLib.idle_add(lambda: adj.set_value(adj.get_upper()))
        if hasattr(self, "_net_timer"): GLib.source_remove(self._net_timer)
    def wifi_dialog(self, net):
        """Connect to a network: a Mercury window over setup, with a spinner while it connects and a tick when it's done."""
        S = self.S; css = Gtk.CssProvider(); css.load_from_data(f"""
            .nw {{ background: #1c1c1e; }} .nw label {{ color: #f2f2f7; font: {int(16*S)}px "Mercury UI"; }} .nw .big {{ font: bold {int(24*S)}px "Mercury UI"; }}
            .nw .dim {{ color: #8e8e93; font-size: {int(14*S)}px; }} .nw .err {{ color: #ff453a; }} .nw .ok {{ color: #30d158; font-weight: bold; }}
            .nw entry {{ background: rgba(255,255,255,.07); color: white; border: 1px solid rgba(255,255,255,.14); border-radius: {int(10*S)}px; padding: {int(10*S)}px {int(12*S)}px; font: {int(17*S)}px "Mercury UI"; }}
            .nw entry:focus {{ border-color: #0a84ff; }}
            .nw button.go {{ background: #0a84ff; color: white; border: none; border-radius: {int(10*S)}px; padding: {int(9*S)}px {int(22*S)}px; font: bold {int(16*S)}px "Mercury UI"; }}
            .nw button.go:disabled {{ background: #3a3a3c; color: #8e8e93; }}""".encode())
        def st(w, *cls):
            w.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION); [w.get_style_context().add_class(c) for c in cls]; return w
        v = st(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(14 * S)), "nw"); [f(int(28 * S)) for f in (v.set_margin_start, v.set_margin_end, v.set_margin_top, v.set_margin_bottom)]
        v.pack_start(st(Gtk.Label(label=f"Connect to {net['ssid']}" if net else "Join another network", xalign=0), "big"), False, False, 0)
        secured = not net or (net.get("sec") and net["sec"] != "--")
        v.pack_start(st(Gtk.Label(label=(f"Secured with {net['sec']} · signal {net['signal']}%" if net and secured else f"Open network · signal {net['signal']}%" if net else "Type the network's exact name."), xalign=0), "dim"), False, False, 0)
        ssid = st(Gtk.Entry()); ssid.set_placeholder_text("Network name")
        if not net: v.pack_start(ssid, False, False, 0)
        pw = st(Gtk.Entry()); pw.set_visibility(False); pw.set_placeholder_text("Password"); pw.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
        pw.connect("icon-press", lambda e, *_: e.set_visibility(not e.get_visibility()))
        if secured: v.pack_start(pw, False, False, 0)
        row = Gtk.Box(spacing=int(10 * S)); spin = Gtk.Spinner(); spin.set_size_request(int(22 * S), int(22 * S)); msg = st(Gtk.Label(xalign=0, wrap=True), "dim")
        go = st(Gtk.Button(label="Connect"), "go"); row.pack_start(spin, False, False, 0); row.pack_start(msg, True, True, 0); row.pack_end(go, False, False, 0); v.pack_end(row, False, False, 0)
        holder = {}
        def close():
            if holder.get("w"): holder["w"].destroy(); holder["w"] = None
        def connect(*_):
            name = net["ssid"] if net else ssid.get_text().strip(); pwd = pw.get_text()
            if not name: msg.set_text("Type the network name."); return
            if secured and net and not pwd: msg.set_text("This network needs its password."); return
            for c in ("err", "ok"): msg.get_style_context().remove_class(c)
            go.set_sensitive(False); pw.set_sensitive(False); ssid.set_sensitive(False); spin.show(); spin.start(); msg.set_text(f"Connecting to {name}…")
            cmd = ["nmcli", "--wait", "30", "device", "wifi", "connect", name] + (["password", pwd] if pwd else []) + ([] if net else ["hidden", "yes"])
            def run():
                r = subprocess.run(cmd, capture_output=True, text=True)
                if r.returncode: raise RuntimeError("Wrong password, or the network didn't answer." if "Secrets were required" in r.stderr or "802-11-wireless-security" in r.stderr else (r.stderr.strip() or r.stdout.strip() or "It didn't connect."))
            def ok(_):
                spin.stop(); spin.hide(); msg.get_style_context().add_class("ok"); msg.set_text(f"✓  Connected to {name}"); self.refresh_networks(); GLib.timeout_add(1300, lambda: (close(), False)[1])
            def bad(e):
                spin.stop(); spin.hide(); msg.get_style_context().add_class("err"); msg.set_text(str(e)); go.set_sensitive(True); pw.set_sensitive(True); ssid.set_sensitive(True); pw.grab_focus()
            run_async(run, ok, bad)
        go.connect("clicked", connect); pw.connect("activate", connect); ssid.connect("activate", lambda *_: pw.grab_focus() if secured else connect())
        w = self._window("Wi-Fi", v, 620, 330 if secured else 270, close); holder["w"] = w; self.put(w, 650, 330); w.show_all(); spin.hide()
        (ssid if not net else pw).grab_focus()
    def alert(self, title, msg, quit_=False):
        from trident import aquatica as AQ
        AQ.dialog(self, title, msg, (("OK", True),))
    # ---- OOBE 3
    def s3_storage(self):
        self.page(); self.put(self.T("Looking for drives…", 36), 46, 400); self.show_all(); self._released = False
        run_async(self._load_disks, self._got_disks, lambda e: self._draw_storage_failed(e))
    HELD = ("The whole drive is in use", "It has encrypted or LVM volumes in use")
    def _got_disks(self, disks):
        if any(not d["blocked"] for d in disks): return self._draw_storage(disks)
        held = [d for d in disks if (d["blocked"] or "").startswith(self.HELD)]
        if held and not self._released:
            self._released = True; big = max(held, key=lambda d: d["size"])
            self._err_page("Setup is trying to find drives.", f"We can detect a {_gb(big['size'])} drive. However, its filesystem isn't letting Setup connect. Setup is trying to get past this. If it fails, you may have to format the drive first.")
            def rel():
                for d in held: subprocess.run([*INSTALLER, "release", "--disk", d["name"]], capture_output=True, text=True)
                return self._load_disks()
            return run_async(rel, self._got_disks, lambda e: self._draw_storage_failed(e))
        self._no_drives(disks)
    def _no_drives(self, disks):
        why = "".join(f"\n{_dname(d)} ({_gb(d['size'])}): {d['blocked']}" for d in disks)
        self._err_page("Setup couldn’t find any compatible drives.", "Check the connections on all of your drives. If everything seems OK, either a filesystem or boot loader is keeping Mercury from reading them, "
                       f"or your drives don’t meet the {MIN_GB} GB minimum." + why, "Setup is now closing and will restart this computer.", [("Restart Now", self._reboot)], restart_in=30)
    def _reboot(self): subprocess.Popen(["/usr/lib/mercury/power", "reboot"])
    def _err_page(self, title, body, strong=None, actions=(), restart_in=None):
        """Setup's error screens: one glass panel, the trident in its corner, and the way out at the bottom right."""
        self.page(info=False); S = self.S; self._err_gen = getattr(self, "_err_gen", 0) + 1; gen = self._err_gen
        self.put(Picture("trident-outline.png", int(118 * S)), 30, 832)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(10 * S)); col.pack_start(self.T(title, 64, bold=True, align="center", width=1600), False, False, 0)
        col.pack_start(self.T(body, 24, align="center", width=1640), False, False, 0)
        self.err_strong = self.T(strong or "", 24, bold=True, align="center", width=1640)
        if strong: col.pack_start(self.err_strong, False, False, 0)
        self.put(col, 138, 400)
        x = 1880
        for label, cb in reversed(list(actions)):
            a = Arrow(label, -1 if label == "Back" else 1, cb, S); x -= a.W / S; self.put(a, x, 954); x -= 30
        self.show_all()
        if restart_in:
            left = [restart_in]
            def tick():
                if gen != self._err_gen: return False
                if left[0] <= 0: self._reboot(); return False
                self.err_strong.set_markup(self.T(f"{strong} Restarting in {left[0]} seconds.", 24, bold=True).get_label()); left[0] -= 1; return True
            tick(); GLib.timeout_add_seconds(1, tick)
    def _load_disks(self):
        r = subprocess.run([*INSTALLER, "discover"], capture_output=True, text=True)
        if r.returncode: raise RuntimeError(r.stderr.strip() or "The installer couldn't read your drives.")
        return json.loads(r.stdout)
    def _draw_storage_failed(self, e):
        self._err_page("Setup couldn’t read your drives.", f"{e}\nCheck the connections on your drives, then try again.", None, [("Back", self.s2_network), ("Try again", self.s3_storage)])
    def _draw_storage(self, disks):
        self.disks = disks; self.page(); S = self.S
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(26 * S)); sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.add(box); sc.set_size_request(int(1290 * S), int(500 * S)); box.set_valign(Gtk.Align.END); self.put(sc, 41, 110)
        if not disks: box.add(self.T("Mercury didn't find any drives.", 36))
        for d in disks: box.add(self._disk_row(d))
        leg = Gtk.Box(spacing=int(16 * S))
        for col, name in (("#9d9d98", "= Unformatted/Unused"), ("#ffffff", "= Used")):
            sw = Gtk.DrawingArea(); sw.set_size_request(int(40 * S), int(40 * S)); sw.connect("draw", lambda w, cr, col=col: (Gdk.cairo_set_source_rgba(cr, _rgba(col)), cr.paint())[1] and False); leg.pack_start(sw, False, False, 0); leg.pack_start(self.T(name, 25), False, False, int(6 * S))
        self.put(leg, 44, 638)
        self.status = self.T(self._sel_text(), 25, width=900); self.put(self.status, 41, 704)
        self.put(Rule(901, S), 41, 880); self.put(self.T("Your storage.", 66, bold=True), 41, 900); self.put(self.T("Manage your storage and format drives to fit Mercury.", 33, width=1300), 46, 988)
        n = self.nav(self.to_edition, self.s2_network, self.wipe_all, "Wipe the whole drive"); self.cont_btn = n["cont"]; self.cont_btn.set_enabled(self.sel_disk is not None); self.show_all()
    def _sel_text(self):
        base = "Click the rectangle of the drive you wish to format and use with Mercury. Selected drives are outlined red and have their text color set to red as well. Any drives selected will be formatted and overwritten which means ALL YOUR DATA WILL BE LOST. BACKUP YOUR DATA NOW."
        if self.sel_disk is None: return base
        d = next(x for x in self.disks if x["name"] == self.sel_disk)
        if self.sel_mode == "free": return f"Selected: free space on {_dname(d)}. Everything already on this drive stays. Other drives won't be touched."
        return f"Selected: all of {_dname(d)}. EVERYTHING ON THIS DRIVE WILL BE ERASED. Other drives won't be touched. You'll see an exact summary and confirm before anything happens."
    def _disk_row(self, d):
        S = self.S; row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(10 * S))
        info = f"{_dname(d)}  •  {_gb(d['size'])}" + (f"  •  serial {d['serial']}" if d["serial"] else "") + (f"  •  {d['pttype'].upper()}" if d["pttype"] else "  •  no partition table") + (f"  •  {d['tran'].upper()}" if d["tran"] else "")
        row.pack_start(self.T(info, 22, bold=True), False, False, 0)
        if d["blocked"]: row.pack_start(self.T("Can't be used: " + d["blocked"], 20), False, False, 0)
        elif d["mounted"]: row.pack_start(self.T("In use by this live session (" + ", ".join(m.replace("[SWAP]", "swap") for m in d["mounted"]) + "). It's released before installing.", 20), False, False, 0)
        bar = Gtk.Box(spacing=0); segs = []
        for p in d["parts"]:
            segs.append(dict(kind="part", size=p["size"], part=p, start=p["start"]))
        for fr in d["free"]: segs.append(dict(kind="free", size=fr["size"], region=fr, start=fr["start"] // 512))
        if not d["parts"] and not d["free"]: segs.append(dict(kind="free", size=d["size"], region=None, start=0))
        segs.sort(key=lambda s: s["start"]); total = max(sum(s["size"] for s in segs), 1); width = 1270 * S; min_w = 90 * S
        small = [s for s in segs if s["size"] / total * width < min_w]; big_total = max(sum(s["size"] for s in segs if s not in small), 1); room = width - len(small) * min_w
        for s in segs:
            w = min_w if s in small else s["size"] / big_total * room; bar.pack_start(self._segment(d, s, int(w)), False, False, 0)
        row.pack_start(bar, False, False, 0); return row
    def _segment(self, d, s, w):
        S = self.S
        if s["kind"] == "part":
            p = s["part"]; name = p["os"] or p["label"] or p["fstype"] or p["name"]; lbl = f"{name} ({_gb(p['size'])})"; used = True
        else: lbl = f"Unused ({_gb(s['size'])})"; used = False
        selected = self.sel_disk == d["name"] and (self.sel_mode == "wipe" or (self.sel_mode == "free" and s["kind"] == "free" and s.get("region") and self.sel_region == s["region"]["start"]))
        a = Gtk.DrawingArea(); h = int(64 * S); a.set_size_request(w, h)
        def draw(wd, cr):
            Gdk.cairo_set_source_rgba(cr, _rgba("#ffffff" if used else "#9d9d98")); cr.paint()
            if selected: cr.set_source_rgb(.87, .2, .2); cr.set_line_width(5 * S); cr.rectangle(2.5 * S, 2.5 * S, w - 5 * S, h - 5 * S); cr.stroke()
            lay = wd.create_pango_layout(lbl); lay.set_font_description(Pango.FontDescription(f"Mercury UI Bold {max(7, int(24 * S * .75))}")); lay.set_width(int((w - 8) * Pango.SCALE)); lay.set_ellipsize(Pango.EllipsizeMode.END); lay.set_alignment(Pango.Alignment.CENTER)
            cr.set_source_rgb(.87, .2, .2) if selected else cr.set_source_rgb(.08, .08, .08); cr.move_to(4, (h - lay.get_pixel_size()[1]) / 2); PangoCairo.show_layout(cr, lay); return False
        a.connect("draw", draw)
        def click():
            if d["blocked"]: self.alert("This drive can't be used", d["blocked"]); return
            if s["kind"] == "free" and s.get("region"): self.sel_disk, self.sel_mode, self.sel_region = d["name"], "free", s["region"]["start"]
            else: self.sel_disk, self.sel_mode, self.sel_region = d["name"], "wipe", None
            self._draw_storage(self.disks)
        return clickable(a, click)
    def wipe_all(self):
        """The design's quick button, with the safety rule applied: it wipes the one drive you picked, and nothing else."""
        if self.sel_disk is None:
            self.alert("Pick a drive first", "\"Wipe it all\" erases the one drive you click. It never touches a drive you didn't choose."); return
        self.sel_mode, self.sel_region = "wipe", None; self.to_edition()
    def to_edition(self):
        if self.sel_disk is None: self.alert("Pick a drive first", "Click the rectangle of a drive above."); return
        self.s4_edition()
    # ---- OOBE 4
    def s4_edition(self):
        """Activation: the key picks the edition. No key means Home, which is free; the tabs show what each tier really unlocks."""
        self.page(); S = self.S; tier, fam = self.edition[1], self.edition[2]; names = dict((t, n) for _t, f, items in FAMILIES if f == fam for n, t in items)
        extra = {"Pro": "developer tools", "CS": "security tools", "Edu": "learning apps"}.get(fam)
        P = LIC.PERKS; xm = lambda t: f"Excursion memory: \u00d7{P[t]['excursion']} your RAM"
        tabs = (("home", "Free. No key.", ["The whole Mercury desktop, Quicksilver and the Store", "Windows apps in their own windows", f"Mercury Assistant with the {P['home']['model']} model", xm("home"), f"{P['home']['desks']} desks"]),
                ("pro", "Needs a Pro key.", [f"Mercury Assistant with the {P['pro']['model']} model: smarter answers", xm("pro"), "Sandbox: run an app in a throwaway space", "Screen recording", f"{P['pro']['desks']} desks", "Virtual machines, containers and SSH set up for you"]),
                ("ultimate", "Needs an Ultimate key.", ["Mercury Assistant with Max: the largest model this PC can hold", xm("ultimate"), f"{P['ultimate']['desks']} desks", "Instant replay and an offline Sandbox", "Everything in Pro", "OBS Studio, GIMP, LibreOffice and game tools set up for you"]))
        for n, (t, cost, perks) in enumerate(tabs):
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(8 * S)); card = framed("card", inner, 26 * S); card.get_style_context().add_class("card-on") if t == tier else None; card.set_size_request(int(480 * S), int(520 * S))
            head = Gtk.Box(spacing=int(16 * S)); head.pack_start(Picture(f"logo-{t}.png", int(72 * S), True), False, False, 0); hv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); hv.set_valign(Gtk.Align.CENTER)
            hv.pack_start(self.T(names.get(t, t), 27, bold=True), False, False, 0); hv.pack_start(self.T(cost, 20, color="#c9cbd1"), False, False, 0); head.pack_start(hv, True, True, 0); inner.pack_start(head, False, False, int(4 * S))
            for line in perks + ([f"Plus {extra}"] if extra else []): inner.pack_start(self.T("•  " + line, 21, width=410), False, False, 0)
            self.put(card, 41 + n * 500, 36)
        fams = Gtk.Box(spacing=int(26 * S)); fams.pack_start(self.T("Made for:", 24, bold=True), False, False, 0)
        for label, f in (("Everyone", ""), ("Pros", "Pro"), ("Cybersecurity", "CS"), ("Education", "Edu")):
            home = next(n for _t, ff, items in FAMILIES if ff == f for n, t in items if t == "home")
            fams.pack_start(clickable(self.T(label, 24, bold=f == fam, underline=f == fam), lambda home=home, f=f: (setattr(self, "key", ""), self.pick_edition(home, "home", f))), False, False, 0)
        self.put(fams, 46, 580)
        k = Gtk.Entry(); k.set_placeholder_text("Key?"); k.set_alignment(.5); k.get_style_context().add_class("keybox"); k.set_size_request(int(900 * S), int(84 * S)); k.override_font(Pango.FontDescription(f"Mercury UI {max(8, int(22 * S * .75))}")); k.set_text(self.key); k.set_max_length(14); self.put(k, 41, 650)
        self.key_msg = self.T("", 26, bold=True, width=880); self.put(self.key_msg, 960, 672)
        say = lambda m: self.key_msg.set_markup(self.T(m, 26, bold=True).get_label())
        def typed(e):
            self.key = e.get_text(); ed = LIC.key_edition(self.key) if len(LIC.normalize(self.key)) == 12 else None
            if ed and ed != self.edition[0]:   # the key picks the edition
                f = next(ff for _t, ff, items in FAMILIES for n, _ in items if n == ed); self.pick_edition(ed, LIC.tier_of(ed), f)
            elif len(LIC.normalize(self.key)) == 12: say(f"{ed} key accepted." if ed else "That key isn't valid. Check it for typos.")
            else: say("")
        k.connect("changed", typed)
        if LIC.key_edition(self.key) == self.edition[0]: say(f"{self.edition[0]} key accepted.")
        self.put(self.T("Put in your product key if you have one: the edition is picked from it. No key? Home is free.", 27, width=1250), 46, 752)
        self.put(Rule(901, S), 41, 880); self.put(self.T("Activation.", 66, bold=True), 41, 900); self.put(self.T("Activate Mercury. (Edition auto selects.)", 33, width=1300), 46, 988)
        def go():
            if not LIC.normalize(self.key): return no_key()
            ed = LIC.key_edition(self.key)
            if not ed: return say("That key isn't valid. Check it for typos." if len(LIC.normalize(self.key)) == 12 else f"A key has 12 letters and numbers. This one has {len(LIC.normalize(self.key))}.")
            say("Activating…")
            def redeem():
                r = subprocess.run([*HELPER, "redeem"], input=self.key + "\n", capture_output=True, text=True, timeout=30)
                if r.returncode: raise RuntimeError(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "Activation failed.")
            run_async(redeem, lambda _: self.s4_transfer(), lambda e: say(str(e)))
        def no_key():   # Home of the chosen family is free
            self.key = ""
            if self.edition[1] != "home": self.edition = (names["home"], "home", fam, "logo-home.png")
            self.s4_transfer()
        self.nav(go, self.s3_storage, no_key, "I don’t have a key"); self.enter_handler = go; self.show_all()
        if self.key: k.grab_focus(); k.set_position(-1)
    # ---- OOBE 4½: files from Windows, macOS, Linux or another Mercury, copied off before anything is erased.
    # The root helper mounts drives read-only and stages copies in memory; the installer carries them over and first start hands them to the new account.
    def s4_transfer(self):
        self.tr = getattr(self, "tr", None) or {"people": None, "sel": None, "cats": set(), "msg": "", "busy": False, "done": []}
        if self.tr["people"] is None and not self.tr["busy"]: self._tr_scan()
        self._tr_draw()
    def _tr_scan(self):
        self.tr.update(people=None, sel=None, busy=True, msg="")
        def get():
            r = subprocess.run([*HELPER, "transfer-scan"], capture_output=True, text=True, timeout=600)
            if r.returncode: raise RuntimeError(r.stderr.strip() or "The drives couldn't be read.")
            return json.loads(r.stdout or "[]")
        def got(people): self.tr.update(people=people, busy=False); self._tr_draw()
        def bad(e): self.tr.update(people=[], busy=False, msg=str(e)); self._tr_draw()
        run_async(get, got, bad)
    def _tr_draw(self):
        if getattr(self, "_tr_leaving", False): return
        self.page(); S = self.S; t = self.tr
        self.put(Rule(901, S), 41, 800); self.put(self.T("Your files.", 66, bold=True), 41, 820)
        self.put(self.T("Bring documents, pictures, music, videos, fonts, bookmarks and apps from Windows, macOS, Linux or another Mercury on this PC or a USB drive. Other drives are only read, never changed.", 30, width=1300), 46, 908)
        if t["people"] is None: self.put(self.T("Looking at your drives…", 34), 46, 60)
        elif not t["people"]:
            self.put(self.T(t["msg"] or "No other systems or files were found. Plug in a USB drive and look again, or skip this.", 30, width=1300), 46, 60)
            self.put(clickable(self.T("Look again", 30, underline=True), lambda: (self._tr_scan(), self._tr_draw())), 46, 140)
        else:
            self.put(self.T("Whose files?", 28, bold=True), 46, 30)
            for n, p in enumerate(t["people"][:6]):
                total = sum(v[1] for v in p["cats"].values()); inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(4 * S))
                inner.pack_start(self.T(f"{p['user']}", 28, bold=True), False, False, 0); inner.pack_start(self.T(f"{p['os']} · {p['where']}", 20, color="#c9cbd1", width=480), False, False, 0); inner.pack_start(self.T(_gb(total) + (" · copied" if p["i"] in t["done"] else ""), 20, color="#c9cbd1"), False, False, 0)
                c = framed("card", inner, 20 * S); c.set_size_request(int(540 * S), int(130 * S))
                if p["i"] == t["sel"]: c.get_style_context().add_class("card-on")
                def pick(p=p): t.update(sel=p["i"], cats=set(p["cats"]) - {"SSH"}, msg=""); self._tr_draw()
                self.put(c if t["busy"] else clickable(c, pick), 41 + (n % 3) * 570, 80 + (n // 3) * 160)
            prof = next((p for p in t["people"] if p["i"] == t["sel"]), None)
            y = 80 + ((min(len(t["people"]), 6) - 1) // 3 + 1) * 160 + 40
            if prof:
                box = Gtk.Grid(); box.set_column_spacing(int(40 * S)); box.set_row_spacing(int(14 * S)); box.set_size_request(int(1680 * S), -1); ncb = 0; apps_cb = None
                for k, (files, size) in prof["cats"].items():
                    from trident.transfer import app_title
                    more = len(prof["apps"]) - 3; names = ", ".join(app_title(a) for a in prof["apps"][:3]) + (f" and {more} more" if more > 0 else "")
                    lbl = f"Apps  ·  {names}" if k == "Apps" else f"{'SSH keys' if k == 'SSH' else k}  ·  {files} file{'s' if files != 1 else ''} · {_gb(size)}"
                    cb = Gtk.CheckButton(); cb.add(self.T(lbl, 22)); cb.set_tooltip_text("Installed again from their official sources when Mercury first starts. Apps without one are copied over as they are." if k == "Apps" else None); cb.set_active(k in t["cats"]); cb.set_sensitive(not t["busy"])
                    cb.connect("toggled", lambda w, k=k: t["cats"].add(k) if w.get_active() else t["cats"].discard(k)); cb.set_size_request(int(540 * S), -1)
                    if k == "Apps": apps_cb = cb
                    else: box.attach(cb, ncb % 3, ncb // 3, 1, 1); ncb += 1
                if apps_cb: box.attach(apps_cb, 0, (ncb - 1) // 3 + 1, 3, 1)
                self.put(box, 46, y)
                if not t["busy"]: self.put(clickable(self.T(f"Bring over {prof['user']}'s " + ("files and apps" if "Apps" in prof["cats"] else "files"), 30, bold=True, underline=True), self._tr_copy), 46, y + 40 + ((len(prof["cats"]) - ("Apps" in prof["cats"]) - 1) // 3 + 1 + ("Apps" in prof["cats"])) * 50 + 10)
            self.tr_line = self.T(t["msg"], 24, color="#c9cbd1", width=1800); self.put(self.tr_line, 46, y + 100 + ((len(prof["cats"]) - ("Apps" in prof["cats"]) - 1) // 3 + 1 + ("Apps" in prof["cats"])) * 50 + 10 if prof else y + 60)
        if not t["busy"]: self.nav(lambda: self._tr_leave(self.to_summary), lambda: self._tr_leave(self.s4_edition), lambda: self._tr_leave(self.to_summary), "Skip"); self.enter_handler = lambda: self._tr_leave(self.to_summary)
        else: self.enter_handler = None
        self.show_all()
    def _tr_copy(self):
        t = self.tr
        if not t["cats"]: t["msg"] = "Pick at least one kind of file."; return self._tr_draw()
        t.update(busy=True, msg="Starting…"); self._tr_draw(); req = json.dumps({"i": t["sel"], "cats": sorted(t["cats"])})
        def run():
            p = subprocess.Popen([*HELPER, "transfer-copy"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
            p.stdin.write(req + "\n"); p.stdin.close(); res = None
            for line in p.stdout:
                m = re.match(r"PROGRESS (\d+) (.*)", line)
                if m: GLib.idle_add(self._tr_progress, int(m.group(1)), m.group(2))
                elif line.startswith("COPIED "): res = line.split()[1:3]
            err = p.stderr.read().strip(); p.wait()
            GLib.idle_add(self._tr_finished, res, err)
        threading.Thread(target=run, daemon=True).start()
    def _tr_progress(self, pct, step):
        if getattr(self, "tr_line", None): self.tr_line.set_markup(self.T(f"{pct}%  ·  {step[:120]}", 24, color="#c9cbd1").get_label())
    def _tr_finished(self, res, err):
        t = self.tr; t["busy"] = False
        if res:
            c, e = int(res[0]), int(res[1]); t["done"].append(t["sel"])
            t["msg"] = f"Copied {c} file{'s' if c != 1 else ''}" + (f" ({e} couldn't be read)" if e else "") + ". They'll be in your new account, in “From …” folders. Pick someone else, or continue."
        else: t["msg"] = (err.splitlines()[-1] if err else "The files couldn't be copied.")
        self._tr_draw()
    def _tr_leave(self, then):
        subprocess.Popen([*HELPER, "transfer-done"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)   # unmounts what scan mounted
        then()
    def pick_edition(self, name, tier, fam):
        self.edition = (name, tier, fam, f"logo-{tier}.png"); self.s4_edition()
    # ---- exact summary, required before anything is written
    def to_summary(self):
        self.page(); self.put(self.T("Getting the exact plan…", 34), 46, 400); self.show_all()
        def get():
            a = [*INSTALLER, "plan", "--disk", self.sel_disk, "--mode", self.sel_mode, "--edition", self.edition[0]] + (["--region", str(self.sel_region)] if self.sel_region is not None else []) + (["--nvram"] if self.nvram else []) + (["--boot-first"] if self.nvram and self.setup_mode else [])
            r = subprocess.run(a, capture_output=True, text=True)
            if r.returncode: raise RuntimeError(r.stderr.replace("ERROR ", "").strip())
            return r.stdout
        run_async(get, self._draw_summary, lambda e: (self.alert("This can't be installed there", str(e)), self.s3_storage()))
    def _draw_summary(self, txt):
        self.page(); S = self.S; body, _, conf = txt.partition("\nTo continue, type exactly: "); conf = conf.strip()
        sc = Gtk.ScrolledWindow(); sc.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sc.set_size_request(int(1300 * S), int(600 * S)); sc.add(self.T(body, 23, width=1250)); self.put(framed("dark-panel", sc, 26 * S), 41, 30)
        chk = Gtk.CheckButton(); chk.add(self.T("Start Mercury by default (other systems stay in the boot menu: Alt+V while starting)" if self.setup_mode else "Also add Mercury to my firmware's boot list (the boot order stays the same)", 24)); chk.set_active(self.nvram); chk.connect("toggled", self._nv); self.put(chk, 46, 716)
        self.put(self.T(f"To start, type exactly:  {conf}", 30, bold=True), 46, 760)
        e = Gtk.Entry(); e.get_style_context().add_class("keybox"); e.set_size_request(int(900 * S), int(70 * S)); e.set_alignment(.5); self.put(e, 41, 806); self.confirm_entry = e
        self.put(Rule(901, S), 41, 890); self.put(self.T("Last check.", 56, bold=True), 41, 900); self.put(self.T("Nothing has been changed yet. This is exactly what will happen.", 30, width=1300), 46, 985)
        self.nav(lambda: self.start_install(conf), self.s4_edition, None, None, cont_label="Install"); self.show_all(); e.grab_focus()
    def _nv(self, c): self.nvram = c.get_active(); self.to_summary()
    # ---- install screen
    def start_install(self, conf):
        typed = self.confirm_entry.get_text()
        if typed != conf:
            self.alert("That didn't match", f"Type exactly: {conf}\nNothing has been changed."); return
        self._progress_page("Mercury is installing.", "Your computer may restart by itself. Don't turn it off.", "Click me ONLY if you are stuck", self.show_log); self.log = []
        a = [*INSTALLER, "install", "--disk", self.sel_disk, "--mode", self.sel_mode, "--edition", self.edition[0], "--confirm", conf] + (["--region", str(self.sel_region)] if self.sel_region is not None else []) + (["--nvram"] if self.nvram else []) + (["--boot-first"] if self.nvram and self.setup_mode else [])
        self.inst_args, self.attempt = a, 1; threading.Thread(target=self._run_install, args=(a,), daemon=True).start()
    def _run_install(self, a):
        p = subprocess.Popen(a, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1); err = None; ok = False
        for line in p.stdout:
            self.log.append(line.rstrip()); m = re.match(r"PROGRESS (\d+) (.*)", line)
            if m: GLib.idle_add(self._progress, int(m.group(1)), m.group(2))
            elif line.startswith("ERROR "): err = line[6:].strip()
            elif line.startswith("INSTALLED "): ok = True
        rc = p.wait()
        GLib.idle_add(self._done if ok and rc == 0 else self._retry, err or "\n".join(self.log[-4:]))
    TRIES = 3
    def _retry(self, why):
        """A failed install starts again by itself; only after TRIES does setup stop and say so."""
        if self.attempt >= self.TRIES: return self._failed(why)
        self.attempt += 1; self.log.append(f"--- starting again, try {self.attempt} of {self.TRIES}")
        self.fill.set(0); self.p_line.set_markup(self.T("Starting again…", 32).get_label())
        self.p_step.set_markup(self.T(f"Something went wrong ({(why or '').splitlines()[-1][:140] if why else 'no details'}). Setup is installing again: try {self.attempt} of {self.TRIES}.", 24, color="#c9cbd1").get_label())
        def go(): self.t0 = time.time(); threading.Thread(target=self._run_install, args=(self.inst_args,), daemon=True).start(); return False
        GLib.timeout_add_seconds(4, go)
    def _progress_page(self, title, note, link, link_cb):
        """Install and app setup share one screen: the trident fills as the only progress indicator, with one line of text for how far and how long."""
        self.page(dark=True, info=False); S = self.S; self.fill = TridentFill(300 * S); self.put(self.fill, 960 - self.fill.fill.get_width() / S / 2, 170)
        self.put(self.T(title, 46, bold=True, align="center", width=1920), 0, 520); self.p_line = self.T("Starting…", 32, align="center", width=1920); self.put(self.p_line, 0, 592)
        self.p_step = self.T("", 24, color="#c9cbd1", align="center", width=1920); self.put(self.p_step, 0, 646); self.put(self.T(note, 28, bold=True, align="center", width=1920), 0, 740)
        lk = self.T(link, 26, underline=True, align="center", width=1920); self.put(clickable(lk, link_cb), 0, 990); self.show_all(); self.t0 = time.time()
    def _progress(self, pct, step):
        el = time.time() - self.t0; left = ""
        if 8 <= pct < 100 and el > 8: m = max(1, round(el / pct * (100 - pct) / 60)); left = f"  ·  about {m} minute{'s' if m != 1 else ''} left"
        self.fill.set(pct); self.p_line.set_markup(self.T(f"{pct}%{left}", 32).get_label()); self.p_step.set_markup(self.T(step, 24, color="#c9cbd1").get_label())
    def show_log(self):
        d = Gtk.Dialog(transient_for=self, modal=True, title="What the installer is doing"); d.add_button("Close", Gtk.ResponseType.CLOSE); d.set_default_size(int(1100 * self.S), int(600 * self.S)); v = Gtk.TextView(); v.set_editable(False); v.set_monospace(True); v.get_buffer().set_text("\n".join(getattr(self, "log", [])[-400:])); sc = Gtk.ScrolledWindow(); sc.add(v); d.get_content_area().pack_start(sc, True, True, 0); d.show_all(); d.run(); d.destroy()
    def _failed(self, why):
        def again():
            self._progress_page("Mercury is installing.", "Your computer may restart by itself. Don't turn it off.", "Click me ONLY if you are stuck", self.show_log)
            self.attempt = 1; threading.Thread(target=self._run_install, args=(self.inst_args,), daemon=True).start()
        self._err_page("Mercury couldn’t finish installing.", f"{why.splitlines()[-1] if why else 'The installer stopped without saying why.'}\nSetup tried {self.TRIES} times. Your other drives weren't touched; the selected drive may be incomplete.",
                       None, [("Back", self.s3_storage), ("Try again", again)])
        self.put(clickable(self.T("See what happened", 26, underline=True), self.show_log), 180, 975); self.show_all()
    def _done(self, _):
        self.page(dark=True, info=False); self.put(self.T("Mercury is installed.", 44, bold=True, align="center", width=1920), 0, 430); self.put(self.T("Remove the install media when the computer restarts, then choose this drive from your computer's boot menu if Mercury doesn't start by itself.", 30, align="center", width=1400), 260, 500)
        self.put(clickable(self.T("Restart now", 34, underline=True), lambda: subprocess.Popen(["/usr/lib/mercury/power", "reboot"])), 860, 680); self.t_left = 30; self.count = self.T("", 26, align="center", width=1920); self.put(self.count, 0, 760); GLib.timeout_add_seconds(1, self._tick); self._tick()
    def _tick(self):
        if self.t_left <= 0: subprocess.Popen(["/usr/lib/mercury/power", "reboot"]); return False
        self.count.set_markup(f'<span font_family="Mercury UI" font_size="{int(26 * self.S * pt() * 1024)}" foreground="#d0d0d0">Restarting in {self.t_left} seconds</span>'); self.t_left -= 1; return True
    # ---- account: OOBE 5 when online, otherwise straight to local
    def first_account(self):
        # Offline on first start (Wi-Fi not joined yet): offer the Wi-Fi list first instead of silently skipping the Cinnabar sign-in.
        def offline():
            if getattr(self, "asked_net", False): return self.local_account()
            self.asked_net = True; self.after_net = True; self.s2_network()
        self.page(); self.put(self.T("Checking your connection…", 34), 46, 800); self.show_all(); GLib.timeout_add_seconds(3, lambda: run_async(online, lambda on: self.s5_cinnabar() if on else offline(), lambda e: offline()) and False)
    def s5_cinnabar(self):
        self.page(); S = self.S; self.pending_cinnabar = None
        from trident import cinnabar_signin
        try: v = cinnabar_signin.view(self.cinnabar_done)
        except (ValueError, ImportError, GLib.Error): self.local_account(); return   # no web engine: a local account still works
        self.put(self._window("Cinnabar — Sign in to Mercury", v, 900, 680, self.local_account), 510, 60)
        self.put(Rule(901, S), 41, 800); self.put(self.T("Login/Signup.", 66, bold=True), 41, 820); self.put(self.T("Sign in or create your Cinnabar account. Docs, Sheets, Slides and Quicksilver sync come with it.", 33, width=1300), 46, 908)
        self.nav(None, (lambda: Gtk.main_quit()) if self.mode == "adduser" else None, self.local_account, "Use a local account instead"); self.enter_handler = None; self.show_all(); v.grab_focus()
    def _window(self, title, child, w, h, close):
        """A desktop-style window (title bar, icon, close button) around child, w×h in design pixels."""
        S = self.S; css = Gtk.CssProvider(); css.load_from_data(f"""
            .mwin {{ background: #1c1c1e; border: 1px solid rgba(255,255,255,.22); border-radius: {int(10*S)}px; box-shadow: 0 {int(18*S)}px {int(48*S)}px rgba(0,0,0,.55); }}
            .mbar {{ background: #2c2c2e; border-radius: {int(10*S)}px {int(10*S)}px 0 0; border-bottom: 1px solid rgba(255,255,255,.08); }}
            .mbar label {{ color: #f2f2f7; font: {int(15*S)}px "Mercury UI"; }}
            .mclose {{ background: none; border: none; box-shadow: none; color: #f2f2f7; min-width: {int(46*S)}px; border-radius: 0 {int(10*S)}px 0 0; font-size: {int(16*S)}px; }}
            .mclose:hover {{ background: #e81123; color: white; }}""".encode())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); bar = Gtk.Box(spacing=int(8 * S)); bar.set_size_request(-1, int(38 * S))
        for wd, c in ((box, "mwin"), (bar, "mbar")): wd.get_style_context().add_class(c); wd.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        try: ic = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale("/usr/lib/quicksilver/cinnabar/web/assets/mark.png", int(18 * S), int(18 * S), True)); ic.set_margin_start(int(12 * S)); bar.pack_start(ic, False, False, 0)
        except GLib.Error: pass
        t = Gtk.Label(label=title, xalign=0); t.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION); t.set_margin_start(0 if bar.get_children() else int(12 * S)); bar.pack_start(t, True, True, 0)
        x = Gtk.Button(label="✕"); x.set_tooltip_text("Close (use a local account instead)"); x.get_style_context().add_class("mclose"); x.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION); x.connect("clicked", lambda *_: close()); bar.pack_end(x, False, False, 0)
        child.set_size_request(int(w * S), int((h - 38) * S)); box.pack_start(bar, False, False, 0); box.pack_start(child, True, True, 0); return box
    def cinnabar_done(self, d):
        """The server accepted the sign-in. The computer still gets its own password: Cinnabar's never leaves the page."""
        self.pending_cinnabar = d; self.local_account(d.get("name") or d.get("username", ""), f"Signed in to Cinnabar as {d.get('username') or d.get('name')}. Now choose the password for this computer.")
    def _dash_entry(self, ph, secret=False):
        S = self.S; b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); ov = Gtk.Overlay(); e = Gtk.Entry(); e.set_has_frame(False); e.set_visibility(not secret); e.set_size_request(int(380 * S), int(50 * S)); e.override_font(Pango.FontDescription(f"Mercury UI {int(44 * S * .75)}")); ov.add(e)
        # GTK always dims its own placeholder, and the design shows it bright white, so this is a label over the empty field.
        hint = self.T(ph, 44); hint.set_halign(Gtk.Align.START); hint.set_can_focus(False); ov.add_overlay(hint); ov.set_overlay_pass_through(hint, True); e.connect("changed", lambda x: hint.set_visible(not x.get_text())); b.pack_start(ov, False, False, 0)
        dash = Gtk.DrawingArea(); dash.set_size_request(int(380 * S), int(6 * S))
        def dr(w, cr): cr.set_source_rgb(1, 1, 1); cr.set_line_width(3 * S); cr.set_dash([12 * S, 3 * S]); cr.move_to(0, 3 * S); cr.line_to(380 * S, 3 * S); cr.stroke(); return False
        dash.connect("draw", dr); b.pack_start(dash, False, False, 0); b.entry = e; return b
    def _say(self, m): self.msg.set_markup(f'<span font_family="Mercury UI" font_size="{int(24 * self.S * pt() * 1024)}" foreground="white">{markup_escape(m)}</span>')
    def local_account(self, name="", why="A local account stays on this computer only. No Docs, Sheets, Slides or Quicksilver sync."):
        if not name: self.pending_cinnabar = None   # "I don't wanna signin" after all
        self.page(); S = self.S; self.put(self.T("Your account.", 66, bold=True), 41, 820); self.put(self.T(why, 33, width=1300), 46, 908); self.put(Rule(901, S), 41, 800)
        self.nm = self._dash_entry("Your name?"); self.put(self.nm, 48, 360); self.p1 = self._dash_entry("Password?", True); self.put(self.p1, 48, 480); self.p2 = self._dash_entry("Password again?", True); self.put(self.p2, 48, 600)
        self.msg = self.T("", 26, width=880); self.put(self.msg, 47, 720); self.nav(self.do_local, (self.s5_cinnabar if not self.offline_check() else None)); self.enter_handler = self.do_local; self.show_all()
        if name: self.nm.entry.set_text(name); self.p1.entry.grab_focus()
        else: self.nm.entry.grab_focus()
    def offline_check(self): return subprocess.run("nmcli -t -f CONNECTIVITY general status 2>/dev/null", shell=True, capture_output=True, text=True).stdout.strip() != "full"
    def do_local(self):
        n, a, b = self.nm.entry.get_text().strip(), self.p1.entry.get_text(), self.p2.entry.get_text()
        if not n: self._say("Please enter your name."); return
        if len(a) < 4: self._say("Please use a password of at least 4 characters."); return
        if a != b: self._say("Those passwords don't match."); return
        self._create(accounts.username_from(n), a, n)
    def _create(self, user, pw, full):
        self._say(f"Creating the account {user}…")
        admin = "add-user" if self.mode == "adduser" else "first-user"
        def go():
            r = subprocess.run([*HELPER, admin, user, full], input=pw + "\n", capture_output=True, text=True)
            if r.returncode: raise RuntimeError(r.stderr.strip() or "The account couldn't be created.")
            return user
        def ok(u):
            self.username = u
            if getattr(self, "pending_cinnabar", None): subprocess.run([*HELPER, "save-cinnabar", u], input=json.dumps({"id": self.pending_cinnabar["id"], "name": self.pending_cinnabar["name"] or self.pending_cinnabar["username"]}), text=True, capture_output=True)
            self.s5_assistant()
        run_async(go, ok, lambda e: self._say(str(e)))
    # ---- OOBE 5½: Mercury Assistant's personality and voice
    def s5_assistant(self):
        from trident import voice as V
        self.page(); S = self.S; self.as_pers = getattr(self, "as_pers", "friendly"); self.as_voice = getattr(self, "as_voice", (V.available() or ["off"])[0])
        def card(title, sub, on, fn, w=420, h=190, pic=None):
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(8 * S)); c = framed("card", inner, 24 * S); c.set_size_request(int(w * S), int(h * S))
            if on: c.get_style_context().add_class("card-on")
            if pic: inner.pack_start(pic, False, False, 0)
            inner.pack_start(self.T(title, 30, bold=True), False, False, 0); inner.pack_start(self.T(sub, 21, color="#c9cbd1", width=w - 60), False, False, 0)
            return clickable(c, fn)
        self.put(self.T("Personality", 28, bold=True), 46, 40)
        for n, (k, (name, sub)) in enumerate(V.PERSONALITIES.items()):
            self.put(card(name, sub, k == self.as_pers, lambda k=k: (setattr(self, "as_pers", k), self.s5_assistant())), 41 + n * 450, 90)
        self.put(self.T("Voice", 28, bold=True), 46, 320)
        voices = [(v, V.VOICES[v]) for v in V.available()] + [("off", "No voice")]
        for n, (k, name) in enumerate(voices):
            sub = "Answers stay on screen only." if k == "off" else ("Selected. Click again to hear it." if k == self.as_voice else "Click to choose and hear it.")
            def pick(k=k):
                V.stop(getattr(self, "as_spk", None))
                if k != "off": self.as_spk = V.speak({"friendly": f"Hi, I'm Mercury Assistant. Ask me anything, any time.", "professional": "Mercury Assistant. Ready when you are.", "playful": "Hey there! Mercury Assistant, at your service. Let's do something fun.", "calm": "Hello. I'm Mercury Assistant. Take your time, I'm here to help."}[self.as_pers], k)
                if k != self.as_voice: self.as_voice = k; self.s5_assistant()
            self.put(card(name, sub, k == self.as_voice, pick, w=420, h=150, pic=Picture("trident-small.png", int(34 * S), True)), 41 + n * 450, 370)
        if not V.available(): self.put(self.T("Voices aren't installed on this copy of Mercury, so answers stay on screen.", 22, color="#c9cbd1", width=1300), 46, 540)
        self.put(clickable(self.T("Try it now: ask Mercury Assistant something (works offline)", 26, underline=True), self.open_assistant), 46, 600)
        self.put(Rule(901, S), 41, 800); self.put(self.T("Your assistant.", 66, bold=True), 41, 820); self.put(self.T("Pick how Mercury Assistant talks and sounds. It runs on this computer, even without internet. Change it any time in Settings.", 33, width=1300), 46, 908)
        def go():
            V.stop(getattr(self, "as_spk", None))
            if getattr(self, "username", None): subprocess.run([*HELPER, "save-assistant", self.username], input=json.dumps({"personality": self.as_pers, "voice": self.as_voice}), text=True, capture_output=True)
            self.s5_drivers() if self.mode == "firstboot" else self.s7_welcome()
        self.nav(go); self.enter_handler = go; self.show_all()
    def open_assistant(self):
        """Mercury Assistant during setup: the bundled model, so it works before there's any internet."""
        subprocess.Popen(["trident-assistant"], env=dict(os.environ, MERCURY_ASSISTANT_LOCAL="1"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    # ---- OOBE 5¾: drivers for this PC's hardware
    def s5_drivers(self):
        from trident import hardware as HW
        self.page(); self.put(self.T("Looking at this PC's hardware…", 34), 46, 60); self.show_all()
        def got(r):
            devs, offers = r; self.drv = {"devs": devs, "offers": offers, "sel": {o["id"] for o in offers if o["on"]}}; self._drv_draw()
        run_async(lambda: (HW.devices(), HW.proposals()), got, lambda e: self.s6_apps())
    def _drv_draw(self, busy=False):
        self.page(); S = self.S; d = self.drv
        self.put(Rule(901, S), 41, 800); self.put(self.T("Your hardware.", 66, bold=True), 41, 820)
        self.put(self.T("Every part of this PC and the driver it's using. Anything missing can be installed now, or later from Device Manager.", 30, width=1300), 46, 908)
        grid = Gtk.Grid(); grid.set_column_spacing(int(28 * S)); grid.set_row_spacing(int(10 * S))
        for n, dv in enumerate(d["devs"][:10]):
            ic = Gtk.Image.new_from_icon_name(dv["icon"], Gtk.IconSize.DND); grid.attach(ic, 0, n, 1, 1)
            grid.attach(self.T(dv["kind"], 22, bold=True), 1, n, 1, 1)
            nm = self.T(dv["name"], 22, width=760); nm.set_ellipsize(3); grid.attach(nm, 2, n, 1, 1)
            grid.attach(self.T("Working" if dv["driver"] else "No driver", 22, color="#9fe8a8" if dv["driver"] else "#ffb4a8"), 3, n, 1, 1)
        self.put(grid, 46, 40)
        y = 60 + min(len(d["devs"]), 10) * 46
        if d["offers"]:
            self.put(self.T("Recommended for this PC", 28, bold=True), 46, y); y += 50
            for o in d["offers"]:
                cb = Gtk.CheckButton(); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(2 * S)); v.pack_start(self.T(o["title"], 24, bold=True), False, False, 0); v.pack_start(self.T(o["why"], 20, color="#c9cbd1", width=1500), False, False, 0)
                cb.add(v); cb.set_active(o["id"] in d["sel"]); cb.set_sensitive(not busy); cb.connect("toggled", lambda w, i=o["id"]: (d["sel"].add(i) if w.get_active() else d["sel"].discard(i)))
                self.put(cb, 46, y); y += 86
        else: self.put(self.T("Every part has a driver. Nothing else to install.", 26, color="#c9cbd1"), 46, y)
        self.drv_line = self.T("", 24, color="#c9cbd1", width=1800); self.put(self.drv_line, 46, min(y + 10, 740))
        if not busy:
            go = lambda: self._drv_install() if d["sel"] else self.s6_apps()
            self.nav(go, None, self.s6_apps if d["offers"] else None, "Skip"); self.enter_handler = go
        self.show_all()
    def _drv_install(self):
        d = self.drv; pk = [p for o in d["offers"] if o["id"] in d["sel"] for p in o["pkgs"]]; self._drv_draw(busy=True)
        def run():
            p = subprocess.Popen([*HELPER, "install-drivers"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
            p.stdin.write(json.dumps(pk) + "\n"); p.stdin.close()
            for line in p.stdout:
                m = re.match(r"PROGRESS (\d+) (.*)", line)
                if m: GLib.idle_add(lambda a=m.group(1), b=m.group(2): self.drv_line.set_text(f"{a}%  ·  {b}"))
            err = p.stderr.read().strip(); rc = p.wait()
            GLib.idle_add(self._drv_done, rc, err)
        threading.Thread(target=run, daemon=True).start()
    def _drv_done(self, rc, err):
        if rc == 0: return self.s6_apps()
        self._drv_draw()
        self.drv_line.set_text((err.splitlines()[-1] if err else "Some drivers couldn't be installed.") + " Check the internet connection and try again, or skip.")
    # ---- OOBE 6
    def s6_apps(self):
        self._progress_page("Setting up your apps.", "Don't turn off your computer.", "Skip this and take me to the homescreen", self.s7_welcome); self.apps_active = True; threading.Thread(target=self._run_apps, daemon=True).start()
    def _run_apps(self):
        if getattr(self, "username", None): subprocess.run([*HELPER, "take-transfer", self.username], capture_output=True, timeout=900)
        p = subprocess.Popen([*HELPER, "install-apps"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        for line in p.stdout:
            m = re.match(r"PROGRESS (\d+) (.*)", line)
            if m and self.apps_active: GLib.idle_add(self._apps_progress, int(m.group(1)), m.group(2))
        p.wait()
        if self.apps_active: GLib.idle_add(self.s7_welcome)
    def _apps_progress(self, pct, step): self._progress(pct, step)
    # ---- OOBE 7
    def s7_welcome(self):
        self.apps_active = False; self.page(info=False); self.put(self.T("Welcome to Mercury", 54, bold=True, align="center", width=1920), 0, 518); self.put(clickable(self.T("Continue", 28, underline=True), self.finish), 900, 996); self.enter_handler = self.finish; self.show_all()
    def finish(self):
        if self.mode == "firstboot": subprocess.run([*HELPER, "finish-firstboot", self.username or ""], timeout=60)   # wait: quitting first ends the session and kills the helper before it hands over
        Gtk.main_quit()
def _gb(n):
    for u, d in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6)):
        if n >= d: return f"{n / d:.0f} {u}" if n / d >= 100 else f"{n / d:.1f} {u}"
    return f"{n / 1e3:.0f} KB" if n >= 1e3 else f"{int(n)} B"
def _dname(d):
    v = "" if (d.get("vendor") or "").startswith("0x") else d.get("vendor")  # some controllers report a bare PCI ID
    return " ".join(x for x in (v, d.get("model")) if x).strip() or (f"Drive {d['serial']}" if d.get("serial") else d["name"])
def _rgba(h): c = Gdk.RGBA(); c.parse(h); return c
def simulate():
    """Developer settings → Simulate install: the whole live setup with pretend drives, Wi-Fi and install. Nothing real runs:
    every helper, installer, network-connect and power command is answered by a fake here, so no drive is touched."""
    import io, types
    G = 1000 ** 3
    disks = [dict(name="sim0", size=512 * G, serial="SIM-0001", pttype="gpt", tran="nvme", vendor="Pretend", model="NVMe SSD", blocked="", mounted=[], free=[],
                  parts=[dict(name="sim0p1", size=512 * G, start=2048, fstype="ntfs", label="Windows", os="Windows")]),
             dict(name="sim1", size=1000 * G, serial="SIM-0002", pttype="", tran="sata", vendor="Pretend", model="Hard Drive", blocked="", mounted=[], free=[], parts=[])]
    fake_lines = {"discover": json.dumps(disks)}
    def script(a):
        j = " ".join(map(str, a)) if isinstance(a, (list, tuple)) else str(a)
        if "discover" in j: return fake_lines["discover"]
        if "mercury-install" in j and " plan " in j:
            return "PRETEND PLAN (simulation, nothing real)\n\nDrive: Pretend NVMe SSD (sim0), 512 GB\nEverything on this drive would be erased.\nNo other drive would be touched.\n\nTo continue, type exactly: PRETEND"
        if "install-apps" in j or ("mercury-install" in j and "discover" not in j):
            return "".join(f"PROGRESS {p} {m}\n" for p, m in ((5, "Getting ready"), (25, "Copying Mercury"), (60, "Setting up apps"), (90, "Finishing up"), (100, "Done"))) + "INSTALLED sim0\n"
        if "transfer-scan" in j: return json.dumps([{"i": 0, "os": "Windows", "user": "Ray", "where": "Pretend NVMe SSD (476.9 GB)", "colour": "#0a84ff", "cats": {"Documents": [214, 1.3e9], "Pictures": [3120, 8.4e9], "Desktop": [12, 4e6], "Bookmarks": [1, 2e4], "Apps": [5, 0]}, "apps": ["discord", "google chrome", "minecraft", "spotify", "steam"]},
                                                {"i": 1, "os": "Mercury", "user": "kim", "where": "Pretend Hard Drive (931.5 GB)", "colour": "#e2361f", "cats": {"Documents": [40, 2e8], "Music": [800, 4.1e9]}}])
        if "transfer-copy" in j: return "".join(f"PROGRESS {p} Documents: essay {p}.docx\n" for p in (10, 40, 75, 100)) + "COPIED 226 0\n"
        if "wifi list" in j: return "*:Pretend Home Wi-Fi:90:WPA2\n :Pretend Café:55:\n :Neighbour 5G:30:WPA3\n"
        if "device" in j and "STATE" in j: return "wlan0:wifi:connected\n"
        if "CONNECTIVITY" in j: return "full\n"
        return ""
    def risky(a):
        j = " ".join(map(str, a)) if isinstance(a, (list, tuple)) else str(a)
        return any(k in j for k in ("oobe-helper", "mercury-install", "nmcli", "systemctl", "mercury/power", "curl", "dm-tool"))
    real_run, real_popen = subprocess.run, subprocess.Popen
    class FakeP:
        def __init__(s, a, **k): s.stdout = (_sleep(2.5) or l for l in io.StringIO(script(a))); s.returncode = 0; s.stdin = io.StringIO(); s.stderr = io.StringIO()   # slow enough to watch the progress screen
        def wait(s, *_): return 0
        def poll(s): return 0
    def run(a, *x, **k):
        if not risky(a): return real_run(a, *x, **k)
        o = script(a); return types.SimpleNamespace(returncode=0, stdout=o if k.get("text") or k.get("universal_newlines") else o.encode(), stderr="")
    def popen(a, *x, **k):
        if not risky(a): return real_popen(a, *x, **k)
        if "mercury/power" in " ".join(map(str, a)): Gtk.main_quit()   # "Restart" ends the simulation
        return FakeP(a)
    subprocess.run, subprocess.Popen, subprocess.call = run, popen, lambda a, *x, **k: run(a).returncode
    import time as _t
    _sleep = _t.sleep; _t.sleep = lambda s: _sleep(min(s, .4))
    return script
def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "live"
    if mode == "simulate": simulate(); mode = "live"; os.environ["MERCURY_SKIP_HWCHECK"] = "1"
    w = Setup(mode); w.connect("destroy", Gtk.main_quit); w.show_all(); Gtk.main()
if __name__ == "__main__": main()
