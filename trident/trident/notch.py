"""Live activities in the notch. Any app can show something there while it runs: a download, an install, a recording.
Each activity is one JSON file in ~/.cache/mercury/notch/<id>.json:
  {"title": "Downloading", "sub": "file.iso", "progress": 0.42, "icon": "folder-download-symbolic",
   "until": 1790000000, "open": "xdg-open ~/Downloads", "stop": "screen-record stop"}
progress is 0-1, or left out for something with no end (a recording). until is when it vanishes unless refreshed, so
an app that crashes never leaves one behind. open runs when it's clicked in the open notch; stop adds a Stop button.
From a shell:  mercury-notch set ID TITLE [--sub S] [--progress 0.5] [--icon NAME] [--for SECONDS] [--open CMD] [--stop CMD]
               mercury-notch clear ID"""
import json, os, re, sys, time
DIR = os.path.expanduser("~/.cache/mercury/notch")
open_ = open   # post() has a parameter called open
def _path(id_): return os.path.join(DIR, re.sub(r"[^A-Za-z0-9._-]", "-", id_)[:80] + ".json")
def post(id_, title, sub="", progress=None, icon="emblem-synchronizing-symbolic", ttl=20, open=None, stop=None):
    os.makedirs(DIR, exist_ok=True); p = _path(id_); tmp = p + ".tmp"
    d = dict(title=str(title)[:60], sub=str(sub)[:90], icon=icon, until=time.time() + ttl, started=time.time())
    try: d["started"] = json.load(open_(p)).get("started", d["started"])
    except (OSError, ValueError): pass
    if progress is not None: d["progress"] = max(0.0, min(1.0, float(progress)))
    if open: d["open"] = open
    if stop: d["stop"] = stop
    with open_(tmp, "w") as f: json.dump(d, f)
    os.replace(tmp, p)
def clear(id_):
    try: os.remove(_path(id_))
    except OSError: pass
def active():
    """Live activities, newest first. Expired ones are deleted."""
    out, now = [], time.time()
    try: names = os.listdir(DIR)
    except OSError: return out
    for n in names:
        if not n.endswith(".json"): continue
        p = os.path.join(DIR, n)
        try: d = json.load(open_(p))
        except (OSError, ValueError): continue
        if d.get("until", 0) < now:
            try: os.remove(p)
            except OSError: pass
            continue
        d["id"] = n[:-5]; out.append(d)
    return sorted(out, key=lambda d: -d.get("started", 0))
def main(a):
    if len(a) >= 2 and a[0] == "clear": clear(a[1]); return 0
    if len(a) < 3 or a[0] != "set": print(__doc__.split("From a shell:")[1].strip(), file=sys.stderr); return 2
    kw, rest = {}, a[3:]
    names = {"--sub": "sub", "--progress": "progress", "--icon": "icon", "--for": "ttl", "--open": "open", "--stop": "stop"}
    while rest:
        k = rest.pop(0)
        if k not in names or not rest: print(f"unknown option {k}", file=sys.stderr); return 2
        v = rest.pop(0); kw[names[k]] = float(v) if names[k] in ("progress", "ttl") else v
    post(a[1], a[2], **kw); return 0
if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        import tempfile
        DIR = tempfile.mkdtemp()
        post("a", "Downloading", "x.iso", 0.5); post("b/../c", "Old", ttl=-1); assert [d["id"] for d in active()] == ["a"] and active()[0]["progress"] == .5
        clear("a"); assert active() == []; assert main(["set", "r", "Recording", "--for", "5"]) == 0 and active()[0]["title"] == "Recording"; print("ok"); sys.exit(0)
    sys.exit(main(sys.argv[1:]))
