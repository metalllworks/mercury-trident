#!/usr/bin/env python3
"""More Trident apps: Clock, Weather, Paint, Sticky Notes, Music and Snake. Usage: python3 -m trident.apps.extra <app>"""
import datetime, json, math, os, random, subprocess, sys, threading, time, urllib.parse, urllib.request
from trident.apps.base import *
DATA = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "mercury")
def _load(name, default):
    try:
        with open(os.path.join(DATA, name)) as f: return json.load(f)
    except (OSError, ValueError): return default
def _save(name, obj):
    os.makedirs(DATA, exist_ok=True); p = os.path.join(DATA, name)
    with open(p + ".tmp", "w") as f: json.dump(obj, f)
    os.replace(p + ".tmp", p)
def big(text_, size=48):
    l = Gtk.Label(); l.set_markup(f'<span font_family="Mercury UI" font_size="{size * 1024}" weight="300">{GLib.markup_escape_text(text_)}</span>'); return l
def notify(summary, body=""):
    subprocess.Popen(["notify-send", "-a", "Clock", summary, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for snd in ("/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga", "/usr/share/sounds/freedesktop/stereo/complete.oga"):
        if os.path.exists(snd): subprocess.Popen(["paplay", snd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); break

# ---------------------------------------------------------------- Clock
def clock():
    w = window("Clock", 640, 520, "preferences-system-time"); nb = Gtk.Notebook(); w.add(nb)
    # world clock
    zones = _load("clock-zones.json", ["America/New_York", "Europe/London", "Asia/Tokyo"]); wb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=18)
    here = big("", 54); wb.pack_start(here, False, False, 0); lst = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); wb.pack_start(lst, True, True, 0)
    add = Gtk.Box(spacing=6); ze = Gtk.Entry(); ze.set_placeholder_text("Add a city's time zone, like Europe/Paris"); ab = Gtk.Button(label="Add"); add.pack_start(ze, True, True, 0); add.pack_start(ab, False, False, 0); wb.pack_end(add, False, False, 0)
    def zone_time(z):
        try:
            from zoneinfo import ZoneInfo
            return datetime.datetime.now(ZoneInfo(z))
        except Exception: return None
    def rebuild():
        for c in lst.get_children(): lst.remove(c)
        for z in zones:
            r = Gtk.Box(spacing=8); l = Gtk.Label(xalign=0); l.zone = z; r.pack_start(l, True, True, 0); x = Gtk.Button(label="Remove"); x.connect("clicked", lambda _, z=z: (zones.remove(z), _save("clock-zones.json", zones), rebuild())); r.pack_end(x, False, False, 0); lst.pack_start(r, False, False, 0)
        lst.show_all(); tick()
    def addz(*_):
        z = ze.get_text().strip()
        if not zone_time(z): error(w, "That isn't a time zone I know.", "Use names like Europe/Paris or America/Chicago."); return
        zones.append(z); _save("clock-zones.json", zones); ze.set_text(""); rebuild()
    ab.connect("clicked", addz); ze.connect("activate", addz)
    def tick():
        follow_zone(); n = datetime.datetime.now(); here.set_markup(f'<span font_family="Mercury UI" font_size="{54 * 1024}" weight="300">{n.strftime("%-I:%M:%S %p")}</span>')
        for r in lst.get_children():
            l = r.get_children()[0]; t = zone_time(l.zone)
            if t: l.set_markup(f"<b>{GLib.markup_escape_text(l.zone.split('/')[-1].replace('_', ' '))}</b>   {t.strftime('%-I:%M %p, %a')}   <span foreground='#a9adb7'>{l.zone}</span>")
        return True
    nb.append_page(wb, Gtk.Label(label="World clock")); rebuild(); GLib.timeout_add(500, tick)
    # timer
    tb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18); tl = big("05:00", 64); tb.pack_start(tl, True, True, 0)
    sp = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER); mins = Gtk.SpinButton.new_with_range(0, 600, 1); mins.set_value(5); secs = Gtk.SpinButton.new_with_range(0, 59, 1); sp.pack_start(Gtk.Label(label="Minutes"), False, False, 0); sp.pack_start(mins, False, False, 0); sp.pack_start(Gtk.Label(label="Seconds"), False, False, 0); sp.pack_start(secs, False, False, 0); tb.pack_start(sp, False, False, 0)
    tr = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER); go = Gtk.Button(label="Start"); rs = Gtk.Button(label="Reset"); tr.pack_start(go, False, False, 0); tr.pack_start(rs, False, False, 0); tb.pack_start(tr, False, False, 0)
    T = {"end": None, "left": None}
    def tshow(sec): tl.set_markup(f'<span font_family="Mercury UI" font_size="{64 * 1024}" weight="300">{int(sec) // 60:02d}:{int(sec) % 60:02d}</span>')
    def ttick():
        if T["end"] is None: return False
        left = T["end"] - time.monotonic()
        if left <= 0: T["end"] = None; tshow(0); go.set_label("Start"); notify("Timer finished", "Your timer is done."); return False
        tshow(math.ceil(left)); return True
    def tgo(*_):
        if T["end"] is None:
            total = T["left"] if T["left"] else mins.get_value() * 60 + secs.get_value()
            if total <= 0: return
            T["end"] = time.monotonic() + total; T["left"] = None; go.set_label("Pause"); GLib.timeout_add(200, ttick)
        else: T["left"] = max(0, T["end"] - time.monotonic()); T["end"] = None; go.set_label("Resume")
    go.connect("clicked", tgo); rs.connect("clicked", lambda *_: (T.update(end=None, left=None), go.set_label("Start"), tshow(mins.get_value() * 60 + secs.get_value())))
    nb.append_page(tb, Gtk.Label(label="Timer"))
    # stopwatch
    sb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18); sl = big("0:00.0", 64); sb.pack_start(sl, False, False, 0); laps = Gtk.Label(xalign=0); sb.pack_start(scrolled(laps), True, True, 0)
    sr = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER); sg = Gtk.Button(label="Start"); lp = Gtk.Button(label="Lap"); sx = Gtk.Button(label="Reset"); [sr.pack_start(x, False, False, 0) for x in (sg, lp, sx)]; sb.pack_start(sr, False, False, 0)
    S = {"t0": None, "acc": 0.0, "laps": []}
    fmt = lambda t: f"{int(t) // 60}:{t % 60:04.1f}"
    def sval(): return S["acc"] + (time.monotonic() - S["t0"] if S["t0"] else 0)
    def stick():
        sl.set_markup(f'<span font_family="Mercury UI" font_size="{64 * 1024}" weight="300">{fmt(sval())}</span>'); return S["t0"] is not None
    def sgo(*_):
        if S["t0"] is None: S["t0"] = time.monotonic(); sg.set_label("Pause"); GLib.timeout_add(100, stick)
        else: S["acc"] = sval(); S["t0"] = None; sg.set_label("Resume")
    def slap(*_):
        if sval() > 0: S["laps"].insert(0, sval()); laps.set_text("\n".join(f"Lap {len(S['laps']) - i}:  {fmt(t)}" for i, t in enumerate(S["laps"])))
    sg.connect("clicked", sgo); lp.connect("clicked", slap); sx.connect("clicked", lambda *_: (S.update(t0=None, acc=0.0, laps=[]), laps.set_text(""), sg.set_label("Start"), stick()))
    nb.append_page(sb, Gtk.Label(label="Stopwatch"))
    # alarms
    alarms = _load("alarms.json", []); albox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=18); al = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); albox.pack_start(al, True, True, 0)
    ar = Gtk.Box(spacing=6); hh = Gtk.SpinButton.new_with_range(0, 23, 1); hh.set_value(7); mm = Gtk.SpinButton.new_with_range(0, 59, 1); lab = Gtk.Entry(); lab.set_placeholder_text("Label"); addal = Gtk.Button(label="Add alarm"); [ar.pack_start(x, False, False, 0) for x in (Gtk.Label(label="Hour"), hh, Gtk.Label(label="Minute"), mm)]; ar.pack_start(lab, True, True, 0); ar.pack_start(addal, False, False, 0); albox.pack_end(ar, False, False, 0)
    def alrebuild():
        for c in al.get_children(): al.remove(c)
        if not alarms: al.pack_start(Gtk.Label(label="No alarms. Alarms ring while Clock is open.", xalign=0), False, False, 0)
        for a in alarms:
            r = Gtk.Box(spacing=8); r.pack_start(Gtk.Label(label=f"{a['h']:02d}:{a['m']:02d}   {a.get('label', '')}", xalign=0), True, True, 0); x = Gtk.Button(label="Delete"); x.connect("clicked", lambda _, a=a: (alarms.remove(a), _save("alarms.json", alarms), alrebuild())); r.pack_end(x, False, False, 0); al.pack_start(r, False, False, 0)
        al.show_all()
    addal.connect("clicked", lambda *_: (alarms.append(dict(h=int(hh.get_value()), m=int(mm.get_value()), label=lab.get_text())), _save("alarms.json", alarms), alrebuild()))
    fired = set()
    def alcheck():
        n = datetime.datetime.now(); key = n.strftime("%Y%m%d%H%M")
        for a in alarms:
            if a["h"] == n.hour and a["m"] == n.minute and (key, a["h"], a["m"]) not in fired: fired.add((key, a["h"], a["m"])); notify("Alarm", a.get("label") or f"It's {n.strftime('%-I:%M %p')}.")
        return True
    GLib.timeout_add_seconds(5, alcheck); alrebuild(); nb.append_page(albox, Gtk.Label(label="Alarms")); run(w)

# ---------------------------------------------------------------- Weather (Open-Meteo: free, no key, no account)
CODES = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Freezing fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Showers", 81: "Showers", 82: "Violent showers", 85: "Snow showers", 86: "Snow showers", 95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail"}
ICONS = {0: "weather-clear", 1: "weather-few-clouds", 2: "weather-few-clouds", 3: "weather-overcast", 45: "weather-fog", 48: "weather-fog", 95: "weather-storm", 96: "weather-storm", 99: "weather-storm"}
def _wicon(c):
    if c in ICONS: return ICONS[c]
    if 71 <= c <= 77 or c in (85, 86): return "weather-snow"
    return "weather-showers"
def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mercury-Weather/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r: return json.loads(r.read().decode())
def weather():
    w = window("Weather", 760, 560, "weather-few-clouds"); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18); w.add(o)
    top = Gtk.Box(spacing=6); city = Gtk.Entry(); city.set_placeholder_text("City"); units = Gtk.ComboBoxText(); [units.append_text(u) for u in ("°C", "°F")]; st = _load("weather.json", {"city": "", "unit": 0}); units.set_active(st.get("unit", 0)); city.set_text(st.get("city", ""))
    gob = Gtk.Button(label="Show weather"); top.pack_start(city, True, True, 0); top.pack_start(units, False, False, 0); top.pack_start(gob, False, False, 0); o.pack_start(top, False, False, 0)
    head = Gtk.Box(spacing=16); icon = Gtk.Image(); icon.set_pixel_size(96); now = Gtk.Label(xalign=0); head.pack_start(icon, False, False, 0); head.pack_start(now, False, False, 0); o.pack_start(head, False, False, 0)
    days = Gtk.Box(spacing=8, homogeneous=True); o.pack_start(days, False, False, 0); status = Gtk.Label(xalign=0); status.get_style_context().add_class("dim-label"); o.pack_end(status, False, False, 0)
    def fetch(*_):
        q = city.get_text().strip()
        if not q: status.set_text("Type a city, like London or Tokyo."); return
        f = units.get_active() == 1; _save("weather.json", {"city": q, "unit": units.get_active()}); status.set_text("Asking Open-Meteo…")
        def work():
            g = _get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(q))
            if not g.get("results"): return ("nf", q)
            r = g["results"][0]
            fc = _get(f"https://api.open-meteo.com/v1/forecast?latitude={r['latitude']}&longitude={r['longitude']}&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code&daily=weather_code,temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=6" + ("&temperature_unit=fahrenheit&wind_speed_unit=mph" if f else ""))
            return ("ok", r, fc)
        def done(res):
            if res[0] == "nf": status.set_text(f"Open-Meteo doesn't know a place called {res[1]}."); return
            _, r, fc = res; c = fc["current"]; u = fc["current_units"]; code = int(c["weather_code"]); icon.set_from_icon_name(_wicon(code), Gtk.IconSize.DIALOG)
            now.set_markup(f"<span font_size='{40 * 1024}' weight='300'>{round(c['temperature_2m'])}{u['temperature_2m']}</span>\n<b>{CODES.get(code, 'Weather')}</b> in {GLib.markup_escape_text(r['name'])}, {GLib.markup_escape_text(r.get('country', ''))}\nFeels like {round(c['apparent_temperature'])}{u['apparent_temperature']} · humidity {c['relative_humidity_2m']}% · wind {round(c['wind_speed_10m'])} {u['wind_speed_10m']}")
            for ch in days.get_children(): days.remove(ch)
            d = fc["daily"]
            for i, day in enumerate(d["time"]):
                b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); b.get_style_context().add_class("aq-glass"); b.set_border_width(8)
                b.pack_start(Gtk.Label(label="Today" if i == 0 else datetime.date.fromisoformat(day).strftime("%a")), False, False, 0); im = Gtk.Image.new_from_icon_name(_wicon(int(d["weather_code"][i])), Gtk.IconSize.DND); b.pack_start(im, False, False, 0)
                b.pack_start(Gtk.Label(label=f"{round(d['temperature_2m_max'][i])}° / {round(d['temperature_2m_min'][i])}°"), False, False, 0); days.pack_start(b, True, True, 0)
            days.show_all(); status.set_text(f"Live data from Open-Meteo, updated {datetime.datetime.now().strftime('%-I:%M %p')}.")
        def safe():
            try: return work()
            except Exception as e: return ("err", e)
        run_async(safe, lambda r: status.set_text(f"Couldn't reach Open-Meteo: {r[1]}") if r[0] == "err" else done(r))
    gob.connect("clicked", fetch); city.connect("activate", fetch)
    if st.get("city"): GLib.idle_add(lambda: (fetch(), False)[1])
    run(w)

# ---------------------------------------------------------------- Paint
def paint():
    w = window("Paint", 1100, 760, "applications-graphics"); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o)
    bar = Gtk.Box(spacing=6, margin=6); col = Gtk.ColorButton(); rgba = Gdk.RGBA(); rgba.parse("#7fb4ff"); col.set_rgba(rgba); size = Gtk.SpinButton.new_with_range(1, 120, 1); size.set_value(8)
    tool = Gtk.ComboBoxText(); [tool.append_text(t) for t in ("Brush", "Eraser", "Line", "Rectangle", "Ellipse")]; tool.set_active(0)
    bnew, bopen, bsave, bundo = (Gtk.Button(label=x) for x in ("New", "Open", "Save", "Undo"))
    for x in (bnew, bopen, bsave, bundo, Gtk.Label(label="Tool"), tool, Gtk.Label(label="Colour"), col, Gtk.Label(label="Size"), size): bar.pack_start(x, False, False, 0)
    o.pack_start(bar, False, False, 0); area = Gtk.DrawingArea(); area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.POINTER_MOTION_MASK); o.pack_start(area, True, True, 0)
    P = {"surf": None, "undo": [], "last": None, "start": None, "path": None}
    def ensure(wd, ht):
        s = P["surf"]
        if s and s.get_width() >= wd and s.get_height() >= ht: return
        n = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(wd, s.get_width() if s else 0), max(ht, s.get_height() if s else 0)); cr = cairo.Context(n); cr.set_source_rgb(1, 1, 1); cr.paint()
        if s: cr.set_source_surface(s, 0, 0); cr.paint()
        P["surf"] = n
    def snapshot():
        s = P["surf"]; c = cairo.ImageSurface(cairo.FORMAT_ARGB32, s.get_width(), s.get_height()); cr = cairo.Context(c); cr.set_source_surface(s, 0, 0); cr.paint(); P["undo"].append(c); P["undo"][:] = P["undo"][-30:]
    def draw(wd, cr):
        ensure(wd.get_allocated_width(), wd.get_allocated_height()); cr.set_source_surface(P["surf"], 0, 0); cr.paint()
        if P["start"] and P["last"] and tool.get_active_text() in ("Line", "Rectangle", "Ellipse"): shape(cr, P["start"], P["last"])
        return False
    def pen(cr):
        c = col.get_rgba(); cr.set_source_rgba(c.red, c.green, c.blue, 1); cr.set_line_width(size.get_value()); cr.set_line_cap(cairo.LINE_CAP_ROUND); cr.set_line_join(cairo.LINE_JOIN_ROUND)
    def shape(cr, a, b):
        pen(cr); t = tool.get_active_text()
        if t == "Line": cr.move_to(*a); cr.line_to(*b)
        elif t == "Rectangle": cr.rectangle(min(a[0], b[0]), min(a[1], b[1]), abs(b[0] - a[0]), abs(b[1] - a[1]))
        else:
            cx, cy, rx, ry = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, max(1, abs(b[0] - a[0]) / 2), max(1, abs(b[1] - a[1]) / 2); cr.save(); cr.translate(cx, cy); cr.scale(rx, ry); cr.arc(0, 0, 1, 0, 2 * math.pi); cr.restore()
        cr.stroke()
    def press(wd, e):
        snapshot(); P["last"] = P["start"] = (e.x, e.y)
        if tool.get_active_text() in ("Brush", "Eraser"): stroke(e.x, e.y)
    def stroke(x, y):
        cr = cairo.Context(P["surf"]); pen(cr)
        if tool.get_active_text() == "Eraser": cr.set_source_rgb(1, 1, 1)
        cr.move_to(*P["last"]); cr.line_to(x, y); cr.stroke(); P["last"] = (x, y); area.queue_draw()
    def motion(wd, e):
        if not P["start"]: return
        if tool.get_active_text() in ("Brush", "Eraser"): stroke(e.x, e.y)
        else: P["last"] = (e.x, e.y); area.queue_draw()
    def release(wd, e):
        if P["start"] and tool.get_active_text() in ("Line", "Rectangle", "Ellipse"): shape(cairo.Context(P["surf"]), P["start"], (e.x, e.y))
        P["start"] = P["last"] = None; area.queue_draw()
    area.connect("draw", draw); area.connect("button-press-event", press); area.connect("motion-notify-event", motion); area.connect("button-release-event", release)
    def undo(*_):
        if P["undo"]: P["surf"] = P["undo"].pop(); area.queue_draw()
    def new(*_): snapshot(); cr = cairo.Context(P["surf"]); cr.set_source_rgb(1, 1, 1); cr.paint(); P["path"] = None; w.set_title("Paint"); area.queue_draw()
    def save(*_):
        p = P["path"]
        if not p:
            d = Gtk.FileChooserDialog(title="Save picture", transient_for=w, action=Gtk.FileChooserAction.SAVE); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK); d.set_do_overwrite_confirmation(True); d.set_current_folder(os.path.expanduser("~/Pictures")); d.set_current_name("Drawing.png")
            r = d.run(); p = d.get_filename(); d.destroy()
            if r != Gtk.ResponseType.OK or not p: return
            if not p.lower().endswith(".png"): p += ".png"
        wd, ht = area.get_allocated_width(), area.get_allocated_height(); out = cairo.ImageSurface(cairo.FORMAT_RGB24, wd, ht); cr = cairo.Context(out); cr.set_source_surface(P["surf"], 0, 0); cr.paint()
        try: out.write_to_png(p); P["path"] = p; w.set_title(f"Paint — {os.path.basename(p)}")
        except (OSError, cairo.Error) as e: error(w, "Couldn't save the picture.", str(e))
    def openf(*_):
        d = Gtk.FileChooserDialog(title="Open picture", transient_for=w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK); f = Gtk.FileFilter(); f.add_pixbuf_formats(); d.add_filter(f)
        r = d.run(); p = d.get_filename(); d.destroy()
        if r != Gtk.ResponseType.OK or not p: return
        try: pb = GdkPixbuf.Pixbuf.new_from_file(p)
        except GLib.Error as e: error(w, "Couldn't open that picture.", e.message); return
        snapshot(); ensure(pb.get_width(), pb.get_height()); cr = cairo.Context(P["surf"]); cr.set_source_rgb(1, 1, 1); cr.paint(); Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0); cr.paint(); P["path"] = p if p.lower().endswith(".png") else None; area.queue_draw()
    bundo.connect("clicked", undo); bnew.connect("clicked", new); bsave.connect("clicked", save); bopen.connect("clicked", openf)
    w.connect("key-press-event", lambda _w, e: (undo(), True)[1] if e.keyval == Gdk.KEY_z and e.state & Gdk.ModifierType.CONTROL_MASK else (save(), True)[1] if e.keyval == Gdk.KEY_s and e.state & Gdk.ModifierType.CONTROL_MASK else False)
    run(w)

# ---------------------------------------------------------------- Sticky Notes
def notes():
    items = _load("sticky-notes.json", []) or [{"text": "", "x": 120, "y": 120}]; wins = []
    def persist(*_):
        out = []
        for win, buf in wins:
            if win.get_window() is None: continue
            x, y = win.get_position(); out.append({"text": buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False), "x": x, "y": y})
        _save("sticky-notes.json", out)
    def make(n):
        win = Gtk.Window(title="Sticky note"); win.set_default_size(280, 260); win.move(n.get("x", 120), n.get("y", 120)); win.set_icon_name("accessories-text-editor")
        from trident import aquatica as AQ
        AQ.install(); AQ.glass_window(win)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); bar = Gtk.Box(spacing=4, margin=4); add = Gtk.Button(label="+"); dele = Gtk.Button(label="Delete"); bar.pack_start(add, False, False, 0); bar.pack_end(dele, False, False, 0); box.pack_start(bar, False, False, 0)
        tv = Gtk.TextView(); tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR); tv.set_left_margin(10); tv.set_right_margin(10); tv.set_top_margin(6); buf = tv.get_buffer(); buf.set_text(n.get("text", "")); box.pack_start(scrolled(tv), True, True, 0); win.add(box)
        pend = [None]
        def later(*_):
            if pend[0]: GLib.source_remove(pend[0])
            pend[0] = GLib.timeout_add(600, lambda: (persist(), pend.__setitem__(0, None), False)[-1])
        buf.connect("changed", later); win.connect("configure-event", lambda *_: (later(), False)[1])
        add.connect("clicked", lambda *_: (make({"text": "", "x": n.get("x", 120) + 40, "y": n.get("y", 120) + 40}), persist()))
        def delete(*_):
            if buf.get_char_count() == 0 or confirm(win, "Delete this note?", "", "Delete"):
                wins[:] = [p for p in wins if p[0] is not win]; win.destroy(); persist()
                if not wins: Gtk.main_quit()
        dele.connect("clicked", delete); win.connect("delete-event", lambda *_: (persist(), Gtk.main_quit(), False)[-1]); wins.append((win, buf)); win.show_all()
    for n in items: make(n)
    Gtk.main()

# ---------------------------------------------------------------- Music (plays through mpv)
AUDIO = (".mp3", ".flac", ".ogg", ".opus", ".m4a", ".wav", ".aac", ".wma")
def music():
    w = window("Music", 900, 600, "multimedia-audio-player"); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=10); w.add(o)
    top = Gtk.Box(spacing=6); folder = Gtk.FileChooserButton(title="Music folder", action=Gtk.FileChooserAction.SELECT_FOLDER); folder.set_current_folder(os.path.expanduser("~/Music")); top.pack_start(Gtk.Label(label="Folder"), False, False, 0); top.pack_start(folder, True, True, 0); o.pack_start(top, False, False, 0)
    view, store = tree(["Title", "Folder"]); o.pack_start(scrolled(view), True, True, 0)
    now = Gtk.Label(xalign=0); ctl = Gtk.Box(spacing=6); prev_, play, next_ = Gtk.Button(label="Previous"), Gtk.Button(label="Play"), Gtk.Button(label="Next"); vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1); vol.set_value(80); vol.set_size_request(160, -1)
    for x in (prev_, play, next_): ctl.pack_start(x, False, False, 0)
    ctl.pack_start(now, True, True, 8); ctl.pack_end(vol, False, False, 0); ctl.pack_end(Gtk.Label(label="Volume"), False, False, 0); o.pack_start(ctl, False, False, 0)
    M = {"files": [], "i": -1, "proc": None, "paused": False, "sock": os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), f"mercury-music-{os.getpid()}.sock")}
    def scan(*_):
        store.clear(); M["files"] = []; root = folder.get_filename() or os.path.expanduser("~/Music")
        for dp, dns, fns in os.walk(root):
            for f in sorted(fns):
                if f.lower().endswith(AUDIO): M["files"].append(os.path.join(dp, f)); store.append([os.path.splitext(f)[0], os.path.relpath(dp, root)])
        now.set_text(f"{len(M['files'])} songs" if M["files"] else "No songs in this folder. Choose another folder above.")
    def ipc(cmd):
        try:
            import socket
            s = socket.socket(socket.AF_UNIX); s.settimeout(1); s.connect(M["sock"]); s.sendall((json.dumps({"command": cmd}) + "\n").encode()); s.close()
        except OSError: pass
    def stop():
        if M["proc"] and M["proc"].poll() is None: M["proc"].terminate()
        M["proc"] = None
    def start(i):
        if not M["files"]: return
        stop(); M["i"] = i % len(M["files"]); f = M["files"][M["i"]]; M["paused"] = False; play.set_label("Pause")
        try: M["proc"] = subprocess.Popen(["mpv", "--no-video", "--really-quiet", f"--volume={int(vol.get_value())}", f"--input-ipc-server={M['sock']}", f], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError: error(w, "Music needs mpv, which isn't installed."); return
        now.set_text("Playing: " + os.path.basename(f)); view.get_selection().select_path(Gtk.TreePath(M["i"]))
    def watch():
        if M["proc"] and M["proc"].poll() is not None and not M["paused"]: M["proc"] = None; start(M["i"] + 1)
        return True
    def toggle(*_):
        if M["proc"] is None: start(max(M["i"], 0) if not view.get_selection().get_selected()[1] else store.get_path(view.get_selection().get_selected()[1]).get_indices()[0]); return
        M["paused"] = not M["paused"]; ipc(["set_property", "pause", M["paused"]]); play.set_label("Play" if M["paused"] else "Pause")
    play.connect("clicked", toggle); next_.connect("clicked", lambda *_: start(M["i"] + 1)); prev_.connect("clicked", lambda *_: start(M["i"] - 1))
    view.connect("row-activated", lambda v, p, c: start(p.get_indices()[0])); vol.connect("value-changed", lambda s: ipc(["set_property", "volume", int(s.get_value())])); folder.connect("file-set", scan)
    w.connect("destroy", lambda *_: stop()); GLib.timeout_add(700, watch); scan(); run(w)

# ---------------------------------------------------------------- Snake
def snake():
    w = window("Snake", 640, 700, "applications-games"); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); score = Gtk.Label(); o.pack_start(score, False, False, 6); area = Gtk.DrawingArea(); area.set_size_request(600, 600); o.pack_start(area, True, True, 0)
    N = 24; G = {}; best = _load("snake.json", {"best": 0})
    def reset():
        G.update(body=[(12, 12), (11, 12), (10, 12)], dir=(1, 0), next=(1, 0), food=None, alive=True, score=0, paused=False); place(); upd()
    def place():
        free = [(x, y) for x in range(N) for y in range(N) if (x, y) not in G["body"]]; G["food"] = random.choice(free)
    def upd(): score.set_markup(f"<b>Score {G['score']}</b>   best {best['best']}   <span foreground='#a9adb7'>arrows to steer · space to pause · Enter for a new game</span>")
    def step():
        if not G["alive"] or G["paused"]: return True
        G["dir"] = G["next"]; hx, hy = G["body"][0]; nh = ((hx + G["dir"][0]) % N, (hy + G["dir"][1]) % N)
        if nh in G["body"][:-1]:
            G["alive"] = False
            if G["score"] > best["best"]: best["best"] = G["score"]; _save("snake.json", best)
            upd(); area.queue_draw(); return True
        G["body"].insert(0, nh)
        if nh == G["food"]: G["score"] += 1; place(); upd()
        else: G["body"].pop()
        area.queue_draw(); return True
    def draw(wd, cr):
        W, H = wd.get_allocated_width(), wd.get_allocated_height(); c = min(W, H) / N; ox, oy = (W - c * N) / 2, (H - c * N) / 2
        cr.set_source_rgba(1, 1, 1, .04); cr.rectangle(ox, oy, c * N, c * N); cr.fill()
        fx, fy = G["food"]; cr.set_source_rgb(1, .45, .45); cr.arc(ox + (fx + .5) * c, oy + (fy + .5) * c, c * .38, 0, 2 * math.pi); cr.fill()
        for i, (x, y) in enumerate(G["body"]):
            k = 1 - i / max(len(G["body"]), 1) * .55; cr.set_source_rgb(.5 * k + .3, .7 * k + .2, 1 * k); cr.rectangle(ox + x * c + 1, oy + y * c + 1, c - 2, c - 2); cr.fill()
        if not G["alive"]:
            cr.set_source_rgba(0, 0, 0, .55); cr.paint(); cr.set_source_rgb(1, 1, 1); cr.select_font_face("Mercury UI"); cr.set_font_size(34); t = f"Game over · {G['score']}"; e = cr.text_extents(t); cr.move_to((W - e.width) / 2, H / 2); cr.show_text(t)
        return False
    def key(_w, e):
        d = {Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1), Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_w: (0, -1), Gdk.KEY_s: (0, 1), Gdk.KEY_a: (-1, 0), Gdk.KEY_d: (1, 0)}.get(e.keyval)
        if d and (d[0] + G["dir"][0], d[1] + G["dir"][1]) != (0, 0): G["next"] = d; return True
        if e.keyval == Gdk.KEY_space: G["paused"] = not G["paused"]; return True
        if e.keyval == Gdk.KEY_Return: reset(); return True
        return False
    area.connect("draw", draw); w.connect("key-press-event", key); reset(); GLib.timeout_add(110, step); run(w)
APPS = {"clock": clock, "weather": weather, "paint": paint, "notes": notes, "music": music, "snake": snake}
if __name__ == "__main__":
    APPS.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print("apps:", ", ".join(APPS)))()
