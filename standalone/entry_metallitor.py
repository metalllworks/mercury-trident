"""Metallitor for Windows and macOS. --metal FILE runs a Metal program; --smoke FILE checks the bundle and writes the result."""
import os, sys, runpy
base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
if getattr(sys, "frozen", False):
    os.environ["XDG_DATA_DIRS"] = os.pathsep.join([os.path.join(base, "share")] + [d for d in os.environ.get("XDG_DATA_DIRS", "").split(os.pathsep) if d])
if len(sys.argv) > 1 and sys.argv[1] == "--metal":
    sys.argv = ["metal"] + sys.argv[2:]; runpy.run_module("mercury.metal", run_name="__main__", alter_sys=True); sys.exit(0)
if len(sys.argv) > 2 and sys.argv[1] == "--smoke":
    out, res = sys.argv[2], []
    try:
        import gi; gi.require_version("Gtk", "3.0"); gi.require_version("GtkSource", "4")
        from gi.repository import Gtk, GLib, GtkSource
        from trident.apps import metallitor as M
        M._selftest(); res.append("selftest ok")
        lm = GtkSource.LanguageManager.get_default(); ids = lm.get_language_ids() or []
        res.append(f"languages {len(ids)} python={'python3' in ids or 'python' in ids} metal={'metal' in ids}")
        assert ("python3" in ids or "python" in ids) and "metal" in ids
        res.append("terminal " + ("vte" if M.Vte else "runpanel"))
        if sys.platform == "darwin": assert M.Vte is not None, "VTE missing from the Mac build"
        ide = M.IDE(None); GLib.timeout_add(2500, Gtk.main_quit); Gtk.main(); res.append("window ok")
        import tempfile, subprocess
        f = os.path.join(tempfile.gettempdir(), "smoke.metal"); open(f, "w").write('print "metal " + "ok"\n')
        r = subprocess.run([sys.executable, "--metal", f] if getattr(sys, "frozen", False) else [sys.executable, __file__, "--metal", f], capture_output=True, text=True, timeout=60)
        res.append("metal run: " + (r.stdout.strip() or r.stderr.strip()[-300:])); assert "metal ok" in r.stdout
        res.insert(0, "OK")
    except BaseException as e:
        import traceback; res.insert(0, "FAIL " + "".join(traceback.format_exception(e)))
    open(out, "w").write("\n".join(res)); sys.exit(0 if res[0] == "OK" else 1)
runpy.run_module("trident.apps.metallitor", run_name="__main__", alter_sys=True)
