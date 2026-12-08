#!/usr/bin/env python3
"""Install and uninstall apps the way Windows does: opening a package file shows a setup wizard (Install, a progress
bar, Finish with "Open the app"), and Settings > Applications lists every installed app with its size and an Uninstall
button. The work itself is done by mercury's package commands (mercury/mpm.py)."""
import glob, json, os, re, shlex, subprocess, sys, threading, time
from trident.apps.base import *
from trident import aquatica as AQ
from mercury.mpm import fmt_of
SYSTEM = "/usr/share/mercury/system-packages.txt"   # what the image shipped with: listed, not removable
KINDS = {".deb": "Linux package", ".rpm": "RPM package", ".flatpak": "Flatpak", ".flatpakref": "Flatpak", ".flatpakrepo": "Flatpak source", ".appimage": "Portable app",
         ".exe": "Windows program", ".msi": "Windows installer", ".mrc": "Mercury app"}
LOOK = {"Flatpak": ("system-software-install", "#0a84ff"), "Linux package": ("package-x-generic", "#8e8e93"), "Windows": ("application-x-ms-dos-executable", "#0078d4"),
        "Portable app": ("application-x-executable", "#ff9f0a"), "Mercury app": ("mercury", "#bf5af2"), "Archive": ("package-x-generic", "#636366")}
def _flatpak_size(s):
    m = re.match(r"([\d.,]+)\s*([kMGT]?B)", s or "")
    return int(float(m.group(1).replace(",", ".")) * {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}[m.group(2)]) if m else 0
def _du(p):
    r = sh(["du", "-sb", p]); return int(r.stdout.split()[0]) if r.returncode == 0 and r.stdout else 0
def installed():
    """Every app a person installed or can see: dicts with name, kind, size (bytes), date (epoch or 0), id (what uninstall takes), removable."""
    rows = []
    for l in sh(["flatpak", "list", "--app", "--columns=name,application,size"]).stdout.splitlines():
        f = l.split("\t")
        if len(f) >= 2:
            d = next((p for p in (os.path.expanduser(f"~/.local/share/flatpak/app/{f[1]}"), f"/var/lib/flatpak/app/{f[1]}") if os.path.isdir(p)), None)
            rows.append(dict(name=f[0], kind="Flatpak", size=_flatpak_size(f[2] if len(f) > 2 else ""), date=os.path.getmtime(d) if d else 0, id=f[1], removable=True))
    try: db = json.load(open(os.path.expanduser("~/.local/share/mercury/apps.json")))
    except (OSError, ValueError): db = {}
    prefixes = set()
    for v in db.values():
        k = v.get("kind")
        if k == "wine": prefixes.add(os.path.basename(v.get("prefix", "").rstrip("/"))); continue
        if k in ("appimage", "mrc", "archive"):
            p = v.get("path", ""); rows.append(dict(name=v["name"], kind={"appimage": "Portable app", "mrc": "Mercury app", "archive": "Archive"}[k], size=_du(p) if os.path.exists(p) else 0,
                                                    date=os.path.getmtime(p) if os.path.exists(p) else 0, id=v["name"], removable=True))
    # Windows: one row per Windows environment, named after the programs its installer put in the Start menu.
    menus = {}
    for f in glob.glob(os.path.expanduser("~/.local/share/applications/wine/**/*.desktop"), recursive=True):
        try: t = open(f, errors="replace").read()
        except OSError: continue
        m = re.search(r"WINEPREFIX=\"?([^\" ]+)", t); n = re.search(r"^Name=(.+)$", t, re.M)
        if m and n and not re.search(r"uninstall|readme|help|website", n.group(1), re.I): menus.setdefault(os.path.basename(m.group(1).rstrip("/")), []).append(n.group(1))
    for l in sh(["mercury-windows-app", "--list"]).stdout.splitlines():
        f = l.split("\t")
        if len(f) == 3:
            names = sorted(set(menus.get(f[0], [])))
            rows.append(dict(name=", ".join(names[:3]) or f[0], kind="Windows", size=int(f[1] or 0), date=os.path.getmtime(f[2]), id=f[0], removable=True, prefix=f[0]))
    # Linux packages with an app in the menu.
    files = [f for f in glob.glob("/usr/share/applications/*.desktop") if "NoDisplay=true" not in open(f, errors="replace").read()]
    owners = {}
    for l in sh(["dpkg", "-S", *files]).stdout.splitlines() if files else []:
        pk, _, path = l.partition(": "); owners.setdefault(pk.split(":")[0], path)
    try: system = set(open(SYSTEM).read().split())
    except OSError: system = set()
    if owners:
        info_ = {l.split("\t")[0]: l.split("\t")[1:] for l in sh(["dpkg-query", "-W", "-f=${Package}\t${Installed-Size}\n", *owners]).stdout.splitlines() if "\t" in l}
        for pk, path in owners.items():
            try: name = re.search(r"^Name=(.+)$", open(path, errors="replace").read(), re.M).group(1)
            except (OSError, AttributeError): name = pk
            lst = f"/var/lib/dpkg/info/{pk}.list" if os.path.exists(f"/var/lib/dpkg/info/{pk}.list") else f"/var/lib/dpkg/info/{pk}:amd64.list"
            rows.append(dict(name=name, kind="Linux package", size=int((info_.get(pk) or ["0"])[0] or 0) * 1024, date=os.path.getmtime(lst) if os.path.exists(lst) else 0,
                             id=pk, removable=pk not in system and not pk.startswith(("mercury", "trident", "quicksilver", "hermes", "linux-"))))
    return sorted(rows, key=lambda r: r["name"].lower())
def uninstall_argv(r):
    if r["kind"] == "Windows": return ["mercury-windows-app", "--remove", r["prefix"]]
    if r["kind"] == "Linux package": return ["pkexec", "/usr/bin/mercury", "-c", f"uninstall {r['id']}"]
    return ["mercury", "-c", f"uninstall {r['id']}"]
def apps_list(parent):
    """The Installed apps list for Settings: search, sort, size, date and Uninstall, like Windows' Apps & features."""
    v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8); top = Gtk.Box(spacing=8); q = Gtk.SearchEntry(); q.set_placeholder_text("Search apps"); top.pack_start(q, True, True, 0)
    sort = Gtk.ComboBoxText(); [sort.append(k, n) for k, n in (("name", "Sort by name"), ("size", "Sort by size"), ("date", "Sort by install date"))]; sort.set_active_id("name"); top.pack_start(sort, False, False, 0)
    v.pack_start(top, False, False, 0); note = Gtk.Label(xalign=0); note.get_style_context().add_class("dim-label"); v.pack_start(note, False, False, 0)
    lb = Gtk.ListBox(); lb.set_selection_mode(Gtk.SelectionMode.NONE); lb.get_style_context().add_class("aq-list"); v.pack_start(lb, False, False, 0); data = []
    def draw(*_):
        [c.destroy() for c in lb.get_children()]; t = q.get_text().lower().strip(); k = sort.get_active_id()
        rows = [r for r in data if t in r["name"].lower() or t in r["kind"].lower()]
        rows.sort(key=(lambda r: r["name"].lower()) if k == "name" else (lambda r: -r[k]))
        note.set_text(f"{len(rows)} apps  ·  {human(sum(r['size'] for r in rows))}")
        for r in rows:
            h = Gtk.Box(spacing=12); [f(6) for f in (h.set_margin_top, h.set_margin_bottom)]; [f(8) for f in (h.set_margin_start, h.set_margin_end)]
            h.pack_start(AQ.chip(*LOOK.get(r["kind"], ("application-x-executable", "#636366")), 34), False, False, 0)
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); n = Gtk.Label(xalign=0); n.set_markup(f"<b>{GLib.markup_escape_text(r['name'])}</b>"); n.set_ellipsize(Pango.EllipsizeMode.END); c.pack_start(n, False, False, 0)
            s = Gtk.Label(label=r["kind"] + (f"  ·  installed {time.strftime('%-d %b %Y', time.localtime(r['date']))}" if r["date"] else "") + ("" if r["removable"] else "  ·  part of Mercury"), xalign=0); s.get_style_context().add_class("dim-label"); c.pack_start(s, False, False, 0)
            h.pack_start(c, True, True, 0); h.pack_start(Gtk.Label(label=human(r["size"]) if r["size"] else ""), False, False, 0)
            b = Gtk.Button(label="Uninstall"); b.set_sensitive(r["removable"]); b.set_valign(Gtk.Align.CENTER); b.connect("clicked", lambda _b, r=r: remove(r, _b)); h.pack_start(b, False, False, 0)
            row_ = Gtk.ListBoxRow(); row_.add(h); lb.add(row_)
        lb.show_all()
    def remove(r, b):
        if not confirm(parent, f"Uninstall {r['name']}?", "Its files in your home folder stay." if r["kind"] == "Linux package" else "The app and its own settings are removed.", "Remove"): return
        b.set_sensitive(False); b.set_label("Removing…")
        def done(res):
            if res.returncode: error(parent, f"{r['name']} wasn't removed", (res.stderr or res.stdout).strip()[-600:])
            load()
        run_async(lambda: subprocess.run(uninstall_argv(r), capture_output=True, text=True), done)
    def load(): note.set_text("Looking for apps…"); run_async(installed, lambda d: (data.clear(), data.extend(d), draw()))
    q.connect("search-changed", draw); sort.connect("changed", draw); load(); return v
def describe(p):
    """(name, kind, details) for a package file, read from the file itself where the format allows."""
    f = fmt_of(p); base = os.path.basename(p); name = re.sub(r"[-_ .]?(setup|installer|install|x86_64|amd64|x64|win64|\d[\d.]*)([-_ .].*)?$", "", base.rsplit(".", 1)[0], flags=re.I) or base
    detail = ""
    if f == ".deb":
        g = lambda k: sh(["dpkg-deb", "-f", p, k]).stdout.strip(); name = g("Package") or name; d = g("Description"); detail = f"Version {g('Version')}\nPublisher: {g('Maintainer')}\n{d.splitlines()[0] if d else ''}"
    elif f == ".mrc":
        try:
            from mercury.mpm import read_mrc
            man, _ = read_mrc(p); name = man["name"]; detail = f"Version {man['version']}\nSignature checks out.\nCan use: {', '.join(man['permissions']) or 'only its own folder'}"
        except Exception as e: detail = getattr(e, "message", str(e))
    elif f in (".exe", ".msi"): detail = "Runs in its own Windows environment with DirectX, .NET and a web view set up. Programs that need a Windows kernel driver, like some anti-cheat, can't run."
    return name, KINDS.get(f, "Archive"), detail
class Wizard:
    def __init__(self, path):
        self.p = os.path.abspath(path); self.f = fmt_of(self.p); self.name, self.kind, detail = describe(self.p)
        self.w = window(f"{self.name} Setup", 620, 420); self.w.set_resizable(False)
        o = Gtk.Box(); self.w.add(o); side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=28); side.set_size_request(170, -1); side.get_style_context().add_class("aq-sidebar")
        side.pack_start(AQ.chip(*LOOK.get(self.kind, LOOK["Windows"] if self.f in (".exe", ".msi") else ("system-software-install", "#0a84ff")), 96), False, False, 0); o.pack_start(side, False, False, 0)
        r = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=28); o.pack_start(r, True, True, 0); self.st = Gtk.Stack(); self.st.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT); r.pack_start(self.st, True, True, 0)
        nav = Gtk.Box(spacing=8); r.pack_end(nav, False, False, 0); self.cancel = Gtk.Button(label="Cancel"); self.cancel.connect("clicked", lambda *_: self.w.destroy()); nav.pack_end(self.cancel, False, False, 0)
        self.go = Gtk.Button(label="Install"); self.go.get_style_context().add_class("suggested-action"); self.go.connect("clicked", self.next); nav.pack_end(self.go, False, False, 0)
        p1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10); p1.pack_start(text(f"Install {self.name}", 22, bold=True), False, False, 0)
        p1.pack_start(Gtk.Label(label=f"{self.kind}  ·  {os.path.basename(self.p)}  ·  {human(os.path.getsize(self.p)) if os.path.exists(self.p) else ''}", xalign=0), False, False, 0)
        d = Gtk.Label(label=detail, xalign=0, wrap=True); d.set_max_width_chars(44); d.get_style_context().add_class("dim-label"); p1.pack_start(d, False, False, 0)
        if self.f is None: self.go.set_sensitive(False); d.set_text("Mercury can't install this kind of file.")
        if self.f in (".deb", ".rpm"): p1.pack_start(Gtk.Label(label="Installing for everyone on this PC asks for your password.", xalign=0, wrap=True), False, False, 0)
        self.st.add_named(p1, "start")
        p2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14); p2.pack_start(text(f"Installing {self.name}", 22, bold=True), False, False, 0)
        self.bar = Gtk.ProgressBar(); p2.pack_start(self.bar, False, False, 6); self.line = Gtk.Label(xalign=0, wrap=True); self.line.set_ellipsize(Pango.EllipsizeMode.END); self.line.set_lines(2); self.line.get_style_context().add_class("dim-label"); p2.pack_start(self.line, False, False, 0)
        self.st.add_named(p2, "work")
        p3 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12); self.head = text("", 22, bold=True); p3.pack_start(self.head, False, False, 0); self.msg = Gtk.Label(xalign=0, wrap=True, selectable=True); self.msg.set_max_width_chars(44); p3.pack_start(self.msg, False, False, 0)
        self.open = Gtk.CheckButton(label=f"Open {self.name}"); self.open.set_active(True); p3.pack_start(self.open, False, False, 0); self.st.add_named(p3, "done")
        self.w.show_all(); self.open.hide()
    def next(self, *_):
        page = self.st.get_visible_child_name()
        if page == "done":
            if self.open.get_visible() and self.open.get_active() and self.new: launch(["gtk-launch", self.new[0]])
            self.w.destroy(); return
        self.st.set_visible_child_name("work"); self.go.set_sensitive(False); self.cancel.set_sensitive(False); self.before = {a.get_id() for a in Gio.AppInfo.get_all()}
        GLib.timeout_add(90, lambda: (self.bar.pulse(), self.st.get_visible_child_name() == "work")[1])
        argv = (["pkexec", "/usr/bin/mercury", "-c"] if self.f in (".deb", ".rpm") else ["mercury", "-c"]) + [f"install package {shlex.quote(self.p)}"]
        def run():
            try:
                pr = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); tail = []
                from trident import notch
                for l in pr.stdout:
                    l = l.strip()
                    if l: tail = (tail + [l])[-12:]; GLib.idle_add(self.line.set_text, l[:200]); notch.post("install-" + self.name, f"Installing {self.name}", l[:80], icon="system-software-install-symbolic", ttl=120)
                rc = pr.wait(); notch.clear("install-" + self.name)
            except OSError as e: rc, tail = 1, [str(e)]
            GLib.idle_add(self.finish, rc, tail)
        threading.Thread(target=run, daemon=True).start()
    def finish(self, rc, tail):
        self.new = sorted({a.get_id() for a in Gio.AppInfo.get_all() if a.should_show()} - self.before)
        self.st.set_visible_child_name("done"); self.go.set_label("Finish"); self.go.set_sensitive(True); self.cancel.hide()
        if rc == 0:
            self.head.set_text(f"{self.name} is installed"); self.msg.set_text("It's in the Start menu. Remove it any time from Settings > Applications.")
            if self.new: self.open.show()
        elif rc in (126, 127) and self.f in (".deb", ".rpm"): self.head.set_text("Setup was cancelled"); self.msg.set_text("Nothing was installed.")
        else: self.head.set_text(f"{self.name} couldn't be installed"); self.msg.set_text("\n".join(tail[-6:]))
        return False
def main():
    a = [x for x in sys.argv[1:] if not x.startswith("-")]
    if not a: os.execvp("trident-settings", ["trident-settings", "--page", "applications"])
    p = GLib.filename_from_uri(a[0])[0] if a[0].startswith("file://") else a[0]; Wizard(p); Gtk.main()
if __name__ == "__main__": main()
