#!/usr/bin/env python3
"""Bring your stuff over: finds Windows, macOS and Linux (Arch, CachyOS, Debian, Ubuntu, Fedora…) installs on other drives
and copies Documents, Pictures, Music, Videos, Desktop, Downloads, fonts, bookmarks and SSH keys into this home.
Sources are only ever mounted read-only and never written to. Copies land in "<Folder>/From <OS>" so nothing here is overwritten.
Run `python3 -m trident.apps.importer --selftest` to check detection and copying on fake drives."""
import json, re, shutil, sys, tempfile, time
from trident.apps.base import *
from trident.transfer import *
from trident.transfer import _os_name, _xdg_dirs, _resolve, _ls, _looks_like_home_partition
def dest_for(cat, prof):
    c = next(c for c in CATS if c[0] == cat); d = c[5]; tag = f"From {prof['os']} ({prof['user']})"
    if d.startswith("~"): return os.path.join(os.path.expanduser(d), tag) if cat == "Fonts" else os.path.join(os.path.expanduser("~/.ssh"), "from-" + re.sub(r"[^\w.-]+", "-", prof["os"] + "-" + prof["user"]).lower())
    base = GLib.get_user_special_dir(getattr(GLib.UserDirectory, "DIRECTORY_" + d)) or os.path.expanduser("~/" + cat)
    return os.path.join(base, tag)

def mount_ro(dev):
    """Mounts read-only through udisks (asks for the admin password for internal drives). Returns the mount point or raises."""
    r = sh(["udisksctl", "mount", "-b", dev, "-o", "ro"])
    m = re.search(r" at (.+?)\.?$", (r.stdout or "").strip())
    if r.returncode or not m:
        if "already mounted" in (r.stderr or ""):
            m2 = re.search(r"mounted at [`'\"]?(.+?)[`'\"]?\.?$", r.stderr.strip()); return m2.group(1) if m2 else None
        err = (r.stderr or r.stdout or "").strip()
        if "NotAuthorized" in err: raise RuntimeError("needs your password to open. Press Look again and enter it when asked.")
        if "hibernat" in err.lower() or "unclean" in err.lower(): raise RuntimeError("Windows didn't shut down fully (Fast Startup). Start Windows, choose Shut down while holding Shift, then look again.")
        raise RuntimeError(err.splitlines()[-1] if err else "couldn't be opened.")
    return m.group(1)

class App:
    def __init__(self):
        self.w = window("Bring your stuff over", 1060, 720, "document-import"); card_css()
        css = Gtk.CssProvider(); css.load_from_data(b".imp-tile { border-radius: 18px; border: 2px solid transparent; background: rgba(255,255,255,.06); transition: all 160ms ease; } .imp-tile:hover { background: rgba(255,255,255,.12); } .imp-tile:checked { background: rgba(10,132,255,.28); border-color: #0a84ff; } .imp-tile:disabled { opacity: .45; }")
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 820); self.mounted = []; self.cancel = False; self.w.connect("destroy", lambda *_: self.unmount())
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24); self.w.add(scrolled(v, h=False))
        v.pack_start(cls(Gtk.Label(label="Bring your stuff over", xalign=0), "st-title"), False, False, 0)
        v.pack_start(cls(Gtk.Label(label="Copy your files from Windows, macOS or another Linux (Arch, CachyOS, Debian, Ubuntu, Fedora…). Other drives are opened read-only and never changed. Copies go into “From …” folders, so nothing here is overwritten.", xalign=0, wrap=True), "st-sub"), False, False, 0)
        self.stack = Gtk.Stack(); self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT); self.stack.set_transition_duration(260); v.pack_start(self.stack, True, True, 0)
        self.home = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14); self.stack.add_named(self.home, "home")
        self.pick = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14); self.stack.add_named(self.pick, "pick")
        self.w.show_all(); self.scan()
    def clear(self, box):
        for c in box.get_children(): box.remove(c)
    def scan(self):
        self.clear(self.home)
        sp = Gtk.Spinner(); sp.start(); row = Gtk.Box(spacing=10); row.pack_start(sp, False, False, 0); row.pack_start(cls(Gtk.Label(label="Looking at your drives…", xalign=0), "st-sub"), False, False, 0)
        self.home.pack_start(row, False, False, 0); self.home.show_all()
        parts = partitions()
        def done(found, locked, failed):
            self.clear(self.home)
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, column_spacing=14, row_spacing=14, homogeneous=True)
            for p in found:
                n = len(p["src"]) + bool(p["bookmarks"])
                flow.add(hero(p["os"], p["user"], f"{n} kind{'s' if n != 1 else ''} of stuff · {p['label']}", "computer", p["colour"], lambda p=p: self.choose(p), 170, f"Bring over {p['user']}'s files from {p['os']}", 260))
            flow.add(hero("Anywhere else", "Choose a folder", "A backup drive, a USB stick, a copied home", "folder-open", "#5e5ce6", self.folder, 170, "Pick a folder that holds a user's files", 260))
            self.home.pack_start(flow, False, False, 0)
            if not found: self.home.pack_start(cls(Gtk.Label(label="No other system found on your drives. Plug in the drive from your old computer, or choose a folder.", xalign=0, wrap=True), "st-sub"), False, False, 0)
            for path, why in locked + failed: self.home.pack_start(cls(Gtk.Label(label=f"{path} {why}", xalign=0, wrap=True), "st-sub"), False, False, 0)
            again = cls(Gtk.Button(label="Look again"), "st-get"); again.set_halign(Gtk.Align.START); again.connect("clicked", lambda *_: self.scan()); self.home.pack_start(again, False, False, 0)
            self.home.show_all(); return False
        def work():
            found, locked, failed = [], [], []
            for p in parts:
                if p["fstype"] in ("crypto_luks", "bitlocker"): locked.append((p["path"], "is encrypted. Unlock it in Files first, then look again.")); continue
                if p["fstype"] not in FS_OK: continue
                mp = p["mount"]
                if not mp:
                    try: mp = mount_ro(p["path"]); self.mounted.append(p["path"])
                    except Exception as e: failed.append((p["path"], str(e))); continue
                if mp: found += profiles(mp, f"{p['label'] or p['model'] or p['path']} ({human(p['size'])})")
            GLib.idle_add(done, found, locked, failed)
        threading.Thread(target=work, daemon=True).start()
    def folder(self):
        d = Gtk.FileChooserDialog(title="Which folder holds the files?", parent=self.w, action=Gtk.FileChooserAction.SELECT_FOLDER); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use this folder", Gtk.ResponseType.OK)
        r = d.run(); path = d.get_filename(); d.destroy()
        if r != Gtk.ResponseType.OK or not path: return
        found = profiles(path, path)
        if not found:   # the folder is itself a home (or a backup of one)
            src = {c[0]: p for c in CATS if (p := _resolve(path, "linux", c[4]["linux"]) or _resolve(path, "win", c[4]["win"]))}
            found = [{"os": "a folder", "family": "linux", "user": os.path.basename(path), "home": path, "colour": "#5e5ce6", "src": src or {"Documents": path}, "bookmarks": [], "label": path}]
        self.choose(found[0]) if len(found) == 1 else self.scan_show(found)
    def scan_show(self, found):
        self.clear(self.home); flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, column_spacing=14, row_spacing=14, homogeneous=True)
        for p in found: flow.add(hero(p["os"], p["user"], p["label"], "computer", p["colour"], lambda p=p: self.choose(p), 170, None, 260))
        self.home.pack_start(flow, False, False, 0); self.home.show_all()
    def choose(self, prof):
        self.clear(self.pick); self.prof = prof; self.sel = {}
        head = Gtk.Box(spacing=10); back = cls(Gtk.Button(label="‹ Back"), "st-get"); back.connect("clicked", lambda *_: self.stack.set_visible_child_name("home"))
        head.pack_start(back, False, False, 0); head.pack_start(cls(Gtk.Label(label=f"{prof['user']} on {prof['os']}", xalign=0), "st-sec"), False, False, 0); self.pick.pack_start(head, False, False, 0)
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=12, row_spacing=12, homogeneous=True); self.pick.pack_start(flow, False, False, 0)
        self.sizes = {}
        items = [(c[0], c[1], c[2], c[3]) for c in CATS if c[0] in prof["src"]] + ([("Bookmarks", "Bookmarks", "user-bookmarks", "#ff6961")] if prof["bookmarks"] else []) + ([("Apps", "Apps", "system-software-install", "#0a84ff")] if prof.get("apps") else [])
        for key, label, icon, col in items:
            t = cls(Gtk.ToggleButton(), "imp-tile"); t.set_active(key not in ("SSH",)); self.sel[key] = t   # private keys: only when asked
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=10)
            img = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.DIALOG); img.set_pixel_size(56); b.pack_start(img, False, False, 0)
            b.pack_start(Gtk.Label(label=label), False, False, 0); sz = cls(Gtk.Label(label="…"), "st-sub"); b.pack_start(sz, False, False, 0); self.sizes[key] = sz
            t.add(b); t.set_tooltip_text(prof["src"].get(key) or (("Installs " + ", ".join(prof["apps"]) + " from their official sources") if key == "Apps" else "Chrome, Edge or Brave bookmarks, saved as a file Quicksilver can import")); flow.add(t)
        self.bar = Gtk.ProgressBar(show_text=True); self.bar.set_no_show_all(True); self.status = cls(Gtk.Label(xalign=0, wrap=True, ellipsize=3), "st-sub")
        row = Gtk.Box(spacing=10); self.go = cls(Gtk.Button(label="Copy to this computer"), "st-get"); self.go.connect("clicked", lambda *_: self.copy()); row.pack_start(self.go, False, False, 0)
        self.stop = cls(Gtk.Button(label="Stop"), "st-get", "danger"); self.stop.set_no_show_all(True); self.stop.connect("clicked", lambda *_: setattr(self, "cancel", True)); row.pack_start(self.stop, False, False, 0)
        self.pick.pack_start(row, False, False, 0); self.pick.pack_start(self.bar, False, False, 0); self.pick.pack_start(self.status, False, False, 0)
        self.pick.show_all(); self.stack.set_visible_child_name("pick")
        def sizes():
            for k, p in prof["src"].items():
                fs = plan(p)
                def show(k=k, fs=fs):
                    self.sizes[k].set_text(f"{len(fs)} file{'s' if len(fs) != 1 else ''} \u00b7 {human(sum(s for _, s in fs))}" if fs else "Empty")
                    if not fs: self.sel[k].set_active(False); self.sel[k].set_sensitive(False)
                GLib.idle_add(show)
            if prof["bookmarks"]: GLib.idle_add(lambda: (self.sizes["Bookmarks"].set_text(f"{len(prof['bookmarks'])} browser(s)"), False)[1])
            if prof.get("apps"): GLib.idle_add(lambda: (self.sizes["Apps"].set_text(f"{len(prof['apps'])} app{'s' if len(prof['apps']) != 1 else ''}"), False)[1])
        threading.Thread(target=sizes, daemon=True).start()
    def copy(self):
        keys = [k for k, t in self.sel.items() if t.get_active()]
        if not keys: return self.status.set_text("Pick at least one thing to copy.")
        if os.environ.get("MERCURY_SETUP"):   # setup keeps copies in memory until Mercury is installed
            need = sum(sz for k in keys if k in self.prof["src"] for _, sz in plan(self.prof["src"][k])); free = shutil.disk_usage(os.path.expanduser("~")).free - 1024 ** 3
            if need > free: return self.status.set_text(f"That's {human(need)}, and setup has room for {human(max(free, 0))} before Mercury is installed. Pick less, or bring the rest over later from Settings.")
        prof = self.prof; self.cancel = False; self.go.set_sensitive(False); self.stop.show(); self.bar.show(); self.bar.set_fraction(0)
        def work():
            total_c = total_e = 0; dests = []
            for i, k in enumerate(keys):
                if self.cancel: break
                if k == "Apps":   # each from its real source, through mercury (asks for the password once for system packages)
                    for j, a in enumerate(prof["apps"]):
                        if self.cancel: break
                        GLib.idle_add(lambda a=a, j=j: (self.bar.set_fraction((i + j / len(prof["apps"])) / len(keys)), self.bar.set_text(f"Apps: {j + 1} of {len(prof['apps'])}"), self.status.set_text(f"Installing {a}"), False)[3])
                        r = sh(["mercury", "-c", f"install {a}"]); total_c += r.returncode == 0; total_e += r.returncode != 0
                    continue
                if k == "Bookmarks":
                    out_dir = dest_for("Documents", prof); os.makedirs(out_dir, exist_ok=True)
                    for j, bp in enumerate(prof["bookmarks"]):
                        try:
                            name = f"Bookmarks from {bp.split('/')[-4] if 'User Data' in bp else bp.split('/')[-3]}.html"
                            open(os.path.join(out_dir, name), "w", encoding="utf-8").write(chrome_bookmarks_html(bp)); total_c += 1
                        except (OSError, ValueError): total_e += 1
                    dests.append(out_dir); continue
                dst = dest_for(k, prof); dests.append(dst)
                prog = lambda f, rel, i=i, k=k: GLib.idle_add(lambda: (self.bar.set_fraction((i + f) / len(keys)), self.bar.set_text(f"{k}: {int(f * 100)}%"), self.status.set_text(rel), False)[3])
                c, e = copy_tree(prof["src"][k], dst, prog, lambda: self.cancel, private=(k == "SSH")); total_c += c; total_e += e
            if "Fonts" in keys: sh(["fc-cache", "-f"])
            def fin():
                self.go.set_sensitive(True); self.stop.hide(); self.bar.set_fraction(1); self.bar.set_text("Stopped" if self.cancel else "Done")
                self.status.set_text(f"Copied {total_c} file{'s' if total_c != 1 else ''}" + (f", {total_e} couldn't be read" if total_e else "") + ". Look in the “From " + prof["os"] + "” folders.")
                if dests and not self.cancel and not os.environ.get("MERCURY_SETUP"): launch(["xdg-open", dests[0]])
                return False
            GLib.idle_add(fin)
        threading.Thread(target=work, daemon=True).start()
    def unmount(self):
        for dev in self.mounted: sh(["udisksctl", "unmount", "-b", dev])

def _selftest():
    with tempfile.TemporaryDirectory() as t:
        def mk(p, data=b"x"): os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(data)
        w = f"{t}/win"; os.makedirs(f"{w}/Windows/System32"); mk(f"{w}/Users/Ray/NTUSER.DAT"); mk(f"{w}/Users/Ray/Documents/essay.docx", b"essay"); mk(f"{w}/Users/Ray/Pictures/a.jpg")
        mk(f"{w}/Users/Public/Documents/x.txt"); os.symlink(f"{w}/Users/Ray/Music", f"{w}/Users/Ray/Documents/My Music")
        mk(f"{w}/Users/Ray/AppData/Local/Google/Chrome/User Data/Default/Bookmarks", json.dumps({"roots": {"bookmark_bar": {"name": "Bar", "children": [{"type": "url", "name": "Mercury <3", "url": "https://example.com/?a=1&b=2"}, {"type": "url", "name": "bad", "url": "javascript:alert(1)"}]}}}).encode())
        mk(f"{w}/ProgramData/Microsoft/Windows/Start Menu/Programs/Discord Inc/Discord.lnk"); mk(f"{w}/Users/Ray/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Steam/Steam.lnk")
        os.makedirs(f"{w}/Program Files/Mozilla Firefox"); os.makedirs(f"{w}/Program Files/Paint.NET"); os.makedirs(f"{w}/Program Files/Common Files"); mk(f"{w}/Users/Ray/AppData/Local/Programs/Microsoft VS Code/x")
        p = profiles(w); assert [(x["os"], x["user"]) for x in p] == [("Windows", "Ray")], p
        assert p[0]["apps"] == ["discord", "firefox", "steam", "vscode"], p[0]["apps"]
        assert "Paint.NET" not in p[0]["other_apps"] and "Common Files" not in p[0]["other_apps"], p[0]["other_apps"]
        assert set(p[0]["src"]) == {"Documents", "Pictures"} and len(p[0]["bookmarks"]) == 1
        html = chrome_bookmarks_html(p[0]["bookmarks"][0]); assert "https://example.com/?a=1&amp;b=2" in html and "Mercury &lt;3" in html and "javascript" not in html
        c = f"{t}/cachy"; mk(f"{c}/@/etc/os-release", b'NAME="CachyOS Linux"\n'); mk(f"{c}/@home/ray/.config/user-dirs.dirs", b'XDG_DOCUMENTS_DIR="$HOME/Dokumente"\nXDG_PICTURES_DIR="$HOME/../../etc"\n')
        mk(f"{c}/@home/ray/Dokumente/notes.md"); mk(f"{c}/@home/ray/.ssh/id_ed25519", b"KEY"); mk(f"{c}/@home/ray/Pictures/p.png")
        p = profiles(c); assert [(x["os"], x["user"]) for x in p] == [("CachyOS", "ray")], p
        assert p[0]["src"]["Documents"].endswith("Dokumente") and p[0]["src"]["Pictures"].endswith("@home/ray/Pictures") and "SSH" in p[0]["src"]
        d = f"{t}/deb"; mk(f"{d}/etc/os-release", b'PRETTY_NAME="Debian GNU/Linux 13"\nNAME="Debian GNU/Linux"\n'); mk(f"{d}/home/sam/Music/song.flac")
        assert [(x["os"], x["user"]) for x in profiles(d)] == [("Debian", "sam")]
        m = f"{t}/mac"; os.makedirs(f"{m}/System/Library"); mk(f"{m}/Users/kim/Movies/clip.mov"); mk(f"{m}/Users/Shared/s.txt")
        assert [(x["os"], x["user"], list(x["src"])) for x in profiles(m)] == [("macOS", "kim", ["Videos"])]
        h = f"{t}/homepart"; mk(f"{h}/alex/.bashrc"); mk(f"{h}/alex/Documents/a.txt")
        assert [(x["os"], x["user"]) for x in profiles(h)] == [("Linux", "alex")]
        dst = f"{t}/out"; mk(f"{dst}/essay.docx", b"already here")
        assert copy_tree(f"{w}/Users/Ray/Documents", dst) == (1, 0)
        assert open(f"{dst}/essay.docx", "rb").read() == b"already here" and open(f"{dst}/essay (2).docx", "rb").read() == b"essay"
        assert not os.path.exists(f"{dst}/My Music"), "followed a junction"
        copy_tree(f"{c}/@home/ray/.ssh", f"{t}/ssh", private=True); assert oct(os.stat(f"{t}/ssh/id_ed25519").st_mode & 0o777) == "0o600"
    print("selftest ok")
if __name__ == "__main__":
    if "--selftest" in sys.argv: _selftest()
    else: App(); Gtk.main()
