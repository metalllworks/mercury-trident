#!/usr/bin/env python3
"""Application Store and Package Manager. Search real sources (Flathub and the package repositories), and install any supported file.
Opening a .deb, .rpm, .flatpak*, .AppImage, .exe, .msi or .mrc lands here, and the actual tool does the work, with its output shown."""
import json, os, re, shlex, subprocess, sys, threading
from trident.apps.base import *
from mercury.mpm import fmt_of
from trident import aquatica as AQ
CURATED = [("Firefox", "firefox", "Web browser"), ("Roblox", "sober", "Play Roblox on Mercury"), ("Steam", "steam", "Downloads Valve's genuine .deb"), ("VLC", "vlc", "Plays almost anything"), ("GIMP", "gimp", "Image editor"), ("LibreOffice", "libreoffice", "Office suite"), ("OBS Studio", "obs", "Recording and streaming"), ("Discord", "discord", "Chat, from Flathub"), ("Spotify", "spotify", "Music, from Flathub"), ("Wine", "wine", "Runs Windows apps"), ("Heroic", "heroic", "Epic Games and GOG games"), ("Lutris", "lutris", "Every game launcher in one place"),
           ("Bottles", "bottles", "Windows apps in tidy bottles"), ("ProtonUp-Qt", "protonup", "Newer Proton for Steam"), ("Prism Launcher", "minecraft", "Minecraft"), ("RetroArch", "retroarch", "Retro consoles"),
           ("GameMode", "gamemode", "More speed while you play"), ("MangoHud", "mangohud", "FPS and temperatures in games"), ("Chrome", "google chrome", "Google's browser, from Flathub"),
           ("Thunderbird", "thunderbird", "Email"), ("Telegram", "telegram", "Chat, from Flathub"), ("Zoom", "zoom", "Video calls, from Flathub"), ("VS Code", "vscode", "Code editor, from Flathub"),
           ("Blender", "blender", "3D, from Flathub"), ("Krita", "krita", "Painting, from Flathub"), ("Kdenlive", "kdenlive", "Video editing, from Flathub"), ("Audacity", "audacity", "Audio editing, from Flathub")]
ROOT_FORMATS = (".deb", ".rpm")
class App:
    GAMES = {"steam", "sober", "heroic", "lutris", "bottles", "protonup", "minecraft", "retroarch", "gamemode", "mangohud", "wine"}
    LOOK = {"firefox": ("web-browser", "#ff7a1a"), "google chrome": ("web-browser", "#34a853"), "sober": ("applications-games", "#e2231a"), "steam": ("applications-games", "#1b2838"),
            "vlc": ("multimedia-video-player", "#ff8800"), "gimp": ("applications-graphics", "#6b5f4e"), "libreoffice": ("x-office-document", "#18a303"), "obs": ("media-record", "#302e31"),
            "discord": ("user-available", "#5865f2"), "spotify": ("audio-x-generic", "#1db954"), "wine": ("applications-other", "#7f0019"), "heroic": ("applications-games", "#7c3aed"),
            "lutris": ("applications-games", "#ff9a00"), "bottles": ("applications-other", "#3584e4"), "protonup": ("software-update-available", "#c01c28"), "minecraft": ("applications-games", "#3c8527"),
            "retroarch": ("input-gaming", "#444444"), "gamemode": ("speedometer", "#e01b24"), "mangohud": ("utilities-system-monitor", "#8f3f71"), "thunderbird": ("mail-unread", "#0a84ff"),
            "telegram": ("user-available", "#2aabee"), "zoom": ("camera-web", "#2d8cff"), "vscode": ("applications-development", "#007acc"), "blender": ("applications-graphics", "#e87d0d"),
            "krita": ("applications-graphics", "#3daee9"), "kdenlive": ("applications-multimedia", "#527eb2"), "audacity": ("audio-input-microphone", "#0000cc")}
    NAV = (("discover", "Discover", "starred"), ("play", "Play", "applications-games"), ("work", "Work & Create", "applications-graphics"), ("installed", "Installed", "view-app-grid"), ("updates", "Updates", "software-update-available"), ("file", "Open a file", "document-open"))
    def __init__(self, target=None, packages=False):
        self.w = window("Package Manager" if packages or target else "Application Store", 1120, 760); self.busy = False
        card_css()
        o = Gtk.Box(); self.w.add(o); side = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4), "st-side"); side.set_size_request(210, -1); o.pack_start(side, False, False, 0)
        self.s = Gtk.SearchEntry(); self.s.set_placeholder_text("Search"); self.s.set_margin_bottom(10); side.pack_start(self.s, False, False, 0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); o.pack_start(right, True, True, 0); self.st = Gtk.Stack(); self.st.set_transition_type(Gtk.StackTransitionType.CROSSFADE); right.pack_start(self.st, True, True, 0)
        # What an install is doing: tucked away until something runs.
        log = Gtk.TextView(); log.set_editable(False); log.set_monospace(True); self.log = log; sc = scrolled(log); sc.set_size_request(-1, 170); act = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "st-activity")
        hd = Gtk.Box(margin=6); self.act_l = Gtk.Label(xalign=0); hd.pack_start(self.act_l, True, True, 6); hb = cls(Gtk.Button(label="Hide"), "st-get"); hd.pack_end(hb, False, False, 0); act.pack_start(hd, False, False, 0); act.pack_start(sc, True, True, 0)
        self.rev = Gtk.Revealer(); self.rev.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP); self.rev.add(act); right.pack_start(self.rev, False, False, 0); hb.connect("clicked", lambda *_: self.rev.set_reveal_child(False))
        self.navb = {}
        for key, label, icon in self.NAV:
            b = cls(Gtk.Button(), "st-nav"); h = Gtk.Box(spacing=10); h.pack_start(Gtk.Image.new_from_icon_name(icon + "-symbolic", Gtk.IconSize.MENU), False, False, 0); h.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0); b.add(h)
            b.connect("clicked", lambda _b, k=key: self.go(k)); side.pack_start(b, False, False, 0); self.navb[key] = b
        games = [c for c in CURATED if c[1] in self.GAMES]; apps = [c for c in CURATED if c[1] not in self.GAMES]
        self.st.add_named(self.shelf("Discover", [("Editor's pick", "Steam", "Your games, on Mercury.", "steam"), ("Made for the web", "Firefox", "Fast, private browsing.", "firefox")], [("Play", games[:6]), ("Work & Create", apps[:9])]), "discover")
        self.st.add_named(self.shelf("Play", [("Play now", "Roblox", "Runs natively on Mercury. No emulator.", "sober"), ("Every store in one place", "Heroic", "Epic, GOG and Amazon games.", "heroic")], [("Games and game tools", games)]), "play")
        self.st.add_named(self.shelf("Work & Create", [("Make something", "Blender", "3D, animation and video.", "blender"), ("Get it written", "LibreOffice", "Documents, sheets and slides.", "libreoffice")], [("Apps", apps)]), "work")
        self.st.add_named(self.results_page(), "results"); self.st.add_named(self.installed(), "installed"); self.st.add_named(self.updates(), "updates"); self.st.add_named(self.files(), "file")
        def typed(e):
            q = e.get_text().strip()
            if q: self.go("results", mark=False); self.search(q)
        self.s.connect("activate", typed); self.s.connect("search-changed", lambda e: e.get_text().strip() or self.go("discover")); self.w.show_all(); self.go("discover")
        if target: self.go("file"); GLib.idle_add(lambda: (self.preview(target), False)[1])
    def go(self, key, mark=True):
        self.st.set_visible_child_name(key)
        for k, b in self.navb.items(): (b.get_style_context().add_class if k == key and mark else b.get_style_context().remove_class)("on")
        if key == "installed": self.refresh_installed()
    def say(self, s): GLib.idle_add(lambda s=s: (self.log.get_buffer().insert(self.log.get_buffer().get_end_iter(), s + "\n"), self.log.scroll_to_iter(self.log.get_buffer().get_end_iter(), 0, False, 0, 0), False)[2])
    def run_cmd(self, argv, done=None, title=""):
        if self.busy: info(self.w, "Please wait", "Something is still installing."); return
        self.busy = True; self.say(f"--- {title or ' '.join(argv)}"); self.act_l.set_markup(f"<b>Working:</b> {GLib.markup_escape_text(title or argv[0])}"); self.rev.set_reveal_child(True)
        def go():
            try:
                p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"), cwd=os.path.expanduser("~"))
                for l in p.stdout: self.say(l.rstrip())
                rc = p.wait()
            except OSError as e: self.say(str(e)); rc = 1
            self.busy = False
            def fin():
                self.say("Finished." if rc == 0 else f"That didn't work (exit code {rc}). The reason is in the lines above."); self.act_l.set_markup("<b>Finished.</b>" if rc == 0 else "<b>That didn't work.</b> The reason is below.")
                if done: done(rc)
                return False
            GLib.idle_add(fin)
        threading.Thread(target=go, daemon=True).start()
    def mercury(self, line, root_=False, done=None):
        self.run_cmd((["pkexec", "/usr/bin/mercury", "-c", line] if root_ else ["mercury", "-c", line]), done, line)
    def install_name(self, name):
        try: from mercury.mpm import FRIENDLY; how = FRIENDLY.get(name.lower(), ("apt",))[0]
        except ImportError: how = "apt"
        self.mercury(f"install {name}", root_=how != "flatpak", done=lambda rc: self.refresh_installed())   # Flathub apps install per user, without the admin password
    # ---- cards
    def card(self, name, sub, icon, col, button, fn, menu=(), danger=False):
        """One app as a card: a big icon chip, its name, one line about it, and one button."""
        b = cls(Gtk.Box(spacing=12), "st-tile"); b.set_size_request(270, -1); b.pack_start(AQ.chip(icon, col, 56), False, False, 0)
        t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); t.set_valign(Gtk.Align.CENTER); n = Gtk.Label(xalign=0); n.set_markup(f"<b>{GLib.markup_escape_text(name)}</b>"); n.set_ellipsize(Pango.EllipsizeMode.END); n.set_max_width_chars(18)
        d = cls(Gtk.Label(label=sub, xalign=0), "st-sub"); d.set_line_wrap(True); d.set_lines(2); d.set_ellipsize(Pango.EllipsizeMode.END); d.set_max_width_chars(22); t.pack_start(n, False, False, 0); t.pack_start(d, False, False, 0); b.pack_start(t, True, True, 0)
        g = cls(Gtk.Button(label=button), "st-get", *(("danger",) if danger else ())); g.set_valign(Gtk.Align.CENTER); g.connect("clicked", lambda *_: fn()); b.pack_end(g, False, False, 0)
        ev = Gtk.EventBox(); ev.add(b); items = [(f"{button} {name}", lambda *_: fn()), *menu, ("Copy name", lambda *_: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(name, -1))]
        ev.connect("button-press-event", lambda w, e: e.button == 3 and (popup(e, items, w), True)[1]); return ev
    def opener(self, key):
        """The command that starts an app from the shelves if it is already installed, else None."""
        try: from mercury.mpm import FRIENDLY; how, what = FRIENDLY.get(key, (None, None))[:2]
        except ImportError: return None
        if how == "flatpak": return ["flatpak", "run", what] if any(os.path.isdir(os.path.join(d, "app", what)) for d in ("/var/lib/flatpak", os.path.expanduser("~/.local/share/flatpak"))) else None
        if how == "apt" and not any(os.path.exists(f"/var/lib/dpkg/info/{what}{s}.list") for s in ("", ":amd64")): return None
        for a in Gio.AppInfo.get_all():   # the app's own launcher knows the right command
            exe = os.path.basename((a.get_executable() or "")).lower()
            if a.should_show() and (exe == key or exe == (what or "").lower() or exe.startswith(key.split()[0] + "-") or key in a.get_id().lower()): return ["gtk-launch", a.get_id()]
        return None
    def tile(self, name, key, desc):
        icon, col = self.LOOK.get(key, ("application-x-executable", "#636366")); op = self.opener(key)
        return self.card(name, desc, icon, col, "OPEN", lambda: launch(op)) if op else self.card(name, desc, icon, col, "GET", lambda: self.install_name(key))
    def flow(self):
        fb = Gtk.FlowBox(); fb.set_selection_mode(Gtk.SelectionMode.NONE); fb.set_min_children_per_line(2); fb.set_max_children_per_line(3); fb.set_homogeneous(True); fb.set_row_spacing(10); fb.set_column_spacing(10); fb.set_valign(Gtk.Align.START); return fb
    def shelf(self, title, heroes, sections):
        """A store page like Discover: a big title, two picture cards across the top, then shelves of app cards."""
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=26); v.pack_start(cls(Gtk.Label(label=title, xalign=0), "st-title"), False, False, 0)
        h = Gtk.Box(spacing=16, homogeneous=True)
        for kicker, name, sub, key in heroes:
            icon, col = self.LOOK.get(key, ("application-x-executable", "#636366")); h.pack_start(hero(kicker, name, sub, icon, col, lambda k=key: self.install_name(k)), True, True, 0)
        v.pack_start(h, False, False, 0)
        for name, items in sections:
            v.pack_start(cls(Gtk.Label(label=name, xalign=0, margin_top=8), "st-sec"), False, False, 0); fb = self.flow()
            for n, k, d in items: fb.add(self.tile(n, k, d))
            v.pack_start(fb, False, False, 0)
        return scrolled(v, h=False)
    # ---- search
    def results_page(self):
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=26); self.rtitle = cls(Gtk.Label(xalign=0), "st-title"); v.pack_start(self.rtitle, False, False, 0); self.rflow = self.flow(); v.pack_start(self.rflow, False, False, 0); return scrolled(v, h=False)
    def search(self, q):
        if not q: return
        self.rtitle.set_text(f"Searching for “{q}”…"); [c.destroy() for c in self.rflow.get_children()]
        def get():
            out_ = []
            try: fl = sh(["flatpak", "search", "--columns=name,description,application", q], timeout=20).stdout.splitlines()
            except subprocess.TimeoutExpired: fl = []   # Flathub didn't answer: still show what the repositories have
            for l in fl:
                f = l.split("\t")
                if len(f) >= 3: out_.append([f[0], f[1], "Flathub", f[2]])
            for l in sh(["apt-cache", "search", "--names-only", q]).stdout.splitlines()[:40]:
                n, _, d = l.partition(" - "); out_.append([n, d, "Repository", n])
            return out_
        def show(rows):
            if self.s.get_text().strip() != q: return   # the user has typed something else since
            self.rtitle.set_text(f"Results for “{q}”" if rows else f"Nothing found for “{q}”")
            for n, d, src, ident in rows[:60]:
                self.rflow.add(self.card(n, f"{d}\n{src}" if d else src, *(("system-software-install", "#0a84ff") if src == "Flathub" else ("package-x-generic", "#8e8e93")), "GET", lambda i=ident: self.install_name(i)))
            self.rflow.show_all()
        run_async(get, show)
    # ---- installed
    def installed(self):
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=26); h = Gtk.Box(spacing=12); h.pack_start(cls(Gtk.Label(label="Installed", xalign=0), "st-title"), True, True, 0)
        f = Gtk.SearchEntry(); f.set_placeholder_text("Find an app or a system package"); f.set_valign(Gtk.Align.CENTER); f.set_size_request(280, -1); h.pack_end(f, False, False, 0); self.ifilter = f; f.connect("search-changed", lambda *_: self.refresh_installed())
        v.pack_start(h, False, False, 0); self.inote = cls(Gtk.Label(xalign=0, wrap=True), "st-sub"); v.pack_start(self.inote, False, False, 0); self.iflow = self.flow(); v.pack_start(self.iflow, False, False, 0); return scrolled(v, h=False)
    def refresh_installed(self):
        q = self.ifilter.get_text().lower().strip()
        def get():
            rows = []
            for l in sh(["flatpak", "list", "--app", "--columns=name,application,version"]).stdout.splitlines():
                f = l.split("\t")
                if len(f) >= 2: rows.append([f[0], f[1], f[2] if len(f) > 2 else "", "Flatpak"])
            try:
                for k, v in json.load(open(os.path.expanduser("~/.local/share/mercury/apps.json"))).items():
                    if v["kind"] in ("appimage", "wine", "mrc", "archive"): rows.append([v["name"], v["name"], v.get("version", ""), {"appimage": "AppImage", "wine": "Windows (Wine)", "mrc": "Mercury app", "archive": "Archive"}[v["kind"]]])
            except (OSError, ValueError): pass
            if q:   # system packages only when asked for by name: there are thousands
                for l in sh("dpkg-query -W -f='${Package}\\t${Version}\\n'").stdout.splitlines():
                    f = l.split("\t")
                    if q in f[0]: rows.append([f[0], f[0], f[1], "Debian package"])
            return [r for r in rows if q in r[0].lower() or q in r[1].lower()][:90]
        def show(rows):
            if self.ifilter.get_text().lower().strip() != q: return
            [c.destroy() for c in self.iflow.get_children()]; self.inote.set_text("" if q else "Your apps. Type a name above to find system packages too." if rows else "No apps from the Store yet. Type a name above to find system packages.")
            look = {"Flatpak": ("system-software-install", "#0a84ff"), "Debian package": ("package-x-generic", "#8e8e93"), "Windows (Wine)": ("applications-other", "#7f0019")}
            for name, ident, ver, kind in rows:
                rm = lambda i=ident, n=name, k=kind: confirm(self.w, f"Uninstall {n}?", "", "Remove") and self.mercury(f"uninstall {i}", root_=k == "Debian package", done=lambda rc: self.refresh_installed())
                self.iflow.add(self.card(name, f"{ver}\n{kind}" if ver else kind, *look.get(kind, ("application-x-executable", "#636366")), "Remove", rm, menu=[("Verify", lambda *_, i=ident: self.mercury(f"verify application {i}"))], danger=True))
            self.iflow.show_all()
        run_async(get, show)
    # ---- updates
    def updates(self):
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=26); v.pack_start(cls(Gtk.Label(label="Updates", xalign=0), "st-title"), False, False, 0); h = Gtk.Box(spacing=16, homogeneous=True)
        h.pack_start(hero("Step 1", "Check for updates", "See what's new for your apps and Mercury.", "view-refresh", "#0a84ff", lambda: self.mercury("show available updates"), 170), True, True, 0)
        h.pack_start(hero("Step 2", "Install everything", "Keep the computer on until it finishes.", "software-update-available", "#30d158", lambda: confirm(self.w, "Install all updates?", "Keep the computer on until this finishes.", "Install") and self.mercury("update system", root_=True), 170), True, True, 0)
        v.pack_start(h, False, False, 0); v.pack_start(cls(Gtk.Label(label="A restore point is made first, so an update can be undone.", xalign=0), "st-sub"), False, False, 0); return v
    # ---- files
    def files(self):
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=26); b.pack_start(cls(Gtk.Label(label="Open a file", xalign=0), "st-title"), False, False, 0); h = Gtk.Box(spacing=8); self.fpath = Gtk.Entry(); self.fpath.set_placeholder_text("A .deb, .rpm, .flatpak, .flatpakref, .flatpakrepo, .AppImage, .exe, .msi, .dmg, .mrc, .tar.gz or .zip"); h.pack_start(self.fpath, True, True, 0); br = Gtk.Button(label="Choose…"); h.pack_start(br, False, False, 0); b.pack_start(h, False, False, 0); self.fdesc = Gtk.Label(xalign=0, wrap=True, selectable=True); b.pack_start(self.fdesc, False, False, 0); self.finst = Gtk.Button(label="Install"); self.finst.get_style_context().add_class("suggested-action"); b.pack_start(self.finst, False, False, 0); self.finst.connect("clicked", self.install_file)
        def choose(*_):
            d = Gtk.FileChooserDialog(title="Choose a package", transient_for=self.w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK); r = d.run(); p = d.get_filename(); d.destroy()
            if r == Gtk.ResponseType.OK and p: self.preview(p)
        br.connect("clicked", choose); self.fpath.connect("activate", lambda e: self.preview(e.get_text())); return b
    def preview(self, p):
        if p.startswith("file://"): p = GLib.filename_from_uri(p)[0]
        self.fpath.set_text(p); f = fmt_of(p); t = f"{os.path.basename(p)}\n"
        if f is None: self.fdesc.set_text(t + "Mercury doesn't know how to install this kind of file."); self.finst.set_sensitive(False); return
        self.finst.set_sensitive(True)
        if f == ".deb":
            g = lambda k: sh(["dpkg-deb", "-f", p, k]).stdout.strip(); t += f"Debian package: {g('Package')} {g('Version')} for {g('Architecture')}\nFrom: {g('Maintainer')}\n{g('Description').splitlines()[0] if g('Description') else ''}\nNeeds: {g('Depends')[:500]}\n\napt will download what it needs, and the package's own install scripts will run as administrator. Only install software you trust."
        elif f == ".mrc":
            try:
                from mercury.mpm import read_mrc
                man, _ = read_mrc(p); t += f"Mercury app: {man['name']} {man['version']}\nSignature checks out.\nWants access to: {', '.join(man['permissions']) or 'nothing beyond its own folder'}"
            except Exception as e: t += getattr(e, "message", str(e)); self.finst.set_sensitive(False)
        elif f in (".exe", ".msi"): t += "Windows program. It runs through Wine, in its own prefix. Not every Windows app works."
        elif f == ".rpm": t += "RPM package. It's converted with alien, then installed. RPM dependency names don't always match, so check the app runs."
        else: t += {".appimage": "Portable Linux app.", ".flatpak": "Flatpak bundle.", ".flatpakref": "Flatpak reference: downloads the app from its repository.", ".flatpakrepo": "Adds a Flatpak repository."}.get(f, "Archive. It'll be extracted to your Applications folder.")
        self.fdesc.set_text(t)
    def install_file(self, *_):
        p = self.fpath.get_text(); f = fmt_of(p)
        if not f: return
        self.mercury(f"install package {shlex.quote(os.path.abspath(p))}", root_=f in ROOT_FORMATS, done=lambda rc: self.refresh_installed())
def main():
    a = sys.argv[1:]; pk = "--packages" in a; a = [x for x in a if x != "--packages"]; App(a[0] if a else None, pk); Gtk.main()
if __name__ == "__main__": main()
