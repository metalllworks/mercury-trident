"""Final Edit window check, run under xvfb-run: drives the real editor step by step and saves screenshots.
python3 tests/fe_gui_test.py /work/fe /repo/out"""
import os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "trident", "trident", "apps"))
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import finaledit as F
from gi.repository import Gtk, GLib, Gdk
M, OUT = sys.argv[1], sys.argv[2]; F.AUTOSAVE = os.path.join(OUT, "fe-autosave.fep"); F.CONF = OUT
for f in (F.AUTOSAVE,):
    if os.path.exists(f): os.remove(f)

class Ev:
    def __init__(self, x, y, button=1, state=0): self.x, self.y, self.button, self.state = x, y, button, state
def pump(t=0.3):
    end = time.time() + t
    while time.time() < end: Gtk.main_iteration_do(False)
def shot(name): pump(0.6); subprocess.run(["import", "-window", "root", os.path.join(OUT, f"fe-{name}.png")]); print("shot", name)
def xy(w, track, frame): return F.HEAD + frame * w.zoom + 2, F.RULER + [n for n, _ in F.TRACKS].index(track) * F.ROW + F.ROW / 2

w = F.Editor([f"{M}/clip.mp4", f"{M}/photo.png", f"{M}/music.mp3"]); w.connect("destroy", Gtk.main_quit); w.show_all(); w.resize(1600, 1000); w.binhint.set_visible(False); pump(1.5)
s = w.proj["settings"]; print("settings from first video", s, F.dims(s)); assert s["aspect"].startswith("16:9") and s["size"] == "720p"
assert [b["kind"] for b in w.proj["bin"]] == ["video", "image", "audio"] and len(w.binstore) == 3
w.add_to_timeline(f"{M}/clip.mp4"); w.add_to_timeline(f"{M}/photo.png"); w.add_to_timeline(f"{M}/music.mp3"); pump(1)
v1 = w.proj["tracks"]["V1"]; print("V1", [(c["kind"], c["start"], c["out"] - c["in"] + 1) for c in v1]); assert [c["start"] for c in v1] == [0, 150] and v1[1]["kind"] == "image"
assert w.proj["tracks"]["A1"][0]["kind"] == "audio"; w.zoom_fit(); pump(1); shot("1-timeline")

photo = v1[1]; x, y = xy(w, "V1", 160); w.tl_press(w.tl, Ev(x, y)); assert w.sel[1] is photo
w.tl_motion(w.tl, Ev(x - 100 * w.zoom, y)); w.tl_release(w.tl, Ev(x - 100 * w.zoom, y)); pump(0.5)
print("photo after dragging onto the video", photo["start"]); assert photo["start"] >= 150   # refused: it would overlap
x, y = xy(w, "V1", 160); w.tl_press(w.tl, Ev(x, y)); ny = F.RULER + 1 * F.ROW + F.ROW / 2   # V2 row
w.tl_motion(w.tl, Ev(x - 120 * w.zoom, ny)); w.tl_release(w.tl, Ev(x - 120 * w.zoom, ny)); pump(0.5)
print("V2 after moving the photo up and left", [(c["kind"], c["start"]) for c in w.proj["tracks"]["V2"]]); assert w.proj["tracks"]["V2"] and w.proj["tracks"]["V2"][0]["start"] < 150
w.do_undo(); pump(0.5); assert not w.proj["tracks"]["V2"] and len(w.proj["tracks"]["V1"]) == 2; w.do_undo(False); pump(0.5); assert w.proj["tracks"]["V2"]; print("undo and redo ok")
w.set_many(w.proj["tracks"]["V2"][0], dict(x=0.33, y=0.33, scale=0.3)); w.sel = ("V2", w.proj["tracks"]["V2"][0]); w.inspector(); pump(0.8)
w.seek(60); w.sel = None; print("pos before split", w.pos, "length", w.length); w.split(); pump(0.3); print("status", w.status.get_text())
print("after split", [(c["kind"], c["start"], c["in"], c["out"]) for c in w.proj["tracks"]["V1"]]); assert len([c for c in w.proj["tracks"]["V1"] if c["kind"] == "video"]) == 2 and len(w.proj["tracks"]["V2"]) == 2
w.seek(30); w.add_title(); t = w.sel[1]; t["text"] = "Final Edit"; w.set_many(t, dict(box=True)); pump(1)
print("title on", w.sel[0], t["start"]); assert w.sel[0] in ("V3", "V2")
w.seek(75); w.sel = ("V2", w.proj["tracks"]["V2"][0]); w.inspector(); w.zoom_fit(); pump(1.5); shot("2-edit")
w.toggle_play(); pump(1.2); p = w.pos; w.toggle_play(); print("played to frame", p); assert p > 75
assert w.dirty and "•" in w.get_title(); w.autosave(); assert os.path.exists(F.AUTOSAVE); print("autosave ok")
n = sum(len(cs) for cs in w.proj["tracks"].values()); w.dirty = False; w.destroy(); pump(0.5)
offered = []; F.Editor.offer_recovery = lambda self: offered.append(1) or False   # the real one waits for a click
w2 = F.Editor([]); w2.show_all(); pump(0.5); assert offered, "recovery not offered"; w2.load(F.AUTOSAVE, as_path=False); assert sum(len(cs) for cs in w2.proj["tracks"].values()) == n; print("recovered", n, "clips")
w2.sel = None; w2.inspector(); w2.rebuild(); w2.zoom_fit(); w2.resize(1600, 1000); pump(1.5); shot("3-recovered"); w2.dirty = False; w2.destroy()
print("GUI OK")
