#!/usr/bin/env python3
"""Builds the Windows and macOS apps of Final Edit Ultimate and Metallitor with PyInstaller, then runs each one's --smoke check.
Runs on the CI machine with the Python that has GTK (MSYS2 UCRT64 on Windows, Homebrew on macOS).
build.py PREFIX ARCHNAME      PREFIX: /ucrt64 or the Homebrew prefix; ARCHNAME names the outputs (Windows, macOS-AppleSilicon, macOS-Intel)"""
import glob, io, os, shutil, subprocess, sys, sysconfig, tarfile, urllib.request
WIN = os.name == "nt"; MAC = sys.platform == "darwin"
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); APP = os.path.join(ROOT, "app")
P, ARCH = sys.argv[1], sys.argv[2]
B = os.path.join(ROOT, "build"); OUT = os.path.join(ROOT, "out"); os.makedirs(B, exist_ok=True); os.makedirs(OUT, exist_ok=True)
SEP = os.pathsep

def sh(*a, **k):
    print("+", " ".join(map(str, a)), flush=True); subprocess.run(list(map(str, a)), check=True, **k)

def mlt_version():
    if WIN: return subprocess.run(["pacman", "-Q", "mingw-w64-ucrt-x86_64-mlt"], capture_output=True, text=True, check=True).stdout.split()[1].split("-")[0]
    return subprocess.run(["brew", "list", "--versions", "mlt"], capture_output=True, text=True, check=True).stdout.split()[1].split("_")[0]

def mlt_binding():
    """MLT's Python module (mlt7) built from the matching MLT release's SWIG interface against the installed library."""
    v = mlt_version(); src = os.path.join(B, f"mlt-{v}")
    if not os.path.isdir(src):
        data = urllib.request.urlopen(f"https://github.com/mltframework/mlt/archive/refs/tags/v{v}.tar.gz", timeout=120).read()
        tarfile.open(fileobj=io.BytesIO(data)).extractall(B, filter="data")
    inc = os.path.join(P, "include", "mlt-7")
    sh("swig", "-c++", "-python", "-module", "mlt7", f"-I{inc}", f"-I{inc}/mlt++", "-outdir", B, "-o", os.path.join(B, "mlt_wrap.cxx"), os.path.join(src, "src", "swig", "mlt.i"))
    mod = [os.path.basename(f)[:-3] for f in glob.glob(os.path.join(B, "*.py"))][0]
    so = os.path.join(B, f"_{mod}" + (".pyd" if WIN else ".so"))
    cc = ["g++"] if WIN else ["clang++", "-undefined", "dynamic_lookup"]
    py = [f"-L{sysconfig.get_config_var('LIBDIR')}", f"-lpython{sysconfig.get_config_var('py_version_short')}"] if WIN else []
    sh(*cc, "-shared", "-fPIC", "-O2", "-std=c++17", os.path.join(B, "mlt_wrap.cxx"), f"-I{inc}", f"-I{inc}/mlt++", f"-I{sysconfig.get_paths()['include']}",
       f"-L{os.path.join(P, 'lib')}", "-lmlt++-7", "-lmlt-7", *py, "-o", so)
    sys.path.insert(0, B); __import__(mod); print("binding ok:", mod, flush=True)
    res = os.path.join(B, "unfrozen-smoke.txt")
    r = subprocess.run([sys.executable, os.path.join(HERE, "entry_finaledit.py"), "--smoke", res], env={**os.environ, "PYTHONPATH": SEP.join([B, APP])})
    print("unfrozen smoke:", r.returncode, open(res).read() if os.path.exists(res) else "no output", flush=True)
    return mod

def icon(png, name):
    if WIN: return os.path.join(HERE, f"{name}.ico")
    s = os.path.join(B, f"{name}.iconset"); os.makedirs(s, exist_ok=True)
    for n in (16, 32, 128, 256, 512):
        sh("sips", "-z", n, n, png, "--out", os.path.join(s, f"icon_{n}x{n}.png"))
        sh("sips", "-z", n * 2, n * 2, png, "--out", os.path.join(s, f"icon_{n}x{n}@2x.png"))
    sh("iconutil", "-c", "icns", s, "-o", os.path.join(B, f"{name}.icns")); return os.path.join(B, f"{name}.icns")

def pyinstaller(name, entry, ident, ico, extra):
    sh(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", name, "--icon", ico, "--osx-bundle-identifier", ident,
       "--distpath", os.path.join(B, "dist"), "--workpath", os.path.join(B, "work", name), "--specpath", os.path.join(B, "spec"),
       "--paths", APP, "--paths", B, "--hidden-import", "certifi", *extra, entry)
    d = os.path.join(B, "dist", name + (".app" if MAC else ""))
    exe = os.path.join(d, "Contents", "MacOS", name) if MAC else os.path.join(d, name + ".exe")
    res = os.path.join(B, f"{name}-smoke.txt")
    try: r = subprocess.run([exe, "--smoke", res], timeout=300)
    except subprocess.TimeoutExpired: r = subprocess.CompletedProcess(exe, "timeout")
    print(f"smoke rc={r.returncode}", open(res).read() if os.path.exists(res) else "no smoke output", sep="\n", flush=True)
    if r.returncode != 0: sys.exit(f"{name}: smoke check failed")
    return d

def ship(d, slug):
    if WIN:
        z = shutil.make_archive(os.path.join(OUT, f"{slug}-{ARCH}"), "zip", os.path.dirname(d), os.path.basename(d)); print("wrote", z)
    else:
        dmg = os.path.join(OUT, f"{slug}-{ARCH}.dmg"); stage = os.path.join(B, f"dmg-{slug}"); shutil.rmtree(stage, ignore_errors=True); os.makedirs(stage)
        sh("ditto", d, os.path.join(stage, os.path.basename(d))); os.symlink("/Applications", os.path.join(stage, "Applications"))
        sh("hdiutil", "create", "-volname", os.path.basename(d)[:-4], "-srcfolder", stage, "-ov", "-format", "UDZO", dmg); print("wrote", dmg)

if __name__ == "__main__":
    which = sys.argv[3:] or ["finaledit", "metallitor"]
    if "finaledit" in which:
        mod = mlt_binding()
        pc = lambda v: subprocess.run(["pkg-config", f"--variable={v}", "mlt-framework-7"], capture_output=True, text=True).stdout.strip()
        moddir, datadir = pc("moduledir"), pc("mltdatadir")
        print("MLT plugins:", moddir, "data:", datadir, flush=True)
        mlt_mods = glob.glob(os.path.join(moddir, "*.dll" if WIN else "*.so"))
        assert mlt_mods and os.path.isdir(datadir), f"no MLT plugins found in {moddir!r}"
        qtp = next((d for d in (os.path.join(P, "share", "qt6", "plugins"), os.path.join(P, "share", "qt", "plugins"), os.path.join(P, "lib", "qt6", "plugins")) if os.path.isdir(os.path.join(d, "platforms"))), None)
        print("Qt plugins:", qtp, flush=True); assert qtp, "no Qt plugin folder found"
        qt = [f"--add-binary={f}{SEP}qt6plugins/{os.path.basename(os.path.dirname(f))}" for f in glob.glob(os.path.join(qtp, "platforms", "*offscreen*")) + glob.glob(os.path.join(qtp, "imageformats", "*"))]
        fe = qt + ["--hidden-import", "finaledit", "--hidden-import", "fe_license", "--hidden-import", mod,
              *[f"--add-binary={f}{SEP}mlt/lib" for f in mlt_mods], f"--add-data={datadir}{SEP}mlt/share"]
        ship(pyinstaller("Final Edit Ultimate", os.path.join(HERE, "entry_finaledit.py"), "org.metalworks.finaledit", icon(os.path.join(HERE, "finaledit.png"), "finaledit"), fe), "FinalEditUltimate")
    if "metallitor" in which:
        lang = os.path.join(HERE, "metal.lang")
        me = ["--hidden-import", "gi.repository.GtkSource", "--hidden-import", "gi.repository.Gtk", "--hidden-import", "trident.apps.metallitor", "--hidden-import", "trident.apps.lsp", "--hidden-import", "mercury.metal",
              f"--add-data={lang}{SEP}share/gtksourceview-4/language-specs",
              f"--add-data={os.path.join(P, 'share', 'gtksourceview-4')}{SEP}share/gtksourceview-4"]
        tri = os.path.join(APP, "trident")
        me += [f"--add-data={os.path.join(tri, 'orange.png')}{SEP}trident"]
        mo = os.path.join(APP, "mercury", "orange.png")
        if os.path.isfile(mo): me += [f"--add-data={mo}{SEP}mercury"]
        if WIN:
            me += [f"--add-data={f}{SEP}gi_typelibs" for f in glob.glob(os.path.join(P, "lib", "girepository-1.0", "GtkSource-4*.typelib"))]
            me += [f"--add-binary={f}{SEP}." for f in glob.glob(os.path.join(P, "bin", "libgtksourceview-4*.dll"))]
        if MAC:   # PyInstaller's GtkSource hook only looks for 3.0, so version 4 and its dylib are added by hand
            me += ["--hidden-import", "gi.repository.Vte"]
            me += [f"--add-data={f}{SEP}gi_typelibs" for f in glob.glob(os.path.join(P, "lib", "girepository-1.0", "GtkSource-4*.typelib"))]
            me += [f"--add-binary={os.path.realpath(f)}{SEP}." for g in ("libgtksourceview-4*.dylib", "libvte-2.91*.dylib") for f in glob.glob(os.path.join(P, "lib", g))]
        ship(pyinstaller("Metallitor", os.path.join(HERE, "entry_metallitor.py"), "org.metalworks.metallitor", icon(os.path.join(HERE, "metallitor.png"), "metallitor"), me), "Metallitor")
