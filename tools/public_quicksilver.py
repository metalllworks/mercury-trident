#!/usr/bin/env python3
"""Builds the public Quicksilver source tree: no Cinnabar, no sync, no server addresses."""
import pathlib, re, shutil, sys

SRC = pathlib.Path(__file__).resolve().parent.parent / "vendor" / "quicksilver"
OUT = pathlib.Path(sys.argv[1])
KEEP = [".github", "quicksilver.py", "extensions.py", "updater.py", "ext", "style.css", "ui", "branding", "desktop", "install.sh", "uninstall.sh", "LICENSE"]

def sub(path, old, new, count=1, regex=False):
    p = OUT / path; s = p.read_text()
    n = re.sub(old, new, s, count=count, flags=re.S) if regex else s.replace(old, new, count)
    assert n != s, (path, old[:60]); p.write_text(n)

for f in OUT.iterdir() if OUT.exists() else []:
    if f.name not in (".git", "README.md", ".gitignore"): shutil.rmtree(f) if f.is_dir() else f.unlink()
OUT.mkdir(parents=True, exist_ok=True)
for k in KEEP:
    (shutil.copytree if (SRC / k).is_dir() else shutil.copy2)(SRC / k, OUT / k)
shutil.rmtree(OUT / "ui" / "sync")
for p in OUT.rglob("__pycache__"): shutil.rmtree(p)

q = "quicksilver.py"
sub(q, '"https://ncjpqruadnkcgaenjemb.supabase.co/auth/v1/verify?"  # Cinnabar\'s email links (confirm, reset)', '"\\0"')
sub(q, '    if low in ("cinnabar", "quicksilver:cinnabar", "cinnabar:"):\n        return CINNABAR_URL\n', '')
sub(q, '                 ("Cinnabar Docs, Sheets & Slides", "Alt+Shift+C", lambda: self.open_tab(CINNABAR_URL)),\n', '')
sub(q, '                 ("Sync and other devices", "", lambda: self.open_tab("quicksilver://app/sync/sync.html")),\n', '')
sub(q, '        from sync import SyncManager\n        self.sync = SyncManager(self)\n        GLib.timeout_add_seconds(2, lambda: (self.safe(self.sync.start), False)[1])\n', '        self.sync = None\n')
sub(q, '        y = self.app.sync\n', '        y = self.app.sync\n        if not y:\n            return fail("Sync is not part of this build")\n')
sub(q, ', "sync": "sync/sync.html"', '')

sub("ui/home/index.html", r'\s*<aside id="cinnabar-card".*?</aside>', '', regex=True)
sub("ui/home/index.html", r'\s*<button class="glass corner-btn" id="open-cinnabar".*?</button>', '', regex=True)
sub("ui/home/home.js", '  $("#open-cinnabar").addEventListener("click", () => location.assign("quicksilver://cinnabar/index.html"));\n  $("#cc-hide").addEventListener("click", () => browser.storage.local.set({ cinnabar_card_hidden: true }));\n', '')
sub("ui/home/home.js", 'async function renderCinnabar() {\n', 'async function renderCinnabar() {\n  if (!$("#cinnabar-card")) return;\n')
sub("ui/welcome/welcome.js", '["welcome", "cinnabar", "search"', '["welcome", "search"')
sub("install.sh", ' "$SRC/sync.py"', '')
sub("install.sh", 'mkdir -p "$PREFIX/app.new/cinnabar" && cp -r "$SRC/cinnabar/web" "$PREFIX/app.new/cinnabar/"\n', '')

left = [str(p.relative_to(OUT)) for p in OUT.rglob("*") if p.is_file() and re.search(rb"supabase\.co|sb_publishable|ncjpqru", p.read_bytes())]
assert not left, left
print("public tree at", OUT)
