#!/usr/bin/env python3
"""Builds .deb and Arch (.pkg.tar.zst) packages for the standalone apps into out/pkgs.
Needs dpkg-deb, bsdtar and zstd (run it in the builder VM).
  quicksilver                 the browser
  cinnabar-<app>              one Cinnabar app in its own Quicksilver app window
  cinnabar                    the suite launcher, pulls in every cinnabar-<app>
  final-edit-ultimate         the video editor ($10 key outside Mercury)
  metallitor                  the code editor
  metal                       the Mercury Metal language
linux_pkgs.py [name ...]      builds only those"""
import os, shutil, subprocess, sys, time
R = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
QS = f"{R}/vendor/quicksilver"; WEB = f"{QS}/cinnabar/web"; OUT = f"{R}/out/pkgs"; ST = f"{OUT}/stage"
MAINT = "Metalworks <main.doubleplay@gmail.com>"; URL = "https://mercprojects.github.io/"
V_QS = "2.3.0"; V_CB = "1.3.1"; V_FE = "1.1.1"; V_MET = "1.0.3"
QS_DEB = "python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, gir1.2-secret-1, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good, gstreamer1.0-plugins-bad, gstreamer1.0-libav, bubblewrap, xdg-dbus-proxy"
QS_ARCH = "python python-gobject gtk3 webkit2gtk-4.1 libsecret gst-plugins-base gst-plugins-good gst-plugins-bad gst-libav bubblewrap xdg-dbus-proxy"
CINNABAR = [("docs", "Docs", "Office;WordProcessor;"), ("sheets", "Sheets", "Office;Spreadsheet;"), ("slides", "Slides", "Office;Presentation;"),
            ("forms", "Forms", "Office;"), ("mail", "Mail", "Network;Email;"), ("chat", "Chat", "Network;Chat;"), ("meet", "Meet", "Network;VideoConference;"),
            ("calendar", "Calendar", "Office;Calendar;"), ("contacts", "Contacts", "Office;ContactManagement;"), ("keep", "Keep", "Utility;"),
            ("tasks", "Tasks", "Office;ProjectManagement;"), ("classroom", "Classroom", "Education;"), ("forums", "Forums", "Network;"),
            ("games", "Games", "Game;"), ("play", "Play", "AudioVideo;"), ("earcandy", "EarCandy", "AudioVideo;Audio;Player;"), ("eyecandy", "EyeCandy", "AudioVideo;Video;Player;")]

def w(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text); os.chmod(path, mode)
def cp(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    (shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")) if os.path.isdir(src) else shutil.copy(src, dst))
def desktop(root, exe, name, icon, cats, comment, extra=""):
    w(f"{root}/usr/share/applications/{exe}.desktop", f"[Desktop Entry]\nType=Application\nName={name}\nComment={comment}\nExec={exe}{extra}\nIcon={icon}\nTerminal=false\nCategories={cats}\n")

def build(name, ver, desc, deb_deps, arch_deps, fill, arch="any"):
    root = f"{ST}/{name}"; shutil.rmtree(root, ignore_errors=True); os.makedirs(root); fill(root)
    for d, ds, fs in os.walk(root):   # installed files must be readable by every user, whatever the source checkout's modes
        os.chmod(d, 0o755)
        for f in fs: q = os.path.join(d, f); os.chmod(q, 0o755 if os.stat(q).st_mode & 0o100 else 0o644)
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(root) for f in fs)
    # .deb
    w(f"{root}/DEBIAN/control", f"Package: {name}\nVersion: {ver}\nArchitecture: {'all' if arch == 'any' else 'amd64'}\nMaintainer: {MAINT}\nInstalled-Size: {size // 1024}\n"
      f"Depends: {deb_deps}\nSection: {'games' if name == 'cinnabar-games' else 'misc'}\nPriority: optional\nHomepage: {URL}\nDescription: {desc}\n")
    deb = f"{OUT}/{name}_{ver}_all.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "-b", root, deb], check=True, capture_output=True)
    shutil.rmtree(f"{root}/DEBIAN")
    # Arch: .PKGINFO + .MTREE + files, zstd, the same layout makepkg writes
    info = f"pkgname = {name}\npkgbase = {name}\npkgver = {ver}-1\npkgdesc = {desc}\nurl = {URL}\nbuilddate = {int(time.time())}\npackager = {MAINT}\nsize = {size}\narch = {arch}\nlicense = custom\n"
    info += "".join(f"depend = {d}\n" for d in arch_deps.split())
    w(f"{root}/.PKGINFO", info)
    files = sorted(os.listdir(root))
    subprocess.run(f"cd '{root}' && LANG=C bsdtar --uid 0 --gid 0 --uname root --gname root -czf .MTREE --format=mtree --options='!all,use-set,type,uid,gid,mode,time,size,md5,sha256,link' {' '.join(files)}", shell=True, check=True)
    pkg = f"{OUT}/{name}-{ver}-1-{arch}.pkg.tar.zst"
    subprocess.run(f"cd '{root}' && LANG=C bsdtar --uid 0 --gid 0 --uname root --gname root -cf - .MTREE {' '.join(files)} | zstd -q -19 -T0 -f -o '{pkg}'", shell=True, check=True)
    print(os.path.basename(deb), os.path.basename(pkg))

def quicksilver(r):
    for n in ("quicksilver.py", "extensions.py", "sync.py", "updater.py", "ext", "style.css", "ui", "branding"): cp(f"{QS}/{n}", f"{r}/usr/lib/quicksilver/{n}")
    cp(WEB, f"{r}/usr/lib/quicksilver/cinnabar/web")
    w(f"{r}/usr/bin/quicksilver", '#!/bin/sh\nexec python3 /usr/lib/quicksilver/quicksilver.py "$@"\n', 0o755)
    cp(f"{QS}/branding/quicksilver.svg", f"{r}/usr/share/icons/hicolor/scalable/apps/quicksilver.svg")
    for s in (16, 22, 24, 32, 48, 64, 128, 256): cp(f"{QS}/branding/quicksilver-{s}.png", f"{r}/usr/share/icons/hicolor/{s}x{s}/apps/quicksilver.png")
    w(f"{r}/usr/share/applications/quicksilver.desktop", open(f"{QS}/branding/quicksilver.desktop.in").read().replace("@BIN@", "quicksilver"))

def cinnabar_app(page, label, cats):
    def fill(r):
        exe = f"cinnabar-{page}"; name = label if page in ("earcandy", "eyecandy") else f"Cinnabar {label}"
        w(f"{r}/usr/bin/{exe}", f'#!/bin/sh\nexec quicksilver --app "{name}" quicksilver://cinnabar/{page}.html "$@"\n', 0o755)
        icon = page if page in ("earcandy", "eyecandy") else exe   # tools/cinnabar_app_icons.py draws the rest
        for s in (192, 512): cp(f"{WEB}/assets/{page}-{s}.png" if icon == page else f"{WEB}/assets/apps/{page}-{s}.png", f"{r}/usr/share/icons/hicolor/{s}x{s}/apps/{icon}.png")
        desktop(r, exe, name, icon, cats, f"{name}, in its own window")
    return fill

def cinnabar_suite(r):
    w(f"{r}/usr/bin/cinnabar", '#!/bin/sh\nexec quicksilver --app "Cinnabar" quicksilver://cinnabar/index.html "$@"\n', 0o755)
    for s in (192, 512): cp(f"{WEB}/assets/cinnabar-{s}.png", f"{r}/usr/share/icons/hicolor/{s}x{s}/apps/cinnabar.png")
    desktop(r, "cinnabar", "Cinnabar", "cinnabar", "Office;", "Docs, Sheets, Slides, Mail, Classroom and the rest of the suite")

def final_edit(r):
    L = f"{r}/usr/lib/final-edit-ultimate"
    cp(f"{R}/trident/trident/apps/finaledit.py", f"{L}/finaledit.py"); cp(f"{R}/trident/trident/apps/fe_license.py", f"{L}/fe_license.py")
    w(f"{r}/usr/bin/finaledit", '#!/bin/sh\nexec python3 /usr/lib/final-edit-ultimate/finaledit.py "$@"\n', 0o755)
    for s in (16, 22, 24, 32, 48, 64, 128, 256, 512): cp(f"{R}/assets/finaledit/finaledit-{s}.png", f"{r}/usr/share/icons/hicolor/{s}x{s}/apps/finaledit.png")
    desktop(r, "finaledit", "Final Edit Ultimate", "finaledit", "AudioVideo;Video;AudioVideoEditing;", "Edit video on a timeline", " %F")

def metallitor(r):
    L = f"{r}/usr/lib/metallitor"
    cp(f"{R}/trident/trident", f"{L}/trident"); cp(f"{R}/mercury/mercury", f"{L}/mercury")
    w(f"{r}/usr/bin/metallitor", '#!/bin/sh\nPYTHONPATH=/usr/lib/metallitor exec python3 -m trident.apps.metallitor "$@"\n', 0o755)
    for n in (48, 128, 256, 512):
        d = f"{r}/usr/share/icons/hicolor/{n}x{n}/apps"; os.makedirs(d, exist_ok=True)
        subprocess.run(["magick", f"{R}/standalone/metallitor.png", "-resize", f"{n}x{n}", f"{d}/metallitor.png"], check=True)
    desktop(r, "metallitor", "Metallitor", "metallitor", "Development;IDE;TextEditor;", "Code editor and IDE", " %F")

def metal(r):
    cp(f"{R}/mercury/mercury/metal.py", f"{r}/usr/lib/metal/mercury/metal.py"); w(f"{r}/usr/lib/metal/mercury/__init__.py", "")
    w(f"{r}/usr/bin/metal", '#!/bin/sh\nPYTHONPATH=/usr/lib/metal exec python3 -m mercury.metal "$@"\n', 0o755)
    cp(f"{R}/rootfs/overlay/usr/share/gtksourceview-4/language-specs/metal.lang", f"{r}/usr/share/gtksourceview-4/language-specs/metal.lang")

JOBS = {"quicksilver": (V_QS, "Fast, private web browser with vertical tabs and tracker blocking", QS_DEB, QS_ARCH, quicksilver),
        "final-edit-ultimate": (V_FE, "Video editor: timeline, titles, crossfades, export to MP4, ProRes, WebM", "python3, python3-gi, gir1.2-gtk-3.0, python3-mlt", "python python-gobject gtk3 mlt", final_edit),
        "metallitor": (V_MET, "Code editor and IDE with project search, Run (F5) and Git status", "metal, python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-gtksource-4, gir1.2-vte-2.91", "metal python python-gobject gtk3 gtksourceview4 vte3", metallitor),
        "metal": (V_MET, "Mercury Metal, a plain-words programming language", "python3", "python", metal)}
for page, label, cats in CINNABAR:
    JOBS[f"cinnabar-{page}"] = (V_CB, f"Cinnabar {label} in its own window", f"quicksilver (>= {V_QS})", "quicksilver", cinnabar_app(page, label, cats))
JOBS["cinnabar"] = (V_CB, "Cinnabar suite: every Cinnabar app", ", ".join([f"quicksilver (>= {V_QS})"] + [f"cinnabar-{p}" for p, _, _ in CINNABAR]),
                    " ".join(["quicksilver"] + [f"cinnabar-{p}" for p, _, _ in CINNABAR]), cinnabar_suite)

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for n in sys.argv[1:] or JOBS:
        ver, desc, dd, ad, fill = JOBS[n]; build(n, ver, desc, dd, ad, fill)
