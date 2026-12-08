"""Finding other systems' files and copying them, with no GUI: the "Bring your stuff over" app and setup (through the root helper) share it.
Sources are only ever read. Copies never overwrite: a taken name gets " (2)".

As root, `python3 -m trident.transfer scan|copy|done` is what setup's helper runs: scan mounts every other drive read-only under
/run/mercury-transfer and lists the people on it; copy takes {"i": profile, "cats": [...]} on stdin and copies into /var/lib/oobe/transfer,
which the installer carries to the new system and first start hands to the new account."""
import json, os, re, shutil, subprocess, sys
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or u == "TB": return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024

CATS = (  # key, label, icon, colour, source names per family, destination
    ("Documents", "Documents", "folder-documents", "#0a84ff", {"win": ["Documents"], "mac": ["Documents"], "linux": ["XDG_DOCUMENTS_DIR", "Documents"]}, "DOCUMENTS"),
    ("Pictures", "Pictures", "folder-pictures", "#ff9f0a", {"win": ["Pictures"], "mac": ["Pictures"], "linux": ["XDG_PICTURES_DIR", "Pictures"]}, "PICTURES"),
    ("Music", "Music", "folder-music", "#ff375f", {"win": ["Music"], "mac": ["Music"], "linux": ["XDG_MUSIC_DIR", "Music"]}, "MUSIC"),
    ("Videos", "Videos", "folder-videos", "#bf5af2", {"win": ["Videos"], "mac": ["Movies"], "linux": ["XDG_VIDEOS_DIR", "Videos"]}, "VIDEOS"),
    ("Desktop", "Desktop", "user-desktop", "#30d158", {"win": ["Desktop"], "mac": ["Desktop"], "linux": ["XDG_DESKTOP_DIR", "Desktop"]}, "DESKTOP"),
    ("Downloads", "Downloads", "folder-download", "#64d2ff", {"win": ["Downloads"], "mac": ["Downloads"], "linux": ["XDG_DOWNLOAD_DIR", "Downloads"]}, "DOWNLOAD"),
    ("Fonts", "Fonts", "preferences-desktop-font", "#ffd60a", {"win": ["AppData/Local/Microsoft/Windows/Fonts"], "mac": ["Library/Fonts"], "linux": [".local/share/fonts", ".fonts"]}, "~/.local/share/fonts"),
    ("SSH", "SSH keys", "dialog-password", "#8e8e93", {"win": [".ssh"], "mac": [".ssh"], "linux": [".ssh"]}, "~/.ssh"),
)
BOOKMARKS = {"win": ["AppData/Local/Google/Chrome/User Data/Default/Bookmarks", "AppData/Local/Microsoft/Edge/User Data/Default/Bookmarks", "AppData/Local/BraveSoftware/Brave-Browser/User Data/Default/Bookmarks"],
             "mac": ["Library/Application Support/Google/Chrome/Default/Bookmarks", "Library/Application Support/BraveSoftware/Brave-Browser/Default/Bookmarks"],
             "linux": [".config/google-chrome/Default/Bookmarks", ".config/chromium/Default/Bookmarks", ".config/BraveSoftware/Brave-Browser/Default/Bookmarks", ".config/microsoft-edge/Default/Bookmarks"]}
# Quicksilver's own profile on each system. A Linux one comes over whole; from Windows or macOS only the extensions
# (with what they stored) and the preferences carry over, which Quicksilver takes in when it next starts.
QUICKSILVER = {"win": "AppData/Local/Quicksilver", "mac": "Library/Application Support/Quicksilver", "linux": ".local/share/quicksilver"}
QUICKSILVER_PARTS = ("extensions.json", "prefs.json", "extensions", "Extensions", "extstore")
def quicksilver_files(prof):
    """[(source, path under the new home)] for the profile's Quicksilver data."""
    fam = prof["family"]; src = os.path.join(prof["home"], QUICKSILVER[fam])
    if os.path.islink(src) or not os.path.isdir(src): return []
    if fam == "linux": return [(src, QUICKSILVER["linux"])] if os.path.isdir(os.path.join(src, "data")) else []
    return [(os.path.join(src, x), f"{QUICKSILVER['linux']}/import/{fam}/{x}") for x in QUICKSILVER_PARTS
            if os.path.lexists(os.path.join(src, x)) and not os.path.islink(os.path.join(src, x))]
def _size_of(path): return sum(s for _, s in plan(path)) if os.path.isdir(path) else os.path.getsize(path)
def _count_of(path): return len(plan(path)) if os.path.isdir(path) else 1
OS_COLOURS = {"Mercury": "#e2361f", "Windows": "#0a84ff", "macOS": "#8e8e93", "Arch": "#1793d1", "CachyOS": "#00aa89", "Debian": "#d70a53", "Ubuntu": "#e95420", "Fedora": "#51a2da", "Linux Mint": "#87cf3e", "Manjaro": "#35bf5c", "EndeavourOS": "#7f3fbf", "openSUSE": "#73ba25", "Pop!_OS": "#48b9c7"}
SKIP_USERS = {"Public", "Default", "Default User", "All Users", "defaultuser0", "WDAGUtilityAccount", "Shared", "Guest", "lost+found"}

# ── detection (pure: works on any mounted tree) ─────────────────────────────
def _os_name(root):
    for rel in ("etc/os-release", "usr/lib/os-release", "@/etc/os-release", "@/usr/lib/os-release", "@root/etc/os-release"):
        try: txt = open(os.path.join(root, rel), errors="replace").read()
        except OSError: continue
        m = re.search(r'^NAME="?([^"\n]+)', txt, re.M); name = m.group(1) if m else "Linux"
        for k in OS_COLOURS:
            if k.lower().split()[0] in name.lower(): return k
        return name.replace(" Linux", "").replace(" GNU/", "").strip() or "Linux"
    return None
def _xdg_dirs(home):
    """A Linux user's own folder names (they may be translated or moved): XDG_*_DIR -> absolute path."""
    out = {}
    try:
        for ln in open(os.path.join(home, ".config/user-dirs.dirs"), errors="replace"):
            m = re.match(r'(XDG_\w+_DIR)="\$HOME/([^"]*)"', ln.strip())
            if m and m.group(2) and ".." not in m.group(2).split("/"): out[m.group(1)] = os.path.join(home, m.group(2))
    except OSError: pass
    return out
def _resolve(home, family, names):
    xdg = _xdg_dirs(home) if family == "linux" else {}
    for n in names:
        p = xdg.get(n) if n.startswith("XDG_") else os.path.join(home, n)
        if p and os.path.isdir(p) and not os.path.islink(p): return p
    return None
# Names apps go by on other systems -> a key in mpm.FRIENDLY (Mercury's catalog of where each app really comes from).
APP_ALIASES = {"mozilla firefox": "firefox", "firefox": "firefox", "google chrome": "google chrome", "chrome": "google chrome", "brave": "brave", "discord": "discord", "spotify": "spotify",
               "steam": "steam", "vlc media player": "vlc", "vlc": "vlc", "gimp": "gimp", "libreoffice": "libreoffice", "obs studio": "obs", "obs": "obs", "epic games launcher": "epic games",
               "heroic": "heroic", "gog galaxy": "gog", "lutris": "lutris", "minecraft launcher": "minecraft", "minecraft": "minecraft", "prism launcher": "minecraft", "roblox player": "roblox",
               "roblox": "roblox", "sober": "roblox", "retroarch": "retroarch", "dolphin": "dolphin emulator", "ppsspp": "ppsspp", "pcsx2": "pcsx2", "thunderbird": "thunderbird",
               "telegram": "telegram", "signal": "signal", "slack": "slack", "zoom": "zoom", "visual studio code": "vscode", "code": "vscode", "obsidian": "obsidian", "blender": "blender",
               "krita": "krita", "kdenlive": "kdenlive", "audacity": "audacity", "inkscape": "inkscape", "handbrake": "handbrake", "bottles": "bottles"}
FLATPAK_IDS = {"org.mozilla.firefox": "firefox", "com.google.Chrome": "google chrome", "com.brave.Browser": "brave", "com.discordapp.Discord": "discord", "com.spotify.Client": "spotify",
               "com.valvesoftware.Steam": "steam", "org.videolan.VLC": "vlc", "org.gimp.GIMP": "gimp", "org.libreoffice.LibreOffice": "libreoffice", "com.obsproject.Studio": "obs",
               "com.heroicgameslauncher.hgl": "heroic", "net.lutris.Lutris": "lutris", "org.prismlauncher.PrismLauncher": "minecraft", "org.vinegarhq.Sober": "roblox"}
APP_TITLES = {"vscode": "VS Code", "obs": "OBS Studio", "gimp": "GIMP", "vlc": "VLC", "epic games": "Epic Games (Heroic)", "gog": "GOG (Heroic)", "roblox": "Roblox",
              "minecraft": "Minecraft (Prism Launcher)", "libreoffice": "LibreOffice", "ppsspp": "PPSSPP", "pcsx2": "PCSX2", "retroarch": "RetroArch", "handbrake": "HandBrake"}
def app_title(k): return APP_TITLES.get(k) or (re.sub(r"(?<=[a-z])(?=[A-Z])", " ", k.rsplit(".", 1)[-1]) if k.count(".") >= 2 else k.title())
def _app_names(root, home, family):
    """What's installed for this person, as display names (Windows, macOS) or Flatpak IDs (Linux)."""
    names = set()
    def lnk(d):
        for dp, dirs, files in os.walk(d, onerror=lambda e: None):
            dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(dp, x))]
            names.update(f[:-4] for f in files if f.lower().endswith((".lnk", ".url")))
    if family == "win":
        lnk(os.path.join(root, "ProgramData/Microsoft/Windows/Start Menu/Programs")); lnk(os.path.join(home, "AppData/Roaming/Microsoft/Windows/Start Menu/Programs"))
        for d in ("Program Files", "Program Files (x86)"): names.update(_ls(os.path.join(root, d)))
        names.update(_ls(os.path.join(home, "AppData/Local/Programs"))); names.update(x for x in _ls(os.path.join(home, "AppData/Local")) if x in ("Discord", "Roblox", "slack"))
    elif family == "mac":
        for d in (os.path.join(root, "Applications"), os.path.join(home, "Applications")): names.update(x[:-4] for x in _ls(d) if x.endswith(".app"))
    else:
        sr = _sysroot(root)
        for d in (os.path.join(sr, "var/lib/flatpak/app"), os.path.join(home, ".local/share/flatpak/app")): names.update("flatpak:" + x for x in _ls(d))
        for d in (os.path.join(sr, "usr/share/applications"), os.path.join(home, ".local/share/applications")): names.update(x[:-8] for x in _ls(d) if x.endswith(".desktop"))
    return names
def _sysroot(root):
    """A btrfs drive mounted whole shows its subvolumes; the system lives in @."""
    return os.path.join(root, "@") if os.path.isdir(os.path.join(root, "@", "usr")) else root
def _follow(sr, p):
    """Resolves a path the way the old system would, without leaving its drive."""
    for _ in range(20):
        real = os.path.join(sr, p.lstrip("/"))
        if not os.path.islink(real): return p
        t = os.readlink(real); p = os.path.normpath(t if t.startswith("/") else os.path.join(os.path.dirname(p), t))
    return p
def _desktop_fields(path):
    out = {}
    try:
        for ln in open(path, errors="replace"):
            if ln.startswith("[") and out: break
            k, _, v = ln.strip().partition("=")
            if k in ("Name", "Exec", "Icon", "NoDisplay") and k not in out: out[k] = v
    except OSError: pass
    return out
def carried_apps(root, home, catalog_keys):
    """Self-contained Linux apps (in /opt/<app> or /usr/lib/<app>) with no catalog source: copied over as they are."""
    sr = _sysroot(root); out = {}
    for d in (os.path.join(sr, "usr/share/applications"), os.path.join(home, ".local/share/applications")):
        for f in _ls(d):
            if not f.endswith(".desktop"): continue
            e = _desktop_fields(os.path.join(d, f)); name = e.get("Name", "").strip()
            if not name or e.get("NoDisplay") == "true" or not e.get("Exec"): continue
            if match_apps([name])[0] or match_apps([f[:-8]])[0]: continue   # Mercury installs those from their real source
            exe = e["Exec"].split()[0].strip('"')
            if not exe.startswith("/"): exe = next((b for b in ("/usr/bin/" + exe, "/usr/local/bin/" + exe) if os.path.lexists(os.path.join(sr, b.lstrip("/")))), "")
            if not exe: continue
            exe = _follow(sr, exe); parts = exe.strip("/").split("/")
            top = "/opt/" + parts[1] if parts[0] == "opt" and len(parts) > 2 else "/usr/lib/" + parts[2] if parts[:2] == ["usr", "lib"] and len(parts) > 3 else None
            if not top or (top.startswith("/usr/lib/") and "/" in os.path.relpath(exe, top)): continue   # /usr/lib/qt6/bin/... is a library, not an app
            src = os.path.join(sr, top.lstrip("/"))
            if not os.path.isdir(src) or os.path.islink(src) or top in out: continue
            icon = e.get("Icon", "")
            ip = next((os.path.join(sr, "usr/share", sub, icon + ext) for sub in ("icons/hicolor/256x256/apps/", "icons/hicolor/512x512/apps/", "icons/hicolor/128x128/apps/", "pixmaps/") for ext in (".png", ".svg") if icon and "/" not in icon and os.path.isfile(os.path.join(sr, "usr/share", sub, icon + ext))), None)
            out[top] = {"name": name, "src": src, "exe": os.path.relpath(exe, top), "icon": ip, "args": " ".join(e["Exec"].split()[1:])}
    return list(out.values())
DE_CONFIG = re.compile(r"(?i)^(plasma|kde|kwin|kscreen|kactivit|ksmserver|kglobal|kded|kcm|kwallet|powerdevil|baloo|akonadi|gtk-|dconf|systemd|autostart|pulse|pipewire|wireplumber|environment\.d|menus|xsettingsd|fontconfig|mimeapps|user-dirs|trolltech|session|xdg-desktop-portal|kdeglobals|kxkb|touchpad|bluedevil|flatpak|trash|recently-used|applications|icons|mime|keyrings|gvfs|tracker|kio|kservice|dolphin|konsole|krunner|plasmashell|discover|cachyos|nvidia|mercury)")
def app_data(home, family):
    """Each app's own settings and sign-ins (not the desktop's): [(path under home)]."""
    if family == "win": rels = ["AppData/Roaming/" + x for x in _ls(os.path.join(home, "AppData/Roaming")) if x not in ("Microsoft",)]
    elif family == "mac": rels = ["Library/Application Support/" + x for x in _ls(os.path.join(home, "Library/Application Support")) if not x.startswith("com.apple")]
    else:
        rels = [".config/" + x for x in _ls(os.path.join(home, ".config")) if not DE_CONFIG.match(x) and os.path.isdir(os.path.join(home, ".config", x))]
        rels += [".var/app/" + x for x in _ls(os.path.join(home, ".var/app"))]
        rels += [".local/share/" + x for x in _ls(os.path.join(home, ".local/share")) if not DE_CONFIG.match(x) and x not in ("Steam", "Trash", "quicksilver") and os.path.isdir(os.path.join(home, ".local/share", x))]
        rels += [x for x in (".mozilla", ".thunderbird", ".minecraft", ".wine") if os.path.isdir(os.path.join(home, x))]
    rels += [x for x in (".claude", ".claude.json", ".gitconfig") if os.path.lexists(os.path.join(home, x)) and not os.path.islink(os.path.join(home, x))]
    return [r for r in rels if not os.path.islink(os.path.join(home, r))]
def match_apps(names):
    """(Mercury catalog keys to install, the other programs found that have no match), each sorted."""
    keys, other = set(), set()
    for n in names:
        if n.startswith("flatpak:"):   # any Flathub app comes back by its own ID
            n = n[8:]; keys.add(FLATPAK_IDS.get(n, n)); continue
        k = FLATPAK_IDS.get(n)
        if not k:
            low = re.sub(r"[^a-z0-9 ]+", " ", n.lower()).strip()
            k = next((v for a, v in sorted(APP_ALIASES.items(), key=lambda x: -len(x[0])) if re.search(rf"(^| ){re.escape(a)}( |$)", low)), None)
        if k: keys.add(k)
        elif not re.search(r"(?i)uninstall|readme|help|manual|website|release notes|microsoft|windows|common files|internet explorer|^desktop$|^\d|\.", n): other.add(n)
    return sorted(keys), sorted(other)[:40]
def profiles(root, label=""):
    """Every user profile on a mounted drive (or folder): [{os, family, user, home, colour, src{cat: path}, bookmarks[]}]."""
    found = []
    def add(osname, family, home):
        user = os.path.basename(home.rstrip("/"))
        if user in SKIP_USERS or user.startswith(".") or not os.path.isdir(home): return
        src = {c[0]: p for c in CATS if (p := _resolve(home, family, c[4][family]))}
        bm = [p for rel in BOOKMARKS[family] if os.path.isfile(p := os.path.join(home, rel))]
        apps, other = match_apps(_app_names(root, home, family))
        carry = carried_apps(root, home, apps) if family == "linux" else []
        other = [o for o in other if o not in {c["name"] for c in carry}]
        data = app_data(home, family)
        qs = quicksilver_files({"family": family, "home": home})
        if src or bm or apps or carry or qs: found.append({"os": osname, "family": family, "user": user, "home": home, "colour": OS_COLOURS.get(osname, "#ffd60a"), "src": src, "bookmarks": bm, "apps": apps, "carry": carry, "appdata": data, "quicksilver": qs, "other_apps": other, "label": label})
    users = os.path.join(root, "Users")
    if os.path.isdir(os.path.join(root, "Windows", "System32")) or (os.path.isdir(users) and any(os.path.exists(os.path.join(users, u, "NTUSER.DAT")) for u in _ls(users))):
        for u in _ls(users): add("Windows", "win", os.path.join(users, u))
    elif os.path.isdir(os.path.join(root, "System", "Library")) or os.path.isdir(os.path.join(root, "Library", "Preferences")):
        for u in _ls(users): add("macOS", "mac", os.path.join(users, u))
    linux = _os_name(root)
    homes = [h for h in ("home", "@home", "@/home") if os.path.isdir(os.path.join(root, h))]
    if not homes and not linux and _looks_like_home_partition(root): homes = [""]   # a separate /home partition
    for h in homes:
        base = os.path.join(root, h)
        for u in _ls(base): add(linux or "Linux", "linux", os.path.join(base, u))
    return found
def _looks_like_home_partition(root):
    return any(os.path.isdir(os.path.join(root, u, ".config")) or os.path.isfile(os.path.join(root, u, ".bashrc")) for u in _ls(root))
def _ls(d):
    try: return sorted(e for e in os.listdir(d) if not os.path.islink(os.path.join(d, e)))
    except OSError: return []

# ── copying ───────────────────────────────────────────────────────────────
def plan(src_dir):
    """Regular files under src_dir (symlinks, sockets and Windows junctions skipped): [(path, size)]."""
    out = []
    for d, dirs, files in os.walk(src_dir, onerror=lambda e: None):
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x)) and x not in ("$RECYCLE.BIN", "System Volume Information", ".Trash-1000", ".cache", "Cache", "Code Cache", "GPUCache", "ShaderCache", "GrShaderCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache", "CachedData", "Crashpad", "logs")]
        for f in files:
            p = os.path.join(d, f)
            try:
                st = os.lstat(p)
                if os.path.isfile(p) and not os.path.islink(p): out.append((p, st.st_size))
            except OSError: pass
    return out
def copy_tree(src_dir, dst_dir, progress=None, cancel=lambda: False, private=False, keep_exec=False, merge=False):
    """Copies file contents and dates (not owners or odd permission bits from NTFS). Never overwrites: a name that's taken gets " (2)".
    Returns (copied, skipped_errors)."""
    files = plan(src_dir); done = errors = 0; total = sum(s for _, s in files) or 1; moved = 0
    for p, size in files:
        if cancel(): break
        rel = os.path.relpath(p, src_dir); dst = os.path.join(dst_dir, rel)
        try:
            os.makedirs(os.path.dirname(dst), mode=0o700 if private else 0o755, exist_ok=True)
            base, ext = os.path.splitext(dst); n = 2
            while os.path.lexists(dst) and not merge: dst = f"{base} ({n}){ext}"; n += 1
            if os.path.lexists(dst) and merge: os.unlink(dst)
            shutil.copyfile(p, dst, follow_symlinks=False)
            st = os.stat(p); os.utime(dst, (st.st_atime, st.st_mtime))
            x = keep_exec and st.st_mode & 0o111
            os.chmod(dst, (0o700 if x else 0o600) if private else (0o755 if x else 0o644)); done += 1
        except OSError: errors += 1
        moved += size
        if progress: progress(moved / total, rel)
    return done, errors
def chrome_bookmarks_html(path):
    """Chromium-family Bookmarks JSON -> the standard bookmarks.html every browser (Quicksilver included) can import."""
    data = json.load(open(path, encoding="utf-8", errors="replace"))
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    def node(n, ind):
        if n.get("type") == "url":
            u = n.get("url", "")
            return f'{ind}<DT><A HREF="{esc(u)}">{esc(n.get("name", u))}</A>\n' if re.match(r"(?i)^(https?|ftp|file):", u) else ""
        kids = "".join(node(c, ind + "    ") for c in n.get("children", []))
        return f"{ind}<DT><H3>{esc(n.get('name', 'Folder'))}</H3>\n{ind}<DL><p>\n{kids}{ind}</DL><p>\n"
    body = "".join(node(r, "    ") for r in data.get("roots", {}).values() if isinstance(r, dict))
    return f"<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<META HTTP-EQUIV=\"Content-Type\" CONTENT=\"text/html; charset=UTF-8\">\n<TITLE>Bookmarks</TITLE>\n<H1>Bookmarks</H1>\n<DL><p>\n{body}</DL><p>\n"
# ── finding drives ─────────────────────────────────────────────────────────
FS_OK = {"ntfs", "ntfs3", "vfat", "exfat", "ext4", "ext3", "ext2", "btrfs", "xfs", "f2fs", "hfsplus", "apfs", "jfs", "reiserfs", "zfs_member"}
def partitions():
    """Partitions that might hold another system: [{path, fstype, label, size, mount}] (this system's own and swap left out)."""
    r = subprocess.run(["lsblk", "-J", "-b", "-o", "PATH,FSTYPE,LABEL,SIZE,MOUNTPOINTS,TYPE,RM,MODEL"], capture_output=True, text=True)
    try: devs = json.loads(r.stdout).get("blockdevices", [])
    except ValueError: return []
    out = []
    def walk(n, model=""):
        mps = [m for m in (n.get("mountpoints") or []) if m]
        fs = (n.get("fstype") or "").lower()
        mine = any(m in ("/", "/boot", "/boot/efi", "/efi", "/home", "/run/live/medium", "/usr", "/var") or m.startswith("/run/live") for m in mps)
        if n.get("type") in ("part", "disk", "crypt", "lvm", "loop") and fs and not mine and fs != "swap" and n.get("size", 0) > 2 * 1024 ** 3:
            out.append({"path": n["path"], "fstype": fs, "label": n.get("label") or "", "size": n.get("size", 0), "mount": mps[0] if mps else None, "model": model or n.get("model") or ""})
        for c in n.get("children") or []: walk(c, model or n.get("model") or "")
    for d in devs: walk(d)
    return out

# ── setup (root) ───────────────────────────────────────────────────────────
RUN = "/run/mercury-transfer"; STAGE = "/var/lib/oobe/transfer"; APPS_FILE = ".mercury-apps.json"
def _dest(cat, prof, root=None):
    root = root or STAGE
    tag = f"From {prof['os']} ({prof['user']})"
    if cat == "Fonts": return os.path.join(root, ".local/share/fonts", tag)
    if cat == "SSH": return os.path.join(root, ".ssh", "from-" + re.sub(r"[^\w.-]+", "-", prof["os"] + "-" + prof["user"]).lower())
    return os.path.join(root, "Documents" if cat == "Bookmarks" else cat, tag)
def unmount_all():
    try: mps = sorted((os.path.join(RUN, d) for d in os.listdir(RUN) if d.isdigit()), reverse=True)
    except OSError: return
    for m in mps: subprocess.run(["umount", "-l", m], capture_output=True); os.path.isdir(m) and not os.listdir(m) and os.rmdir(m)
def scan():
    """Mounts every other drive read-only and lists who is on it: [{i, os, user, where, colour, cats: {cat: [files, bytes]}}]."""
    unmount_all(); os.makedirs(RUN, mode=0o700, exist_ok=True); found = []
    for n, p in enumerate(partitions()):
        mp = p["mount"]
        if not mp:
            mp = os.path.join(RUN, str(n)); os.makedirs(mp, exist_ok=True)
            if subprocess.run(["mount", "-o", "ro,nosuid,nodev,noexec", p["path"], mp], capture_output=True).returncode: os.rmdir(mp); continue
        where = p["label"] or p["model"] or os.path.basename(p["path"])
        found += profiles(mp, f"{where} ({human(p['size'])})")
    out = []
    for i, f in enumerate(found):
        cats = {k: (lambda fs: [len(fs), sum(s for _, s in fs)])(plan(v)) for k, v in f["src"].items()}
        if f["bookmarks"]: cats["Bookmarks"] = [len(f["bookmarks"]), sum(os.path.getsize(b) for b in f["bookmarks"])]
        if f.get("apps") or f.get("carry"): cats["Apps"] = [len(f["apps"]) + len(f.get("carry", [])), sum(s for c in f.get("carry", []) for _, s in plan(c["src"]))]
        if f.get("appdata"): cats["App data"] = (lambda fs: [len(fs), sum(s for _, s in fs)])([x for r in f["appdata"] for x in (plan(os.path.join(f["home"], r)) if os.path.isdir(os.path.join(f["home"], r)) else [(os.path.join(f["home"], r), os.path.getsize(os.path.join(f["home"], r)))])])
        if f.get("quicksilver"): cats["Quicksilver"] = [sum(_count_of(a) for a, _ in f["quicksilver"]), sum(_size_of(a) for a, _ in f["quicksilver"])]
        out.append({"i": i, "os": f["os"], "user": f["user"], "where": f["label"], "colour": f["colour"], "cats": {k: v for k, v in cats.items() if v[0]}, "apps": f.get("apps", []) + [c["name"] for c in f.get("carry", [])], "other_apps": f.get("other_apps", [])})
    json.dump(found, open(os.path.join(RUN, "scan.json"), "w"))
    return out
def copy(req, progress=lambda pct, msg: None):
    """Copies the chosen kinds of files of one scanned person into the staging folder. Returns (copied, unreadable)."""
    found = json.load(open(os.path.join(RUN, "scan.json")))
    i = req.get("i"); cats = req.get("cats") or []
    if not isinstance(i, int) or not 0 <= i < len(found): raise ValueError("Pick someone from the list.")
    prof = found[i]; known = set(prof["src"]) | ({"Bookmarks"} if prof["bookmarks"] else set()) | ({"Apps"} if prof.get("apps") or prof.get("carry") else set()) | ({"App data"} if prof.get("appdata") else set()) | ({"Quicksilver"} if prof.get("quicksilver") else set())
    cats = [c for c in cats if c in known]
    if not cats: raise ValueError("Pick at least one kind of file.")
    need = sum(s for c in cats if c in prof["src"] for _, s in plan(prof["src"][c])) + (sum(s for c in prof.get("carry", []) for _, s in plan(c["src"])) if "Apps" in cats else 0) + (sum(s for r in prof.get("appdata", []) if os.path.isdir(os.path.join(prof["home"], r)) for _, s in plan(os.path.join(prof["home"], r))) if "App data" in cats else 0) + (sum(_size_of(a) for a, _ in prof.get("quicksilver", [])) if "Quicksilver" in cats else 0)
    os.makedirs(STAGE, mode=0o700, exist_ok=True)
    free = shutil.disk_usage(STAGE).free - 1024 ** 3
    if need > free: raise ValueError(f"That's {human(need)}, and setup has room for {human(max(free, 0))} until Mercury is installed. Pick less, or bring the rest over later with Bring your stuff over.")
    total_c = total_e = 0
    for n, c in enumerate(cats):
        if c == "Apps":   # a list, installed from each app's real source on first start (oobe-helper take-transfer, install-apps)
            ap = os.path.join(STAGE, APPS_FILE)
            try: have = json.load(open(ap))
            except (OSError, ValueError): have = []
            with open(ap, "w") as f: json.dump(sorted(set(have) | set(prof["apps"])), f)
            total_c += len(prof["apps"])
            for c in prof.get("carry", []):   # the app's own folder, as it was, launched from the new home
                slug = re.sub(r"[^\w.-]+", "-", os.path.basename(c["src"])).lower(); dst = os.path.join(STAGE, ".local/share/mercury-carried", slug)
                cc, ee = copy_tree(c["src"], dst, lambda f, rel, n=n: progress(int((n + f) / len(cats) * 100), f"{c['name']}: {rel}"), keep_exec=True); total_c += cc; total_e += ee
                icon = "application-x-executable"
                if c.get("icon"):
                    ext = os.path.splitext(c["icon"])[1]
                    try: shutil.copyfile(c["icon"], os.path.join(dst, ".icon" + ext)); icon = f"@HOME@/.local/share/mercury-carried/{slug}/.icon{ext}"
                    except OSError: pass
                os.makedirs(os.path.join(STAGE, ".local/share/applications"), exist_ok=True)
                args = re.sub(r"%[fFuU]", "", c.get("args", "")).strip()
                with open(os.path.join(STAGE, ".local/share/applications", f"mercury-carried-{slug}.desktop"), "w") as f:
                    f.write(f"[Desktop Entry]\nType=Application\nName={c['name']}\nExec=\"@HOME@/.local/share/mercury-carried/{slug}/{c['exe']}\" {args} %U\nIcon={icon}\nX-Mercury-Carried={slug}\nTerminal=false\nCategories=Mercury;\n")
            continue
        if c == "App data":
            for r in prof["appdata"]:
                s = os.path.join(prof["home"], r); d = os.path.join(STAGE, r)
                if os.path.isdir(s): cc, ee = copy_tree(s, d, lambda f, rel, n=n: progress(int((n + f) / len(cats) * 100), f"App data: {rel}"), private=True, merge=True)
                else:
                    try: os.makedirs(os.path.dirname(d), mode=0o700, exist_ok=True); shutil.copyfile(s, d); os.chmod(d, 0o600); cc, ee = 1, 0
                    except OSError: cc, ee = 0, 1
                total_c += cc; total_e += ee
            continue
        if c == "Quicksilver":
            for a, r in prof["quicksilver"]:
                d = os.path.join(STAGE, r)
                if os.path.isdir(a): cc, ee = copy_tree(a, d, lambda f, rel, n=n: progress(int((n + f) / len(cats) * 100), f"Quicksilver: {rel}"), private=True, merge=True)
                else:
                    try: os.makedirs(os.path.dirname(d), mode=0o700, exist_ok=True); shutil.copyfile(a, d); os.chmod(d, 0o600); cc, ee = 1, 0
                    except OSError: cc, ee = 0, 1
                total_c += cc; total_e += ee
            continue
        dst = _dest(c, prof)
        if c == "Bookmarks":
            os.makedirs(dst, exist_ok=True)
            for bp in prof["bookmarks"]:
                try:
                    name = f"Bookmarks from {bp.split('/')[-4] if 'User Data' in bp else bp.split('/')[-3]}.html"
                    open(os.path.join(dst, name), "w", encoding="utf-8").write(chrome_bookmarks_html(bp)); total_c += 1
                except (OSError, ValueError): total_e += 1
            continue
        cc, ee = copy_tree(prof["src"][c], dst, lambda f, rel, n=n, c=c: progress(int((n + f) / len(cats) * 100), f"{c}: {rel}"), private=(c == "SSH")); total_c += cc; total_e += ee
    progress(100, "Done"); return total_c, total_e
if __name__ == "__main__":
    if os.geteuid(): sys.exit("Runs as root, from setup's helper.")
    op = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if op == "scan": print(json.dumps(scan()))
        elif op == "copy": c, e = copy(json.loads(sys.stdin.readline() or "{}"), lambda p, m: print(f"PROGRESS {p} {m}", flush=True)); print(f"COPIED {c} {e}")
        elif op == "done": unmount_all()
        else: sys.exit("scan, copy or done")
    except (ValueError, OSError) as ex: sys.exit(str(ex))
