"""mpm: Mercury's package manager. One front door over real tools, chosen by file format:
   .mrc native (below)   .deb apt/dpkg   .rpm alien then apt   .flatpak* flatpak   .AppImage direct
   .exe/.msi Wine, with one prefix per application   .tar.gz/.zip extracted to ~/Applications"""
import configparser, glob, hashlib, json, os, re, shlex, shutil, subprocess, sys, time, urllib.parse, urllib.request, zipfile
from .errors import MercuryError, NotFound, Ambiguous, Cancelled, CommandFailed
from . import paths as PATHS
FLATHUB = "https://dl.flathub.org/repo/flathub.flatpakrepo"
STEAM_DEB = "https://cdn.fastly.steamstatic.com/client/installer/steam.deb"
FRIENDLY = {"firefox": ("apt", "firefox-esr"), "chromium": ("apt", "chromium"), "chrome": ("apt", "chromium"), "vlc": ("apt", "vlc"), "gimp": ("apt", "gimp"), "libreoffice": ("apt", "libreoffice"), "wine": ("apt", "wine"),
            "sober": ("flatpak", "org.vinegarhq.Sober"), "roblox": ("flatpak", "org.vinegarhq.Sober"), "roblox studio": ("flatpak", "org.vinegarhq.Vinegar"), "vinegar": ("flatpak", "org.vinegarhq.Vinegar"), "steam": ("url-deb", STEAM_DEB), "flatpak": ("apt", "flatpak"), "discord": ("flatpak", "com.discordapp.Discord"), "spotify": ("flatpak", "com.spotify.Client"), "obs": ("apt", "obs-studio"),
            # games and launchers (Flathub IDs)
            "heroic": ("flatpak", "com.heroicgameslauncher.hgl"), "epic games": ("flatpak", "com.heroicgameslauncher.hgl"), "gog": ("flatpak", "com.heroicgameslauncher.hgl"),
            "lutris": ("flatpak", "net.lutris.Lutris"), "epic games launcher": ("flatpak", "com.heroicgameslauncher.hgl"), "bottles": ("flatpak", "com.usebottles.bottles"), "protonup": ("flatpak", "net.davidotek.pupgui2"), "protonup-qt": ("flatpak", "net.davidotek.pupgui2"),
            "minecraft": ("flatpak", "org.prismlauncher.PrismLauncher"), "prism launcher": ("flatpak", "org.prismlauncher.PrismLauncher"), "retroarch": ("flatpak", "org.libretro.RetroArch"),
            "dolphin emulator": ("flatpak", "org.DolphinEmu.dolphin-emu"), "ppsspp": ("flatpak", "org.ppsspp.PPSSPP"), "pcsx2": ("flatpak", "net.pcsx2.PCSX2"),
            "gamemode": ("apt", "gamemode"), "mangohud": ("apt", "mangohud"),
            # everyday apps
            "google chrome": ("flatpak", "com.google.Chrome"), "brave": ("flatpak", "com.brave.Browser"), "thunderbird": ("apt", "thunderbird"), "telegram": ("flatpak", "org.telegram.desktop"),
            "signal": ("flatpak", "org.signal.Signal"), "slack": ("flatpak", "com.slack.Slack"), "zoom": ("flatpak", "us.zoom.Zoom"), "vscode": ("flatpak", "com.visualstudio.code"),
            "visual studio code": ("flatpak", "com.visualstudio.code"), "obsidian": ("flatpak", "md.obsidian.Obsidian"), "blender": ("flatpak", "org.blender.Blender"), "krita": ("flatpak", "org.kde.krita"),
            "kdenlive": ("flatpak", "org.kde.kdenlive"), "audacity": ("flatpak", "org.audacityteam.Audacity"), "inkscape": ("flatpak", "org.inkscape.Inkscape"), "handbrake": ("flatpak", "fr.handbrake.ghb")}
FORMATS = (".app", ".mrc", ".deb", ".rpm", ".flatpakref", ".flatpakrepo", ".flatpak", ".appimage", ".exe", ".msi", ".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".zip", ".dmg")
DB = lambda: os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "mercury/apps.json")
def _db():
    try:
        with open(DB()) as f: return json.load(f)
    except (OSError, ValueError): return {}
def _save(d):
    os.makedirs(os.path.dirname(DB()), exist_ok=True)
    with open(DB(), "w") as f: json.dump(d, f, indent=1)
def _record(name, kind, **kw): d = _db(); d[name.lower()] = dict(name=name, kind=kind, installed=int(time.time()), **kw); _save(d)
def fmt_of(p):
    low = p.lower().split("?")[0]
    return next((f for f in FORMATS if low.endswith(f)), None)
def download(m, url):
    dest_dir = os.path.expanduser("~/Downloads"); os.makedirs(dest_dir, exist_ok=True)
    name = os.path.basename(urllib.parse.urlparse(url).path) or "download"; dest = os.path.join(dest_dir, name)
    m.say(f"Downloading {url}"); m.sh(["curl", "-fL", "--retry", "3", "--progress-bar", "-o", dest, url]); m.say(f"Saved to {dest}"); return dest
def _apt(m, *args): m.priv.require("limitless") if False else None; return m.sh(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-y", *args], root=True)
def _can_root(m):
    if m.priv.effective() != "normal": return
    m.priv.begin_one_shot()
def ensure_i386(m):
    if "i386" not in subprocess.run(["dpkg", "--print-foreign-architectures"], capture_output=True, text=True).stdout:
        m.say("Adding 32-bit support, which this package needs."); m.sh("dpkg --add-architecture i386 && apt-get update -qq", root=True)
def install_deb(m, path):
    path = os.path.abspath(path)
    f = lambda k: subprocess.run(["dpkg-deb", "-f", path, k], capture_output=True, text=True).stdout.strip()
    pkg, arch, ver = f("Package"), f("Architecture"), f("Version")
    if not pkg: raise CommandFailed(f"{os.path.basename(path)} isn't a valid app package.")
    native = subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True).stdout.strip()
    if arch not in (native, "all", "i386"): raise CommandFailed(f"This package is for {arch}, and this computer is {native}.")
    m.say(f"Installing {pkg} {ver} ({arch}). Dependencies are resolved by apt, and the package's own scripts run."); _can_root(m)
    deps = f("Depends") + f("Pre-Depends")
    if arch == "i386" or ":i386" in deps or pkg.startswith("steam"): ensure_i386(m)
    m.sh(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-y", "--allow-downgrades", "install", path], root=True)
    st = subprocess.run(["dpkg-query", "-W", "-f=${db:Status-Status}", pkg], capture_output=True, text=True).stdout.strip()
    if st != "installed": raise CommandFailed(f"{pkg} didn't finish installing (state: {st or 'not installed'}).")
    if pkg in ("steam-launcher", "steam", "steam-installer"): steam_ready(m)
    _record(pkg, "deb", package=pkg, version=ver); m.say(f"Installed {pkg} {ver}."); return pkg
def steam_ready(m):
    """Installs what Valve's launcher would otherwise stop and ask for on its first start (the
    "Press return to update the list of available packages" prompt): its 32- and 64-bit runtime libraries,
    from Valve's own repository that the Steam package just added."""
    m.say("Getting Steam's runtime libraries now, so Steam starts without asking anything.")
    m.sh(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "update", "-q"], root=True, quiet=True)
    m.sh(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-y", "-q", "install", "steam-libs-amd64:amd64", "steam-libs-i386:i386"], root=True)
def install_rpm(m, path):
    if not shutil.which("alien"): raise CommandFailed("RPM support needs alien, which isn't installed.")
    d = os.path.dirname(os.path.abspath(path)); _can_root(m); m.say("Converting the RPM package. RPM dependency names don't always match, so check the app runs.")
    tmp = subprocess.run(["mktemp", "-d"], capture_output=True, text=True).stdout.strip()
    m.sh(f"cd {shlex.quote(tmp)} && fakeroot alien --to-deb --scripts {shlex.quote(os.path.abspath(path))}", quiet=True)
    debs = glob.glob(tmp + "/*.deb")
    if not debs: raise CommandFailed("alien couldn't convert this package.")
    return install_deb(m, debs[0])
def _user_remote(m, name, url): m.sh(["flatpak", "remote-add", "--user", "--if-not-exists", name, url], quiet=True)
# Apps whose makers ship them only as Microsoft Store or Mac App Store apps, which nothing outside Windows or macOS can open:
# the maker's own web version, and the person is told that's what they got. (window name, address, why)
WEB = {"netflix": ("Netflix", "https://www.netflix.com", "Netflix's Windows app is a Microsoft Store app"),
       "disney+": ("Disney+", "https://www.disneyplus.com", "Disney+'s Windows app is a Microsoft Store app"), "disney plus": ("Disney+", "https://www.disneyplus.com", "Disney+'s Windows app is a Microsoft Store app"),
       "apple music": ("Apple Music", "https://music.apple.com", "Apple Music's Windows app is a Microsoft Store app"),
       "audible": ("Audible", "https://www.audible.com/library", "Audible no longer makes a desktop app"),
       "goodnotes": ("Goodnotes", "https://web.goodnotes.com", "Goodnotes' Windows app is a Microsoft Store app")}
DRM = {"Netflix", "Disney+", "Apple Music", "Audible"}
# The real desktop app. Linux versions where the maker has one; otherwise the Windows installer, which sets itself up like any .exe (mercury-windows-app).
VENDOR_PAGE = {"fl studio": "https://www.image-line.com/fl-studio-download/", "ableton": "https://www.ableton.com/en/trial/", "ableton live": "https://www.ableton.com/en/trial/",
               "clip studio paint": "https://www.clipstudio.net/en/", "affinity photo": "https://affinity.serif.com/", "affinity": "https://affinity.serif.com/",
               "winrar": "https://www.rarlab.com/download.htm", "davinci resolve": "https://www.blackmagicdesign.com/products/davinciresolve", "1password": "https://1password.com/downloads/linux",
               "battle.net": "https://download.battle.net/", "blizzard": "https://download.battle.net/", "ea app": "https://www.ea.com/ea-app", "backblaze": "https://www.backblaze.com/",
               "word": "https://www.office.com", "excel": "https://www.office.com", "powerpoint": "https://www.office.com", "onenote": "https://www.office.com", "microsoft office": "https://www.office.com", "office": "https://www.office.com",
               "notion": "https://www.notion.so/desktop", "evernote": "https://evernote.com/download", "grammarly": "https://www.grammarly.com/desktop", "kindle": "https://www.amazon.com/kindle-dbs/fd/kcp",
               "itunes": "https://www.apple.com/itunes/", "capcut": "https://www.capcut.com/"}
def install_web(m, key):
    name, url, why = WEB[key]
    if name in DRM:   # Quicksilver's engine has no Widevine; Firefox downloads Google's on first use
        if not shutil.which("firefox-esr") and not shutil.which("firefox"): install_named_apt(m, "firefox-esr")
        exec_ = f"{'firefox-esr' if shutil.which('firefox-esr') else 'firefox'} --new-window {url}"
    else: exec_ = f"quicksilver --app {shlex.quote(name)} {url}"
    desktop(name, exec_, "web-" + re.sub(r"\W+", "-", name.lower()), "applications-internet"); _record(name, "web", url=url)
    m.say(f"{name} is in your apps as its web version: {why}, and Store apps only open on Windows."); return name
def install_vendor(m, key):
    url = VENDOR_PAGE[key]; subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    m.say("Opened the official download page for the real app. Open what you download and it installs like on Windows."
          + (" Microsoft 365's installer often fails outside Windows; Office 2016 to 2021 installers work better." if key in ("word", "excel", "powerpoint", "onenote", "office", "microsoft office") else "")); return key
def install_flatpak_id(m, appid):
    _user_remote(m, "flathub", FLATHUB); m.say(f"Installing {appid} from Flathub.")
    m.sh(["flatpak", "install", "--user", "-y", "--noninteractive", "flathub", appid]); _record(appid, "flatpak", appid=appid)
    if appid == "org.vinegarhq.Sober": _roblox_entry()
    return appid
def _roblox_entry():
    d = os.path.expanduser("~/.local/share/applications"); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "org.vinegarhq.Sober.desktop"), "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Roblox\nComment=Play Roblox\nExec=flatpak run org.vinegarhq.Sober %u\n"
                "Icon=org.vinegarhq.Sober\nCategories=Game;\nMimeType=x-scheme-handler/roblox-player;x-scheme-handler/roblox;\nStartupWMClass=org.vinegarhq.Sober\n")
def install_flatpak_file(m, path, fmt):
    if fmt == ".flatpakrepo":
        n = re.sub(r"\W+", "-", os.path.basename(path).rsplit(".", 1)[0]).lower()
        m.sh(["flatpak", "remote-add", "--user", "--if-not-exists", n, os.path.abspath(path)]); m.say(f"Added repository {n}."); return n
    flag = "--from" if fmt == ".flatpakref" else "--bundle"
    m.sh(["flatpak", "install", "--user", "-y", "--noninteractive", flag, os.path.abspath(path)]); _record(os.path.basename(path), "flatpak-file"); m.say("Installed."); return path
def install_appimage(m, path):
    d = os.path.expanduser("~/Applications"); os.makedirs(d, exist_ok=True); dest = os.path.join(d, os.path.basename(path))
    if os.path.abspath(path) != dest: shutil.copy2(path, dest)
    os.chmod(dest, 0o755); n = re.sub(r"[-_.]?(x86_64|amd64|\d[\d.]*).*$", "", os.path.basename(dest).rsplit(".", 1)[0], flags=re.I) or "App"
    desktop(n, f"{shlex.quote(dest)}", "appimage-" + n.lower()); _record(n, "appimage", path=dest); m.say(f"{n} is ready, and it's in your apps."); return n
def desktop(name, exec_, fileid, icon="application-x-executable", extra=""):
    d = os.path.expanduser("~/.local/share/applications"); os.makedirs(d, exist_ok=True); p = os.path.join(d, f"mercury-{fileid}.desktop")
    with open(p, "w") as f: f.write(f"[Desktop Entry]\nType=Application\nName={name}\nExec={exec_}\nIcon={icon}\nTerminal=false\nCategories=Mercury;\n{extra}")
    subprocess.run(["update-desktop-database", d], capture_output=True); return p
def install_windows(m, path, fmt):
    if not shutil.which("wine"): raise CommandFailed("Windows app support isn't installed.", "install wine")
    p = os.path.abspath(path); n = re.sub(r"[^A-Za-z0-9._-]", "-", os.path.basename(p).rsplit(".", 1)[0]); prefix = os.path.expanduser(f"~/.local/share/mercury/windows/{n}")
    if fmt == ".exe" and not p.startswith(os.path.expanduser("~") + os.sep):
        # Opened from a USB stick or another drive: keep a copy, so the app still starts once that drive is gone.
        d = os.path.join(prefix, "app"); os.makedirs(d, exist_ok=True); dst = os.path.join(d, os.path.basename(p)); shutil.copy2(p, dst); p = dst
    m.say(f"Opening {os.path.basename(p)}. Most Windows programs work; some with anti-cheat or special drivers don't.")
    # An installer's own programs get Start menu entries from Wine itself; only a standalone program gets a launcher.
    setup = fmt != ".exe" or re.search(r"setup|install|installer|_x64|-x64", os.path.basename(p), re.I)
    r = subprocess.run(["mercury-windows-app", p]); desktop(n, f"mercury-windows-app {shlex.quote(p)}", "windows-" + n.lower(), "application-x-ms-dos-executable") if not setup else None
    _record(n, "wine", prefix=prefix, source=p); m.say(f"{n} finished setting up." if r.returncode == 0 else f"{n} stopped with code {r.returncode}."); return n
def _mac_archs(binary):
    """CPU types a Mach-O program is built for: {"x86_64", "arm64", ...}."""
    import struct
    names = {0x01000007: "x86_64", 0x0100000C: "arm64", 7: "i386"}
    try:
        with open(binary, "rb") as f: head = f.read(4096)
        magic = struct.unpack(">I", head[:4])[0]
        if magic in (0xCAFEBABE, 0xCAFEBABF):   # universal: a list of slices
            n = struct.unpack(">I", head[4:8])[0]; step = 20 if magic == 0xCAFEBABE else 32
            return {names.get(struct.unpack(">I", head[8 + i * step:12 + i * step])[0], "other") for i in range(min(n, 20))}
        if magic in (0xCFFAEDFE, 0xCEFAEDFE): return {names.get(struct.unpack("<I", head[4:8])[0], "other")}
    except (OSError, struct.error): pass
    return set()
def install_mac(m, path, fmt):
    import plistlib, tempfile
    if not shutil.which("darling"): raise CommandFailed("Mac app support isn't installed on this computer.")
    tmp = None; p = os.path.abspath(path)
    if fmt == ".dmg":
        tmp = tempfile.mkdtemp(prefix="mercury-dmg-"); m.say(f"Opening {os.path.basename(p)}.")
        m.sh(["7z", "x", "-y", f"-o{tmp}", p], quiet=True, check=False)
        apps = sorted((os.path.join(d, x) for d, ds, _ in os.walk(tmp) for x in ds if x.endswith(".app") and ".app/" not in os.path.join(d, x)[len(tmp):] + "/"), key=len)
        if not apps: shutil.rmtree(tmp, ignore_errors=True); raise CommandFailed("There's no Mac app inside that disk image.")
        p = apps[0]
    try: info = plistlib.load(open(os.path.join(p, "Contents/Info.plist"), "rb"))
    except (OSError, ValueError, plistlib.InvalidFileException): info = {}
    name = info.get("CFBundleDisplayName") or info.get("CFBundleName") or os.path.basename(p)[:-4]; exe = info.get("CFBundleExecutable") or os.path.basename(p)[:-4]
    archs = _mac_archs(os.path.join(p, "Contents/MacOS", exe))
    if archs and "x86_64" not in archs:
        tmp and shutil.rmtree(tmp, ignore_errors=True); raise CommandFailed(f"{name} is built only for Apple's own chips, so it can't run on this PC's processor.")
    dest = os.path.expanduser(f"~/.darling/Applications/{os.path.basename(p)}")
    os.makedirs(os.path.dirname(dest), exist_ok=True); shutil.rmtree(dest, ignore_errors=True); shutil.copytree(p, dest, symlinks=True)
    tmp and shutil.rmtree(tmp, ignore_errors=True)
    slug = re.sub(r"\W+", "-", name.lower()).strip("-")
    desktop(name, f"darling {shlex.quote('/Applications/' + os.path.basename(p) + '/Contents/MacOS/' + exe)}", "mac-" + slug, "application-x-apple-diskimage")
    _record(name, "mac", path=dest)
    m.say(f"{name} is in your apps. Mac apps run through Darling: command-line tools and simple apps work, and many big apps with windows don't open yet."); return name
def install_archive(m, path, fmt):
    n = re.sub(fr"{re.escape(fmt)}$", "", os.path.basename(path), flags=re.I); d = os.path.expanduser(f"~/Applications/{n}"); os.makedirs(d, exist_ok=True)
    m.sh(["unzip", "-q", "-o", path, "-d", d] if fmt == ".zip" else ["7z", "x", "-y", f"-o{d}", path] if fmt == ".dmg" else ["bsdtar", "-xf", path, "-C", d], quiet=fmt == ".dmg"); _record(n, "archive", path=d)
    if fmt == ".dmg" and glob.glob(d + "/**/*.app/Contents/MacOS", recursive=True):
        m.say(f"Opened the disk image into {d}. The app inside is built only for macOS, so it can't start here; its files, fonts, documents and anything cross-platform are there to use."); return n
    ex = [p for p in glob.glob(d + "/**/*", recursive=True) if os.path.isfile(p) and os.access(p, os.X_OK) and not p.endswith((".so", ".sh~"))]
    named = [p for p in ex if os.path.basename(p).lower().startswith(n.split("-")[0].lower())] or ex
    if named: desktop(n, shlex.quote(named[0]), "archive-" + n.lower())
    m.say(f"Extracted to {d}." + (f" Added {os.path.basename(named[0])} to your apps." if named else " No program was found to add to your apps.")); return n
# ---------------------------------------------------------------- native .mrc
def _content_digest(names, read):
    h = hashlib.sha256()
    for n in sorted(names):
        if n == "signature": continue
        h.update(n.encode() + b"\0"); h.update(hashlib.sha256(read(n)).digest())
    return h.digest()
REQUIRED = ("id", "name", "version", "entry", "permissions", "publisher_key")
PERMISSIONS = {"network", "home", "documents", "downloads", "display", "audio", "gpu", "devices"}
def read_mrc(path):
    """Opens and checks an .mrc. Returns (manifest, signer_key). Raises if the signature, or any file, doesn't verify."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    import base64
    try: z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError): raise MercuryError("That isn't a valid .mrc file.")
    with z:
        ns = z.namelist()
        if "manifest.json" not in ns or "signature" not in ns: raise MercuryError("This .mrc has no manifest or signature, so Mercury won't install it.")
        if any(n.startswith("/") or ".." in n.split("/") for n in ns): raise MercuryError("This .mrc tries to write outside its own folder, so Mercury won't install it.")
        man = json.loads(z.read("manifest.json")); miss = [k for k in REQUIRED if k not in man]
        if miss: raise MercuryError(f"This .mrc's manifest is missing: {', '.join(miss)}.")
        if not re.match(r"^[A-Za-z0-9._-]+$", man["id"]): raise MercuryError("This .mrc has an invalid application ID.")
        bad = set(man["permissions"]) - PERMISSIONS
        if bad: raise MercuryError(f"This .mrc asks for unknown permissions: {', '.join(sorted(bad))}.")
        try: Ed25519PublicKey.from_public_bytes(base64.b64decode(man["publisher_key"])).verify(z.read("signature"), _content_digest(ns, z.read))
        except (InvalidSignature, ValueError): raise MercuryError("This .mrc's signature doesn't match its contents. It may have been changed, so Mercury won't install it.", None, "M430")
    return man, man["publisher_key"]
def _trusted(): 
    out = set()
    for p in ("/etc/mercury/trusted-publishers", os.path.expanduser("~/.config/mercury/trusted-publishers")):
        try: out |= {l.strip() for l in open(p) if l.strip()}
        except OSError: pass
    return out
def install_mrc(m, path):
    man, key = read_mrc(path); fp = hashlib.sha256(key.encode()).hexdigest()[:16]
    m.say(f"{man['name']} {man['version']}\n  Publisher key: {fp}\n  Wants access to: {', '.join(man['permissions']) or 'nothing beyond its own folder'}")
    if key not in _trusted():
        if not m.confirm("You haven't installed anything from this publisher before. Trust it and install?", force=True): raise Cancelled()
        p = os.path.expanduser("~/.config/mercury/trusted-publishers"); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "a").write(key + "\n")
    missing = [d for d in man.get("dependencies", []) if not shutil.which(d) and subprocess.run(["dpkg-query", "-W", d], capture_output=True).returncode]
    if missing:
        m.say(f"Installing what it needs: {', '.join(missing)}"); _can_root(m); _apt(m, "install", *missing)
    d = os.path.expanduser(f"~/.local/share/mercury/apps/{man['id']}"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    with zipfile.ZipFile(path) as z: z.extractall(d)
    if man.get("install"): subprocess.run(sandbox_argv(d, man, ["sh", "-c", man["install"]]), cwd=d)
    desktop(man["name"], f"mercury run-app {man['id']}", "mrc-" + man["id"], icon=os.path.join(d, man.get("icon", "icon.png")))
    _record(man["name"], "mrc", id=man["id"], path=d, version=man["version"]); m.say(f"Installed {man['name']}."); return man["name"]
def sandbox_argv(d, man, argv):
    """Runs an .mrc under bubblewrap with only the access its manifest declared."""
    home = os.path.expanduser("~"); perms = set(man["permissions"]); a = ["bwrap", "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin",
         "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", home, "--bind", d, d, "--chdir", d, "--unshare-all", "--die-with-parent", "--new-session"]
    if "network" in perms: a += ["--share-net"]
    if "home" in perms: a += ["--bind", home, home]
    for p, folder in (("documents", "Documents"), ("downloads", "Downloads")):
        if p in perms and os.path.isdir(os.path.join(home, folder)): a += ["--bind", os.path.join(home, folder), os.path.join(home, folder)]
    if "display" in perms and os.path.isdir("/tmp/.X11-unix"): a += ["--ro-bind", "/tmp/.X11-unix", "/tmp/.X11-unix"]
    xa = os.environ.get("XAUTHORITY")
    if "display" in perms and xa and os.path.exists(xa): a += ["--ro-bind", xa, xa]
    rt = os.environ.get("XDG_RUNTIME_DIR")
    if "audio" in perms and rt and os.path.isdir(rt + "/pulse"): a += ["--ro-bind", rt + "/pulse", rt + "/pulse"]
    if "gpu" in perms and os.path.isdir("/dev/dri"): a += ["--dev-bind", "/dev/dri", "/dev/dri"]
    return a + argv
def _entry_argv(d, man):
    e = os.path.join(d, man["entry"])
    if e.endswith(".metal"): return [sys.executable, "-m", "mercury.metal", e]   # Mercury Metal, the preferred language for apps
    if e.endswith((".html", ".htm")): return ["quicksilver", "--app", man.get("name", "App"), "file://" + e]   # a web app
    return [sys.executable, "-m", "mercury.shell", "--run", e] if e.endswith((".mer", ".mbc")) else [e]
def run_app_id(m, appid):
    d = os.path.expanduser(f"~/.local/share/mercury/apps/{appid}"); p = os.path.join(d, "manifest.json")
    if not os.path.exists(p): raise NotFound(f"{appid} isn't installed.")
    man = json.load(open(p)); return subprocess.call(sandbox_argv(d, man, _entry_argv(d, man)))
def run_mrc(m, path):
    man, _ = read_mrc(path); install_mrc(m, path); return run_app_id(m, man["id"])
def build_mrc(m, a):
    from . import keys
    d = PATHS.resolve(a or ".", os.getcwd()); mp = os.path.join(d, "manifest.json")
    if not os.path.exists(mp): raise MercuryError(f"{d} has no manifest.json.", "create project Hello")
    man = json.load(open(mp)); ks = keys._ready(m); kid = man.get("signing_key") or next((k["id"] for k in ks.list() if k["type"] == "application" and k["state"] == "active"), None) or ks.generate("application", man["name"])["id"]
    man["publisher_key"] = ks.get(kid)["public"]; man.pop("signing_key", None); man.setdefault("permissions", [])
    out = os.path.join(os.path.dirname(d.rstrip("/")), f"{man['id']}-{man['version']}.mrc"); files = {"manifest.json": json.dumps(man, indent=2).encode()}
    for dp, _, fs in os.walk(d):
        for f in fs:
            rel = os.path.relpath(os.path.join(dp, f), d)
            if rel != "manifest.json": files[rel] = open(os.path.join(dp, f), "rb").read()
    sig = ks.sign(kid, _content_digest(list(files), files.__getitem__))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items(): z.writestr(n, b)
        z.writestr("signature", sig)
    m.say(f"Built and signed {out} with {kid}."); return 0
# ---------------------------------------------------------------- front door
def install(m, a):
    a = a.strip()
    if not a: raise MercuryError("What should I install?", "install Firefox")
    a = re.sub(r"^(?:the\s+)", "", a, flags=re.I)
    if os.path.exists("/usr/lib/mercury/edu-lock") and subprocess.run(["/usr/lib/mercury/edu-lock", "check", a.lower(), *(FRIENDLY[a.lower()][1:] if a.lower() in FRIENDLY else ())], capture_output=True).returncode:
        raise MercuryError("Education editions of Mercury can't install games or Steam.")
    if re.match(r"^https?://", a):
        f = fmt_of(a)
        if not f: raise MercuryError("I can't tell what kind of package that link is.")
        if f == ".flatpakrepo": return install_flatpak_file(m, download(m, a), f)
        return install_file(m, download(m, a))
    f = fmt_of(a)
    if f:
        return install_file(m, PATHS.resolve(a, os.getcwd()))
    low = a.lower()
    if low in WEB and low not in FRIENDLY: return install_web(m, low)
    if low in VENDOR_PAGE and low not in FRIENDLY: return install_vendor(m, low)
    if low in FRIENDLY:
        k, v = FRIENDLY[low]
        if k == "apt": return install_named_apt(m, v)
        if k == "flatpak": return install_flatpak_id(m, v)
        if k == "url-deb": return install_deb(m, download(m, v))
    if re.match(r"^[A-Za-z0-9-]+\.[A-Za-z0-9-]+\.[A-Za-z0-9._-]+$", a): return install_flatpak_id(m, a)
    r = subprocess.run(["apt-cache", "show", "--no-all-versions", low], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip(): return install_named_apt(m, low)
    fp = subprocess.run(["flatpak", "search", "--columns=application,name", a], capture_output=True, text=True).stdout.strip().splitlines() if shutil.which("flatpak") else []
    hits = [l.split("\t") for l in fp if l.strip() and "No matches" not in l]
    if len(hits) == 1: return install_flatpak_id(m, hits[0][0])
    if len(hits) > 1: raise Ambiguous(f"Several apps match \"{a}\". Which one?", [f"install {h[0]}   ({h[1] if len(h) > 1 else ''})" for h in hits[:8]])
    raise NotFound(f"I couldn't find an app called \"{a}\".", "open application store")
def install_named_apt(m, pkg):
    _can_root(m); m.say(f"Installing {pkg}."); _apt(m, "install", pkg); _record(pkg, "deb", package=pkg); m.say(f"Installed {pkg}."); return pkg
def install_file(m, p):
    f = fmt_of(p)
    if f is None: raise MercuryError(f"Mercury doesn't know how to install {os.path.basename(p)}.")
    if f == ".mrc": return install_mrc(m, p)
    if f == ".deb": return install_deb(m, p)
    if f == ".rpm": return install_rpm(m, p)
    if f in (".flatpak", ".flatpakref", ".flatpakrepo"): return install_flatpak_file(m, p, f)
    if f == ".appimage": return install_appimage(m, p)
    if f in (".dmg", ".app"): return install_mac(m, p, f)
    if f in (".exe", ".msi"): return install_windows(m, p, f)
    return install_archive(m, p, f)
def uninstall(m, a):
    a = a.strip(); low = a.lower()
    if not a: raise MercuryError("What should I remove?", "uninstall Firefox")
    db = _db(); e = db.get(low)
    if low in FRIENDLY and not e and FRIENDLY[low][0] == "apt": e = dict(kind="deb", package=FRIENDLY[low][1])
    if low in FRIENDLY and not e and FRIENDLY[low][0] == "flatpak": e = dict(kind="flatpak", appid=FRIENDLY[low][1])
    if not e:
        if subprocess.run(["dpkg-query", "-W", low], capture_output=True).returncode == 0: e = dict(kind="deb", package=low)
        elif shutil.which("flatpak") and low in subprocess.run(["flatpak", "list", "--app", "--columns=application"], capture_output=True, text=True).stdout.lower(): e = dict(kind="flatpak", appid=a)
    if not e: raise NotFound(f"{a} doesn't appear to be installed.", "show applications")
    k = e["kind"]
    if k == "deb":
        if e["package"].startswith(("linux-image", "hermes", "mercury", "trident")): raise MercuryError(f"{e['package']} is part of Mercury itself and can't be removed this way.")
        _can_root(m); _apt(m, "remove", e["package"])
    elif k == "flatpak":
        m.sh(["flatpak", "uninstall", "--user", "-y", e["appid"]])
        if e["appid"] == "org.vinegarhq.Sober":
            try: os.remove(os.path.expanduser("~/.local/share/applications/org.vinegarhq.Sober.desktop"))
            except FileNotFoundError: pass
    elif k in ("appimage",):
        os.unlink(e["path"]); [os.unlink(p) for p in glob.glob(os.path.expanduser(f"~/.local/share/applications/mercury-appimage-{low}.desktop"))]
    elif k in ("archive", "mrc"):
        shutil.rmtree(e["path"], ignore_errors=True); [os.unlink(p) for p in glob.glob(os.path.expanduser(f"~/.local/share/applications/mercury-*{low}*.desktop"))]
    elif k == "mac":
        shutil.rmtree(e["path"], ignore_errors=True); [os.unlink(p) for p in glob.glob(os.path.expanduser(f"~/.local/share/applications/mercury-mac-*{low}*.desktop"))]
    elif k == "web":
        [os.unlink(p) for p in glob.glob(os.path.expanduser(f"~/.local/share/applications/mercury-web-{re.sub(r'[^a-z0-9]+', '-', low)}.desktop"))]
    elif k == "wine":
        subprocess.run(["mercury-windows-app", "--remove", os.path.basename(e["prefix"].rstrip("/"))], capture_output=True); shutil.rmtree(e["prefix"], ignore_errors=True)
        [os.unlink(p) for p in glob.glob(os.path.expanduser(f"~/.local/share/applications/mercury-w*-{low}.desktop"))]
    db.pop(low, None); _save(db); m.say(f"Removed {a}.")
def update_one(m, a):
    if not a: raise MercuryError("Which app?", "update application firefox")
    low = a.strip().lower(); p = FRIENDLY.get(low, ("", low))
    if p[0] == "flatpak": m.sh(["flatpak", "update", "--user", "-y", "--noninteractive", p[1]]); return
    _can_root(m); _apt(m, "install", "--only-upgrade", p[1])
def update_all(m, a):
    _can_root(m); m.sh("apt-get update -qq", root=True); _apt(m, "upgrade")
    if shutil.which("flatpak"): m.sh(["flatpak", "update", "--user", "-y", "--noninteractive"], check=False)
def update_system(m, a):
    """Everything in one go: the signed Mercury update from Cinnabar, then system packages, then Flatpak apps.
    Asks for the password itself (like Software Update on a Mac) instead of telling people to type limitless first."""
    from . import recovery
    elevated = m.priv.effective() == "normal"; _can_root(m)
    try:
        m.say("Making a restore point first."); recovery.create_point(m, "before system update")
        if os.path.exists("/usr/lib/mercury/cinnabar-update"):
            m.say("Checking Cinnabar for a signed Mercury update…"); m.sh(["/usr/lib/mercury/cinnabar-update", "apply"], root=True, check=False)
        m.say("Updating system packages…"); m.sh("apt-get update -qq", root=True); _apt(m, "full-upgrade")
        if shutil.which("flatpak"): m.say("Updating apps…"); m.sh(["flatpak", "update", "-y", "--noninteractive"], check=False)
    finally:
        if elevated: m.priv.end_one_shot()
    m.say("System updated. Hermes is pinned, so updates can't replace it.")
def list_updates(m, a):
    if not shutil.which("apt"): raise MercuryError("Couldn't check for updates on this computer.")
    o = m.sh("apt list --upgradable 2>/dev/null | tail -n +2", check=False, quiet=True) or ""
    if shutil.which("flatpak"): o += m.sh("flatpak remote-ls --updates --user --columns=application 2>/dev/null", check=False, quiet=True) or ""
    m.say(o.strip() or "Everything is up to date.")
def info(m, a):
    if not a: raise MercuryError("Which package?", "package information firefox-esr")
    low = FRIENDLY.get(a.lower(), ("", a))[1]
    r = subprocess.run(["dpkg-query", "-s", low], capture_output=True, text=True)
    m.say(r.stdout if r.returncode == 0 else subprocess.run(["apt-cache", "show", "--no-all-versions", low], capture_output=True, text=True).stdout or f"Nothing is known about {a}.")
def verify(m, a):
    if not a: raise MercuryError("Which package?", "verify application firefox-esr")
    o = m.sh(["dpkg", "--verify", a], check=False, quiet=True); m.say(o or f"{a}'s files match its package.")
def repair(m, a):
    if not a: raise MercuryError("Which package?", "limitless repair application firefox-esr")
    _apt(m, "install", "--reinstall", a)
def add_repo(m, a):
    a = a.strip()
    if a.endswith(".flatpakrepo") or "flatpak" in a: m.sh(["flatpak", "remote-add", "--if-not-exists", re.sub(r"\W+", "-", os.path.basename(a).rsplit(".", 1)[0]), a], root=True); return
    if a.startswith("deb "):
        with open("/tmp/mercury-repo.list", "w") as f: f.write(a + "\n")
        m.sh("install -m644 /tmp/mercury-repo.list /etc/apt/sources.list.d/mercury-added-$(date +%s).list && apt-get update -qq", root=True); return
    raise MercuryError("Give a .flatpakrepo link or an APT line starting with deb.", "add repository https://dl.flathub.org/repo/flathub.flatpakrepo")
def remove_repo(m, a):
    if not a: raise MercuryError("Which repository?", "show repositories")
    m.sh(["flatpak", "remote-delete", a.strip()], root=True)
