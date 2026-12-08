"""Builds the standalone release files into out/release:
  quicksilver-<v>.mrc       signed Mercury app (key: ~/.config/mercury-publisher/quicksilver-mrc.key, never leaves this PC)
  quicksilver-deb-root/     staged tree for dpkg-deb (run on a Debian box: dpkg-deb --root-owner-group -b ...)
  cinnabar-<v>.zip          the Cinnabar web suite, open index.html or host the folder
"""
import base64, json, os, shutil, sys, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "mercury"))
from mercury.mpm import _content_digest, read_mrc
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as S
R = os.path.abspath(os.path.join(os.path.dirname(__file__), "..")); QS = f"{R}/vendor/quicksilver"; OUT = f"{QS}/dist"; V = sys.argv[1] if len(sys.argv) > 1 else "1.1.1"
APP = ["quicksilver.py", "extensions.py", "sync.py", "ext", "style.css", "ui", "branding"]
def tree(dst):
    os.makedirs(dst, exist_ok=True)
    for n in APP: (shutil.copytree if os.path.isdir(f"{QS}/{n}") else shutil.copy)(f"{QS}/{n}", f"{dst}/{n}", **({"ignore": shutil.ignore_patterns("__pycache__")} if os.path.isdir(f"{QS}/{n}") else {}))
    shutil.copytree(f"{QS}/cinnabar/web", f"{dst}/cinnabar/web", ignore=shutil.ignore_patterns("__pycache__"))
shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
# .mrc
kp = os.path.expanduser("~/.config/mercury-publisher/quicksilver-mrc.key")
if not os.path.exists(kp):
    k = Ed25519PrivateKey.generate(); fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, k.private_bytes(S.Encoding.PEM, S.PrivateFormat.PKCS8, S.NoEncryption())); os.close(fd)
key = S.load_pem_private_key(open(kp, "rb").read(), None); pub = base64.b64encode(key.public_key().public_bytes(S.Encoding.Raw, S.PublicFormat.Raw)).decode()
st = f"{OUT}/.mrc"; tree(st); shutil.copy(f"{QS}/branding/quicksilver-128.png", f"{st}/icon.png")
open(f"{st}/run", "w").write('#!/bin/sh\nexec python3 "$(dirname "$0")/quicksilver.py" "$@"\n'); os.chmod(f"{st}/run", 0o755)
man = dict(id="org.mercury.quicksilver", name="Quicksilver", version=V, entry="run", icon="icon.png", permissions=["network", "display", "audio", "gpu", "downloads"],
           dependencies=["python3-gi", "gir1.2-webkit2-4.1", "gir1.2-secret-1"], publisher_key=pub)
files = {"manifest.json": json.dumps(man, indent=2).encode()}
for dp, _, fs in os.walk(st):
    for f in fs:
        rel = os.path.relpath(os.path.join(dp, f), st)
        if rel != "manifest.json": files[rel] = open(os.path.join(dp, f), "rb").read()
mrc = f"{OUT}/quicksilver-{V}.mrc"
with zipfile.ZipFile(mrc, "w", zipfile.ZIP_DEFLATED) as z:
    for n, b in files.items(): z.writestr(n, b)
    z.writestr("signature", key.sign(_content_digest(list(files), files.__getitem__)))
assert read_mrc(mrc)[0]["version"] == V; shutil.rmtree(st)
# .deb tree
d = f"{OUT}/quicksilver-deb-root"; tree(f"{d}/usr/share/quicksilver/app")
os.makedirs(f"{d}/usr/bin"); open(f"{d}/usr/bin/quicksilver", "w").write('#!/bin/sh\nexec python3 /usr/share/quicksilver/app/quicksilver.py "$@"\n'); os.chmod(f"{d}/usr/bin/quicksilver", 0o755)
os.makedirs(f"{d}/usr/share/applications"); open(f"{d}/usr/share/applications/quicksilver.desktop", "w").write(open(f"{QS}/branding/quicksilver.desktop.in").read().replace("@BIN@", "/usr/bin/quicksilver"))
for n, c, page, ic, cat in (("EyeCandy", "Watch and share videos", "eyecandy", "multimedia-video-player", "Video"), ("EarCandy", "Listen to and share music", "earcandy", "audio-x-generic", "Audio")):
    open(f"{d}/usr/share/applications/{page}.desktop", "w").write(f"[Desktop Entry]\nType=Application\nName={n}\nComment={c}\nExec=quicksilver --app {n} quicksilver://cinnabar/{page}.html?app\nIcon={ic}\nTerminal=false\nCategories=AudioVideo;{cat};Player;\n")
os.makedirs(f"{d}/usr/share/icons/hicolor/scalable/apps"); shutil.copy(f"{QS}/branding/quicksilver.svg", f"{d}/usr/share/icons/hicolor/scalable/apps/")
for s in (16, 22, 24, 32, 48, 64, 128, 256): os.makedirs(f"{d}/usr/share/icons/hicolor/{s}x{s}/apps"); shutil.copy(f"{QS}/branding/quicksilver-{s}.png", f"{d}/usr/share/icons/hicolor/{s}x{s}/apps/quicksilver.png")
os.makedirs(f"{d}/DEBIAN"); open(f"{d}/DEBIAN/control", "w").write(f"""Package: quicksilver
Version: {V}
Architecture: all
Maintainer: Mercury <noreply@mercury.local>
Depends: python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, gir1.2-secret-1, gstreamer1.0-plugins-base, gstreamer1.0-plugins-good
Recommends: gstreamer1.0-plugins-bad, gstreamer1.0-libav, bubblewrap, xdg-dbus-proxy
Section: web
Priority: optional
Description: Quicksilver web browser with the Cinnabar office suite
 A WebKitGTK browser from Mercury, bundling Cinnabar (Docs, Sheets, Drive, Classroom, Forums and more).
""")
# Cinnabar standalone
with zipfile.ZipFile(f"{OUT}/cinnabar-{V}.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for dp, _, fs in os.walk(f"{QS}/cinnabar/web"):
        for f in fs:
            if "__pycache__" not in dp: p = os.path.join(dp, f); z.write(p, "cinnabar/" + os.path.relpath(p, f"{QS}/cinnabar/web"))
print("ok", os.listdir(OUT))
