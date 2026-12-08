#!/usr/bin/env python3
"""Builds the Mercury Project and Cinnabar websites as Wasmer Edge static apps, with every download served
from the site itself instead of GitHub releases.
  build_wasmer_sites.py [--out DIR] [--merc URL] [--cinnabar URL] [--no-iso]
Files that exist on this computer are copied (reflinked on btrfs) into public/downloads/. Links to files that
aren't here point to /downloads/unavailable.html, and the build prints them."""
import argparse, os, re, shutil, subprocess, sys

HOME = os.path.expanduser("~/Desktop/Mercury")
SITES = {"mercprojects": os.path.join(HOME, "gh/MercProjects.github.io"), "cinnabar": os.path.join(HOME, "gh/cinnabr.github.io")}
SEARCH = [os.path.join(HOME, p) for p in ("mercury-trident/out/rel", "mercury-trident/out/pkgs", "mercury-trident/out", "apps-update", ".")] + [os.path.expanduser("~/Downloads")]
RELEASE = re.compile(r"https://github\.com/(?:MercProjects|cinnabr)/[A-Za-z0-9_.-]+/releases/(?:latest/download|download/[^/\"'<>]+)/([^\"'<>?#)\s]+)")
ISO = "mercury-1-trident-amd64.iso"


_found = {}
def find(name):
    if name not in _found: _found[name] = _find(name)
    return _found[name]


def _find(name):
    for d in SEARCH:
        for root, dirs, files in os.walk(d):
            dirs[:] = [x for x in dirs if x not in (".git", "node_modules", ".builder", "wasmer")]
            if name in files: return os.path.join(root, name)
    return None


def copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not os.path.exists(dst): subprocess.run(["cp", "--reflink=auto", src, dst], check=True)


WASMER_TOML = """[dependencies]
"wasmer/static-web-server" = "^1"

[fs]
"/public" = "public"
"/settings" = "settings"

[[command]]
name = "script"
module = "wasmer/static-web-server:webserver"
runner = "https://webc.org/runner/wasi"

[command.annotations.wasi]
main-args = ["--config", "/settings/config.toml"]
"""
CONFIG = """[general]
root = "/public"
log-level = "warn"
cache-control-headers = true
compression = true
directory-listing = false
"""
APP = "kind: wasmer.io/App.v0\nname: {name}\npackage: .\n"

UNAVAILABLE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Download coming back · Mercury Project</title>
<link rel="icon" href="../assets/mercury-project-128.png?v=2">
<script src="../assets/site.js"></script>
<link rel="stylesheet" href="../assets/style.css?v=9">
<link rel="stylesheet" href="../assets/product.css?v=2">
</head>
<body class="product">
<main class="pmain">
  <section class="glass pcard hero">
    <h1>This download is coming back soon</h1>
    <p id="what">Our downloads moved off GitHub, and this one hasn't been uploaded to the new place yet.</p>
    <div class="btns"><a class="btn solid" href="../">Back to the Mercury Project</a></div>
  </section>
</main>
<script>
const f = new URLSearchParams(location.search).get("f");
if (f) document.getElementById("what").textContent = f + " moved off GitHub with the rest of our downloads and hasn't been uploaded to the new place yet. Check back soon.";
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default=os.path.join(HOME, "wasmer"))
    ap.add_argument("--merc", default="https://mercprojects.wasmer.app"); ap.add_argument("--cinnabar", default="https://cinnabar.wasmer.app")
    ap.add_argument("--no-iso", action="store_true"); a = ap.parse_args()
    merc, cin = a.merc.rstrip("/"), a.cinnabar.rstrip("/")
    urls = {"https://mercprojects.github.io": merc, "https://cinnabr.github.io": cin, "https://metallworks.github.io": merc}
    missing, copied = {}, {}
    for name, src in SITES.items():
        app = os.path.join(a.out, name); pub = os.path.join(app, "public")
        if os.path.exists(pub): shutil.rmtree(pub)
        shutil.copytree(src, pub, ignore=shutil.ignore_patterns(".git", ".github", "README*", "CNAME", ".nojekyll"))
        os.makedirs(os.path.join(app, "settings"), exist_ok=True)
        open(os.path.join(app, "wasmer.toml"), "w").write(WASMER_TOML); open(os.path.join(app, "settings/config.toml"), "w").write(CONFIG)
        open(os.path.join(app, "app.yaml"), "w").write(APP.format(name=name))
        for root, _d, files in os.walk(pub):
            for f in files:
                if not f.endswith((".html", ".js", ".json", ".css", ".webmanifest")): continue
                p = os.path.join(root, f); t = open(p, encoding="utf-8", errors="surrogateescape").read(); t0 = t
                def link(m):
                    fn = m.group(1)
                    if fn.startswith(ISO + ".part") and not a.no_iso: fn = ISO
                    here = find(fn) if fn != ISO or not a.no_iso else None
                    if here:
                        copy(here, os.path.join(a.out, "mercprojects/public/downloads", fn)); copied[fn] = here
                        return f"{merc}/downloads/{fn}"
                    missing.setdefault(fn, set()).add(os.path.relpath(p, pub))
                    return f"{merc}/downloads/unavailable.html?f={fn}"
                t = RELEASE.sub(link, t)
                for old, new in urls.items(): t = t.replace(old, new)
                for old, new in urls.items(): t = t.replace(old.split("//")[1], new.split("//")[1])   # names written out in text
                t = re.sub(r"https://github\.com/(?:MercProjects|cinnabr|metallworks)(?:/[A-Za-z0-9_.-]+)*/?(?=[\"'<\s])", f"{merc}/downloads/unavailable.html?f=The%20source%20code", t)
                if t != t0: open(p, "w", encoding="utf-8", errors="surrogateescape").write(t)
    open(os.path.join(a.out, "mercprojects/public/downloads/unavailable.html"), "w").write(UNAVAILABLE)
    out = os.path.join(HOME, "mercury-trident/out")
    for f in sorted(os.listdir(out)):   # signed Mercury system updates, for when the update rows can point here
        if re.fullmatch(r"mercury-update-[\d.]+\.tar\.gz(\.json)?", f): copy(os.path.join(out, f), os.path.join(a.out, "mercprojects/public/downloads/updates", f))
    page = os.path.join(a.out, "mercprojects/public/mercury/index.html")
    if os.path.exists(page) and not a.no_iso:
        t = open(page).read()
        t = re.sub(r'<a class="btn" href="[^"]*/downloads/' + re.escape(ISO) + r'">Image only, part 1 of 2</a><a class="btn" href="[^"]*/downloads/' + re.escape(ISO) + r'">Image only, part 2 of 2</a>',
                   f'<a class="btn" href="{merc}/downloads/{ISO}">Image only (3.9 GB)</a>', t)
        t = re.sub(r"Want the image yourself\?.*?Mercury Setup finds an image in the same folder or in Downloads\.",
                   "Want the image yourself? Download it with the button above and check it against the SHA-256. Mercury Setup finds an image in the same folder or in Downloads.", t, flags=re.S)
        open(page, "w").write(t)
    sha = os.path.join(a.out, "mercprojects/public/downloads", ISO + ".sha256")
    if os.path.exists(sha) and not os.path.exists(os.path.join(a.out, "mercprojects/public/downloads", ISO)) and not a.no_iso: print("warning: the image's checksum is there but the image isn't", file=sys.stderr)
    print(f"Copied {len(copied)} downloads into mercprojects/public/downloads.")
    for fn in sorted(missing): print(f"  not on this computer: {fn}  (linked from {', '.join(sorted(missing[fn]))})")


if __name__ == "__main__": main()
