"""Final Edit engine check: builds a real project, exports every format, and looks at the pixels and sound it wrote.
Run with a display (xvfb-run) and media made by tests/fe_media.sh:  python3 tests/fe_engine_test.py /work/fe"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "trident", "trident", "apps"))
import finaledit as F
M = sys.argv[1]; OUT = os.path.join(M, "out"); os.makedirs(OUT, exist_ok=True)

def frame(path, n, fps=30):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{n / fps:.3f}", "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    w, h = map(int, subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", path], capture_output=True, text=True).stdout.split(","))
    return lambda x, y: tuple(raw[(int(y * h) * w + int(x * w)) * 3:(int(y * h) * w + int(x * w)) * 3 + 3])
def probe(path, what): return subprocess.run(["ffprobe", "-v", "error", "-show_entries", what, "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()
def loud(path, t0, t1):
    r = subprocess.run(["ffmpeg", "-ss", str(t0), "-t", str(t1 - t0), "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(r.split("mean_volume:")[1].split("dB")[0])

e = F.Engine({"aspect": "9:16 (TikTok, Reels, Shorts)", "size": "1080p", "rate": "30"})
kinds = {f: e.probe(os.path.join(M, f))["kind"] for f in ("clip.mp4", "photo.png", "photo.jpg", "music.mp3")}
print("kinds", kinds); assert kinds == {"clip.mp4": "video", "photo.png": "image", "photo.jpg": "image", "music.mp3": "audio"}
assert F.dims(e.settings) == (1080, 1920)

C = lambda path, kind, start, n, **kw: {**F.new_clip(path, n, kind), "start": start, **kw}
proj = F.upgrade({"settings": e.settings, "tracks": {
    "V1": [C(f"{M}/clip.mp4", "video", 0, 150, fadein=15), C("", "color", 150, 60, colour="#ff0000ff")],
    "V2": [C(f"{M}/photo.png", "image", 30, 90, x=0.33, y=0.33, scale=0.3)],
    "V3": [C("", "title", 0, 90, text="Hello #1", fadein=15, valign="middle", box=True, bg="#00ff00ff")],
    "A1": [C(f"{M}/music.mp3", "audio", 0, 240, fadeout=45)]}})
json.dump(proj, open(f"{OUT}/test.fep", "w"))
mp4 = F.export_headless(f"{OUT}/test.fep", f"{OUT}/test.mp4")
print("size", probe(mp4, "stream=width,height"), "duration", probe(mp4, "format=duration"))
assert probe(mp4, "stream=width,height").splitlines()[0] == "1080,1920" and abs(float(probe(mp4, "format=duration")) - 8.0) < 0.2

f0, f60, f180 = frame(mp4, 0), frame(mp4, 60), frame(mp4, 180)
print("f45 title box", frame(mp4, 45)(.5, .445)); assert frame(mp4, 45)(.5, .445)[1] > 200 and frame(mp4, 45)(.5, .445)[0] < 60   # a green box behind the text, from #rrggbbaa
print("f0 centre", f0(.5, .5), "f60 centre", f60(.5, .5), "f60 photo", f60(.83, .83), "f60 above photo", f60(.83, .6), "f180 centre", f180(.5, .5), "f60 title box", f60(.5, .085))
assert sum(f0(.5, .5)) < 40                       # fade in starts from black
assert sum(f60(.5, .5)) > 80                      # the video plays in the middle
assert f60(.83, .83) != f60(.83, .6)              # the photo sits small in the bottom-right corner
assert f180(.5, .5)[0] > 200 and f180(.5, .5)[1] < 40   # the red colour clip
assert sum(f60(.5, .03)) < 60                     # letterbox above a 16:9 clip in a 9:16 frame
a, b = loud(mp4, 5.0, 6.0), loud(mp4, 7.6, 7.95); print("loudness before / during fade out", a, b); assert b < a - 6

for fmt in ("ProRes 422 (.mov, for more editing)", "WebM video (VP9)", "GIF (no sound)", "MP3 (sound only)"):
    out = f"{OUT}/test{F.EXPORTS[fmt][0]}"
    if os.path.exists(out): os.remove(out)
    c, total, tr = F.export_job(proj, out, fmt, "Standard", 0.25 if fmt.startswith("GIF") else 0.5); c.run()
    print(fmt, os.path.getsize(out), probe(out, "format=duration")); assert os.path.getsize(out) > 1000 and abs(float(probe(out, "format=duration")) - 8.0) < 0.3

bad = F.upgrade({"tracks": {"V1": [C(f"{M}/clip.mp4", "video", 0, 150), C(f"{M}/clip.mp4", "video", 100, 150)]}})   # overlapping clips from an old project
tr = F.Engine(bad["settings"]).build(bad); print("overlap length", tr.get_length()); assert tr.get_length() == 300
old = F.upgrade({"bin": [{"path": f"{M}/photo.png", "length": 15000, "kind": "audio"}], "tracks": {"V2": [], "V1": [], "A1": [], "A2": []}})
assert old["bin"][0]["kind"] == "image" and set(old["tracks"]) == {n for n, _ in F.TRACKS} and old["settings"]["aspect"].startswith("16:9")
print("ALL OK")
