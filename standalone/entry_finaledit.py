"""Final Edit Ultimate for Windows and macOS. --smoke FILE checks the bundle (MLT plugins, an MP4 render, GTK) and writes the result."""
import os, sys, runpy
base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
if getattr(sys, "frozen", False):
    m = os.path.join(base, "mlt")
    for k, v in (("MLT_REPOSITORY", "lib"), ("MLT_DATA", "share"), ("MLT_PROFILES_PATH", "share/profiles"), ("MLT_PRESETS_PATH", "share/presets")):
        os.environ.setdefault(k, os.path.join(m, *v.split("/")))
    if os.name == "nt": os.environ["PATH"] = base + os.pathsep + os.environ.get("PATH", "")
    if sys.platform == "darwin": os.environ.setdefault("MLT_REPOSITORY_DENY", "libmltsdl2")
    os.environ.setdefault("QT_PLUGIN_PATH", os.path.join(base, "qt6plugins")); os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # MLT draws titles and blends with Qt off screen; the window itself is GTK
if len(sys.argv) > 2 and sys.argv[1] == "--smoke":
    out = sys.argv[2]
    class Res(list):
        def _save(self): open(out, "w").write("\n".join(self))
        def append(self, x): super().append(x); self._save()
        def insert(self, i, x): super().insert(i, x); self._save()
    res = Res()
    try:
        import tempfile, mlt7 as mlt
        log = os.path.join(tempfile.gettempdir(), "fe-smoke.log"); fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC); os.dup2(fd, 2)
        res.append("MLT_REPOSITORY " + os.environ.get("MLT_REPOSITORY", "(built-in)"))
        import ctypes, glob
        d = os.environ.get("MLT_REPOSITORY") or os.path.join(sys.prefix, "lib", "mlt")
        deny = [x for x in os.environ.get("MLT_REPOSITORY_DENY", "").split(":") if x]
        for f in sorted(glob.glob(os.path.join(d, "*.dll" if os.name == "nt" else "*.so"))):
            if any(os.path.basename(f).startswith(x + ".") for x in deny): continue
            res.append("loading " + os.path.basename(f))
            try: ctypes.CDLL(f); res.pop(); res._save()
            except OSError as e: res[-1] = f"load {os.path.basename(f)}: {str(e)[:160]}"; res._save()
        repo = mlt.Factory().init(os.environ.get("MLT_REPOSITORY")); cons = repo.consumers()
        res.append("consumers " + " ".join(cons.get_name(i) for i in range(cons.count())))
        p = mlt.Profile("atsc_720p_25"); res.append("profile ok")
        prod = mlt.Producer(p, "color:red"); prod.set("out", 24); res.append("producer ok")
        mp4 = os.path.join(tempfile.gettempdir(), "fe-smoke.mp4")
        if os.path.exists(mp4): os.remove(mp4)
        bad = []
        for kind, n in (("Filter", "avfilter.eq"), ("Filter", "lift_gamma_gain"), ("Filter", "volume"), ("Transition", "composite"), ("Transition", "luma"),
                        ("Transition", "mix"), ("Filter", "dynamictext"), ("Filter", "affine"), ("Filter", "brightness"), ("Filter", "avfilter.hflip"), ("Transition", "qtblend"), ("Consumer", "rtaudio" if sys.platform == "darwin" else "sdl2_audio")):
            res.append("creating " + n)
            if not getattr(mlt, kind)(p, n).is_valid(): bad.append(n)
            res.pop(); res._save()
        res.append("missing services: " + (" ".join(bad) or "none"))
        t = mlt.Filter(p, "dynamictext")
        if t.is_valid(): t.set("argument", "Final Edit"); prod.attach(t)
        c = mlt.Consumer(p, "avformat", mp4); res.append(f"producer valid {prod.is_valid()} consumer valid {c.is_valid()}")
        c.set("vcodec", "libx264"); c.set("real_time", -2); c.set("terminate_on_pause", 1); c.connect(prod); c.run()
        res.append("mlt log: " + open(log, errors="replace").read()[-1500:])
        res.append(f"mp4 {os.path.getsize(mp4)} bytes")
        assert os.path.getsize(mp4) > 1000 and not bad
        res.append("render done"); import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk
        Gtk.Window(); res.append("gtk ok"); import fe_license; res.append("machine " + str(fe_license.machine() is not None)); fe_license._tls()
        import finaledit; res.append("finaledit imported")
        res.insert(0, "OK")
    except BaseException as e:
        import traceback; res.insert(0, "FAIL " + "".join(traceback.format_exception(e)))
    res._save(); sys.exit(0 if res[0] == "OK" else 1)
sys.argv[0] = "finaledit"
runpy.run_module("finaledit", run_name="__main__", alter_sys=True)
