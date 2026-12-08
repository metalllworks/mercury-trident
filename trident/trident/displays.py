"""Monitors: read every output from xrandr, change them in one atomic xrandr call, remember the result.
`python3 -m trident.displays apply` runs at login: it restores the saved layout, or spreads monitors side by side
when X has stacked them on top of each other (which looks like mirroring)."""
import json, os, re, subprocess, sys
CONF = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mercury/displays.json")
ROT = ["normal", "left", "right", "inverted"]
ROT_NAME = {"normal": "Landscape", "left": "Portrait (turned left)", "right": "Portrait (turned right)", "inverted": "Landscape (flipped)"}
OVERCLOCK = 20   # Settings offers up to the monitor's best rate + 20 Hz; "set display N to R fps" in Mercury can go further

def friendly(w, h):
    """Resolution in the words people use: 720p, 1080p, 1440p (2K), 4K..."""
    p = min(w, h); names = {2160: "4K", 1440: "2K / 1440p", 4320: "8K", 2880: "5K"}
    return names.get(p, f"{p}p") + f"  ({w} x {h})"
def aspect(w, h):
    r = w / h
    for name, v in (("16:9", 16 / 9), ("16:10", 16 / 10), ("4:3", 4 / 3), ("5:4", 5 / 4), ("21:9", 21 / 9), ("32:9", 32 / 9), ("3:2", 3 / 2)):
        if abs(r - v) < .03: return name
    return f"{w}:{h}"

def query():
    """Connected outputs: name, primary, on, x, y, w, h (as laid out), rotation, current mode/rate, modes {"WxH": [rates]}."""
    q = subprocess.run(["xrandr", "--query"], capture_output=True, text=True).stdout; outs = []; cur = None
    for line in q.splitlines():
        m = re.match(r"^(\S+) (connected|disconnected)( primary)?(?: (\d+)x(\d+)\+(\d+)\+(\d+))? ?(normal|left|inverted|right)? ?\(", line)
        if m:
            cur = None
            if m.group(2) == "connected":
                cur = dict(name=m.group(1), primary=bool(m.group(3)), on=bool(m.group(4)), w=int(m.group(4) or 0), h=int(m.group(5) or 0), x=int(m.group(6) or 0), y=int(m.group(7) or 0), rotation=m.group(8) or "normal", modes={}, mode=None, rate=None, preferred=None)
                outs.append(cur)
            continue
        mm = re.match(r"^\s+(\d+x\d+)i?\s+(.*)$", line)
        if cur is not None and mm:
            rates = []
            for r in re.finditer(r"([\d.]+)([ *+]*)", mm.group(2)):
                rate = float(r.group(1)); rates.append(rate)
                if "*" in r.group(2): cur["mode"], cur["rate"] = mm.group(1), rate
                if "+" in r.group(2) and not cur["preferred"]: cur["preferred"] = mm.group(1)
            cur["modes"].setdefault(mm.group(1), []).extend(x for x in rates if x not in cur["modes"].get(mm.group(1), []))
    return outs

def size(o, mode=None, rot=None):
    w, h = map(int, (mode or o.get("mode") or o.get("preferred") or "0x0").split("x"))
    return (h, w) if (rot or o["rotation"]) in ("left", "right") else (w, h)
def normalise(mons):
    if not mons: return mons
    mx = min(m["x"] for m in mons); my = min(m["y"] for m in mons)
    for m in mons: m["x"] -= mx; m["y"] -= my
    return mons
def stacked(mons):
    on = [m for m in mons if m["on"]]
    return len(on) > 1 and len({(m["x"], m["y"]) for m in on}) < len(on)
def side_by_side(mons):
    """Main display first, the rest to its right, tops aligned. Used when X has piled screens onto one spot."""
    x = 0
    for m in sorted(mons, key=lambda m: (not m["primary"], m["name"])):
        m["x"], m["y"] = x, 0; x += size(m)[0]
    return mons
def resize(mons, i, change):
    """Applies change(monitor) (a new rotation or resolution) to monitor i, then moves the screens to its right and
    below it by however much it grew or shrank, so they stay edge to edge instead of overlapping or leaving gaps."""
    m = mons[i]; ox, oy = m["x"], m["y"]; ow, oh = size(m); change(m); nw, nh = size(m)
    for j, o in enumerate(mons):
        if j == i: continue
        if o["x"] >= ox + ow: o["x"] += nw - ow
        if o["y"] >= oy + oh: o["y"] += nh - oh
    return normalise(mons)
def rotate(mons, i, rot): return resize(mons, i, lambda m: m.update(rotation=rot))
def at(mons, px, py):
    """Index of the monitor containing the point, or of the main one."""
    for i, m in enumerate(mons):
        w, h = size(m)
        if m["on"] and m["x"] <= px < m["x"] + w and m["y"] <= py < m["y"] + h: return i
    return next((i for i, m in enumerate(mons) if m["primary"]), 0)
def snap(mons, i, tol):
    """Pulls monitor i against the nearest edge of another so screens touch without gaps or overlaps.
    Edges that touch snap from far away; lining up (tops, centres, bottoms) only from close by, so a screen
    placed between two taller ones stays where it was put."""
    a = mons[i]; aw, ah = size(a)
    for al, alen, oal, olen in (("x", aw, "y", ah), ("y", ah, "x", aw)):
        best = None
        for j, b in enumerate(mons):
            if j == i: continue
            bw, bh = size(b); blen = bw if al == "x" else bh; oblen = bh if al == "x" else bw
            touching = a[oal] < b[oal] + oblen and b[oal] < a[oal] + olen   # side by side along the other axis
            cands = [(a[al], b[al] + blen, tol), (a[al] + alen, b[al], tol)] if touching else []
            small = max(1, tol // 6)
            cands += [(a[al], b[al], small), (a[al] + alen, b[al] + blen, small), (a[al] + alen / 2, b[al] + blen / 2, small)]
            for ap, bp, t in cands:
                d = int(round(bp - ap))
                if abs(d) <= t and (best is None or abs(d) < abs(best)): best = d
        if best is not None: a[al] += best
def line_up(mons, how):
    """Side by side in their current left-to-right order, with tops, centres or bottoms in line."""
    order = sorted(mons, key=lambda m: m["x"]); tallest = max(size(m)[1] for m in order); x = 0
    for m in order:
        w, h = size(m); m["x"] = x; x += w
        m["y"] = 0 if how == "tops" else (tallest - h) // 2 if how == "centres" else tallest - h
    return normalise(mons)
def _custom_mode(o, w, h, rate):
    """Refresh rates past what the monitor lists (overclocking): make a CVT reduced-blanking mode and add it."""
    name = f"{w}x{h}_{int(rate)}"
    if name in o["modes"]: return name
    cvt = subprocess.run(["cvt", "-r", str(w), str(h), str(rate)], capture_output=True, text=True).stdout
    if "Modeline" not in cvt: cvt = subprocess.run(["cvt", str(w), str(h), str(rate)], capture_output=True, text=True).stdout
    m = re.search(r'Modeline\s+"[^"]+"\s+(.*)', cvt)
    if not m: raise RuntimeError("cvt couldn't make that mode")
    subprocess.run(["xrandr", "--newmode", name, *m.group(1).split()], capture_output=True)
    r = subprocess.run(["xrandr", "--addmode", o["name"], name], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr.strip() or "the graphics driver refused that mode")
    return name

def argv(mons):
    """One xrandr call for every monitor, so the screen never passes through a mirrored state."""
    a = ["xrandr"]
    for m in normalise([dict(x) for x in mons]):
        a += ["--output", m["name"]]
        if not m.get("on", True): a += ["--off"]; continue
        mode = m.get("mode") or m.get("preferred")
        a += ["--mode", mode] if mode else ["--auto"]
        if m.get("rate"): a += ["--rate", f"{m['rate']:.2f}"]
        a += ["--pos", f"{m['x']}x{m['y']}", "--rotate", m.get("rotation", "normal")]
        if m.get("primary"): a += ["--primary"]
        area = m.get("area")   # shrink and move the picture inside the panel, e.g. to avoid a cracked part
        if area and area != [1, 0, 0]:
            s, ox, oy = area; a += ["--transform", f"{1 / s:.6f},0,{-ox / s:.3f},0,{1 / s:.6f},{-oy / s:.3f},0,0,1"]
        else: a += ["--transform", "none"]
    return a
def apply(mons):
    r = subprocess.run(argv(mons), capture_output=True, text=True)
    return [r.stderr.strip() or "xrandr refused the layout"] if r.returncode else []
def save(mons):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    keep = ("x", "y", "mode", "rate", "rotation", "primary", "on", "area")
    with open(CONF, "w") as f: json.dump({m["name"]: {k: m.get(k) for k in keep} for m in normalise([dict(x) for x in mons])}, f)
def apply_saved():
    mons = query()
    try: saved = json.load(open(CONF))
    except (OSError, ValueError): saved = {}
    if mons and all(m["name"] in saved for m in mons):
        for m in mons: m.update({k: v for k, v in saved[m["name"]].items() if v is not None})
        return apply(mons)
    if stacked(mons): return apply(side_by_side(mons))   # new or changed monitors: extend, never mirror
    return []
def set_rate(index, rate):
    """Mercury: `set display 2 to 165 fps`. Any rate; past the monitor's list it makes a custom mode."""
    mons = query(); o = mons[index - 1]; w, h = map(int, (o["mode"] or o["preferred"]).split("x"))
    if rate not in o["modes"].get(f"{w}x{h}", []): o["mode"] = _custom_mode(o, w, h, rate); o["rate"] = None
    else: o["rate"] = rate
    errs = apply(mons)
    if not errs: save(mons)
    return errs

def arranger(parent_window=None, on_change=None):
    """Monitors drawn to scale (portrait ones upright). Drag one, release to snap; Apply makes it real."""
    from trident.ui import Gtk, Gdk, cairo
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    st = {"mons": query(), "drag": None, "scale": 0.1, "ox": 0, "oy": 0}
    if stacked(st["mons"]): side_by_side(st["mons"])
    area = Gtk.DrawingArea(); area.set_size_request(560, 260); area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK)
    msg = Gtk.Label(xalign=0); msg.get_style_context().add_class("dim-label")
    def fit(W, H):
        ms = st["mons"]
        if not ms: return
        x0 = min(m["x"] for m in ms); y0 = min(m["y"] for m in ms); x1 = max(m["x"] + size(m)[0] for m in ms); y1 = max(m["y"] + size(m)[1] for m in ms)
        s = min((W - 40) / max(1, x1 - x0 + 1200), (H - 30) / max(1, y1 - y0 + 700)); st["scale"] = s
        st["ox"] = (W - (x1 - x0) * s) / 2 - x0 * s; st["oy"] = (H - (y1 - y0) * s) / 2 - y0 * s
    def draw(w, cr):
        W, H = w.get_allocated_width(), w.get_allocated_height()
        if st["drag"] is None: fit(W, H)
        s, ox, oy = st["scale"], st["ox"], st["oy"]
        for i, m in enumerate(st["mons"]):
            mw, mh = size(m); x, y, ww, hh = ox + m["x"] * s, oy + m["y"] * s, mw * s, mh * s
            cr.set_source_rgba(1, 1, 1, .20 if st["drag"] and st["drag"][0] == i else .10)
            r = 10; cr.new_sub_path(); cr.arc(x + ww - r, y + r, r, -1.5708, 0); cr.arc(x + ww - r, y + hh - r, r, 0, 1.5708); cr.arc(x + r, y + hh - r, r, 1.5708, 3.1416); cr.arc(x + r, y + r, r, 3.1416, 4.7124); cr.close_path(); cr.fill_preserve()
            cr.set_source_rgba(1, 1, 1, .9 if m["primary"] else .55); cr.set_line_width(2 if m["primary"] else 1); cr.stroke()
            cr.select_font_face("Mercury UI", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD); cr.set_font_size(22); t = str(i + 1); e = cr.text_extents(t); cr.move_to(x + ww / 2 - e.width / 2, y + hh / 2 + 4); cr.show_text(t)
            cr.set_font_size(10); cr.select_font_face("Mercury UI"); t = m["name"] + ("  main" if m["primary"] else ""); e = cr.text_extents(t); cr.move_to(x + ww / 2 - e.width / 2, y + hh / 2 + 22); cr.show_text(t)
        if not st["mons"]: cr.set_source_rgba(1, 1, 1, .7); cr.move_to(20, 30); cr.show_text("No monitors reported by the display server.")
        return False
    def hit(ex, ey):
        s, ox, oy = st["scale"], st["ox"], st["oy"]
        for i, m in reversed(list(enumerate(st["mons"]))):
            mw, mh = size(m)
            if ox + m["x"] * s <= ex <= ox + (m["x"] + mw) * s and oy + m["y"] * s <= ey <= oy + (m["y"] + mh) * s: return i
        return None
    def press(w, e):
        i = hit(e.x, e.y)
        if i is not None: st["drag"] = (i, e.x, e.y, st["mons"][i]["x"], st["mons"][i]["y"])
    def motion(w, e):
        if not st["drag"]: return
        i, sx, sy, mx, my = st["drag"]; s = st["scale"]; st["mons"][i]["x"] = int(mx + (e.x - sx) / s); st["mons"][i]["y"] = int(my + (e.y - sy) / s); area.queue_draw()
    def release(w, e):
        if not st["drag"]: return
        i = st["drag"][0]; snap(st["mons"], i, tol=int(40 / max(st["scale"], 1e-3))); st["drag"] = None; normalise(st["mons"]); area.queue_draw(); msg.set_text("Press Apply to use this arrangement.")
    area.connect("draw", draw); area.connect("button-press-event", press); area.connect("motion-notify-event", motion); area.connect("button-release-event", release)
    row = Gtk.Box(spacing=8); ap = Gtk.Button(label="Apply"); rs = Gtk.Button(label="Reset")
    def do_apply(*_):
        errs = apply(st["mons"])
        if errs: msg.set_text("That didn't work: " + errs[0][:200])
        else: save(st["mons"]); msg.set_text("Applied and saved. It comes back at your next login."); on_change and on_change()
    def do_reset(*_): st["mons"][:] = query(); area.queue_draw(); msg.set_text("")   # in place: the per-monitor cards share this list
    ap.connect("clicked", do_apply); rs.connect("clicked", do_reset); row.pack_end(ap, False, False, 0); row.pack_end(rs, False, False, 0)
    hint = Gtk.Label(label="Drag the screens to match how they sit on your desk. They snap together edge to edge.", xalign=0); hint.set_line_wrap(True)
    box.pack_start(hint, False, False, 0); box.pack_start(area, False, False, 0); box.pack_start(row, False, False, 0); box.pack_start(msg, False, False, 0)
    box.state = st; box.redraw = area.queue_draw
    return box

if __name__ == "__main__":
    if sys.argv[1:] == ["apply"]: apply_saved()
