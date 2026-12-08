#!/usr/bin/env python3
"""Builds the public Mercury source tree: Home edition only, no product keys, no publisher or admin tools, no server access."""
import pathlib, re, shutil, sys

SRC = pathlib.Path(__file__).resolve().parent.parent
OUT = pathlib.Path(sys.argv[1])
KEEP = ["assets", "build", "chromebook", "hermes", "installer", "mercury", "merloader", "rootfs", "setup-media", "trident",
        "tests/installer", "tests/qemu", "tests/setup", "tests/trident", "tests/render-screens.sh", "tests/run-mercury-tests.sh",
        "tools/extract_assets.py", "tools/gen_launchers.py", "tools/gen_themes.py", "tools/shot.py", "LICENSE", "THIRD-PARTY.md"]
DROP = ["rootfs/overlay/usr/share/mercury/keys.json", "rootfs/overlay/usr/lib/mercury/activate", "rootfs/overlay/usr/lib/mercury/screen-record",
        "rootfs/overlay/usr/lib/mercury/instant-replay", "rootfs/overlay/usr/bin/mercury-sandbox", "rootfs/overlay/usr/lib/mercury/cinnabar-update",
        "trident/trident/apps/sandbox.py", "trident/trident/apps/finaledit.py", "trident/trident/apps/fe_license.py"]
LICENSE_PY = '''"""Editions: the public build is Mercury Home. Paid features are not part of it."""
RANK = {"home": 0, "pro": 1, "ultimate": 2}
PERKS = {"home": dict(model="Lite", excursion=2, desks=3)}
NEEDS = {"screen_record": "pro", "sandbox": "pro", "sandbox_offline": "ultimate", "instant_replay": "ultimate"}
def normalize(key): return ""
def pretty(key): return ""
def key_edition(key, path=None): return None
def key_tier(key, path=None): return None
def redeem(key, web=None): return False, "Product keys aren't part of this build."
def check(tier, key, path=None): return False
def tier_of(edition): return "home"
def tier(): return "home"
def perk(name): return PERKS["home"][name]
def has(feature): return feature not in NEEDS
'''

for f in OUT.iterdir() if OUT.exists() else []:
    if f.name not in (".git", ".github", "README.md", ".gitignore"): shutil.rmtree(f) if f.is_dir() else f.unlink()
OUT.mkdir(parents=True, exist_ok=True)
for k in KEEP:
    (OUT / k).parent.mkdir(parents=True, exist_ok=True)
    (shutil.copytree if (SRC / k).is_dir() else shutil.copy2)(SRC / k, OUT / k, **({"symlinks": True} if (SRC / k).is_dir() else {}))
for d in DROP:
    p = OUT / d
    if p.exists(): p.unlink()
for p in list(OUT.rglob("__pycache__")): shutil.rmtree(p)
(OUT / "trident/trident/license.py").write_text(LICENSE_PY)
(OUT / "trident/trident/cinnabar_signin.py").write_text('''"""Cinnabar accounts aren't part of the public build; setup and Settings fall back to a local account."""
def view(done, signup=False): raise ImportError("Cinnabar accounts aren't part of this build.")
def save(d, home=None): pass
''')

o = OUT / "trident/trident/oobe.py"; t = o.read_text()
t2 = t.replace("    def s4_edition(self):\n", "    def s4_edition(self): return self.s4_transfer()   # Home edition: no key to enter\n    def _s4_keys(self):\n", 1)
assert t2 != t; o.write_text(t2)

bad = re.compile(rb"supabase\.co|sb_publishable|ncjpqru|service_role|BEGIN [A-Z ]*PRIVATE KEY")
left = [str(p.relative_to(OUT)) for p in OUT.rglob("*") if p.is_file() and not p.is_symlink() and bad.search(p.read_bytes())]
assert not left, left
print("public tree at", OUT)
