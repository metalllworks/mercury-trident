"""Text-only Mercury apps: the same everyday tools as the desktop, drawn with curses for Text-Only mode.
`apps` opens the menu; `open files`, `open task manager`... open one directly when there's no desktop."""
import ast, curses, datetime, json, operator, os, shutil, signal, subprocess, time, urllib.parse, urllib.request

def _run(cmd, **kw):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=kw.pop("timeout", 20), **kw)
    except (OSError, subprocess.TimeoutExpired) as e: return subprocess.CompletedProcess(cmd, 1, "", str(e))
def _outside(fn):
    """Leaves curses to run a full-screen program (nano, nmtui, an install), then comes back."""
    curses.def_prog_mode(); curses.endwin()
    try: fn()
    finally: curses.reset_prog_mode(); curses.curs_set(0)

class UI:
    def __init__(self, scr):
        self.s = scr; curses.curs_set(0); curses.use_default_colors()
        for i, (fg, bg) in enumerate(((curses.COLOR_WHITE, -1), (curses.COLOR_BLACK, curses.COLOR_WHITE), (curses.COLOR_CYAN, -1), (curses.COLOR_YELLOW, -1), (curses.COLOR_RED, -1)), 1): curses.init_pair(i, fg, bg)
        self.s.keypad(True)
    def frame(self, title, hint=""):
        s = self.s; s.erase(); h, w = s.getmaxyx()
        s.addnstr(0, 0, f" Mercury  ·  {title} ".ljust(w), w, curses.color_pair(2) | curses.A_BOLD)
        if hint: s.addnstr(h - 1, 0, (" " + hint).ljust(w - 1), w - 1, curses.color_pair(2))
        return h, w
    def say(self, title, text, wait=True):
        h, w = self.frame(title, "Any key to go back" if wait else "")
        for i, line in enumerate(text.splitlines()[: h - 3]): self.s.addnstr(2 + i, 2, line, w - 4)
        self.s.refresh()
        if wait: self.s.getch()
    def ask(self, title, question, default=""):
        h, w = self.frame(title, "Enter to confirm · Esc to cancel"); self.s.addnstr(2, 2, question, w - 4); curses.curs_set(1)
        buf = list(default)
        while True:
            self.s.move(4, 2); self.s.clrtoeol(); self.s.addnstr(4, 2, "> " + "".join(buf), w - 4); self.s.refresh(); k = self.s.get_wch()
            if k in ("\n", "\r", curses.KEY_ENTER): curses.curs_set(0); return "".join(buf)
            if k == "\x1b": curses.curs_set(0); return None
            if k in (curses.KEY_BACKSPACE, "\x7f", "\b"): buf = buf[:-1]
            elif isinstance(k, str) and k.isprintable(): buf.append(k)
    def menu(self, title, items, hint="Up/Down · Enter to open · q or Esc to go back", sel=0, header=None):
        """items: list of labels. Returns the chosen index, or None."""
        top = 0
        while True:
            h, w = self.frame(title, hint); y0 = 2
            if header: self.s.addnstr(2, 2, header, w - 4, curses.color_pair(3)); y0 = 4
            view = h - y0 - 2
            if sel < top: top = sel
            if sel >= top + view: top = sel - view + 1
            for i, it in enumerate(items[top: top + view]):
                attr = curses.color_pair(2) if top + i == sel else 0
                self.s.addnstr(y0 + i, 2, (" " + it).ljust(w - 4), w - 4, attr)
            if not items: self.s.addnstr(y0, 2, "(nothing here)", w - 4)
            self.s.refresh(); k = self.s.getch()
            if k in (curses.KEY_UP, ord("k")) and sel > 0: sel -= 1
            elif k in (curses.KEY_DOWN, ord("j")) and sel < len(items) - 1: sel += 1
            elif k == curses.KEY_PPAGE: sel = max(0, sel - view)
            elif k == curses.KEY_NPAGE: sel = min(len(items) - 1, sel + view)
            elif k in (10, 13, curses.KEY_ENTER, curses.KEY_RIGHT) and items: return sel
            elif k in (27, ord("q"), curses.KEY_LEFT): return None
            elif 32 < k < 127: return ("key", chr(k), sel)

# ---------------------------------------------------------------- apps
def files(ui, start=None):
    cwd = start or os.path.expanduser("~"); sel = 0; clip = None
    while True:
        try: names = sorted(os.listdir(cwd), key=lambda n: (not os.path.isdir(os.path.join(cwd, n)), n.lower()))
        except OSError as e: ui.say("Files", f"Can't open {cwd}: {e.strerror}"); cwd = os.path.dirname(cwd) or "/"; continue
        names = [n for n in names if not n.startswith(".")]
        labels = [".."] + [(n + "/") if os.path.isdir(os.path.join(cwd, n)) else n for n in names]
        r = ui.menu("Files", labels, "Enter open · c copy · x cut · v paste · r rename · d recycle · n new folder · i info · q back", sel=min(sel, len(labels) - 1), header=cwd)
        if r is None: return
        key, idx = (r[1], r[2]) if isinstance(r, tuple) else (None, r); sel = idx
        p = os.path.dirname(cwd) if idx == 0 else os.path.join(cwd, names[idx - 1])
        if key is None:
            if os.path.isdir(p): cwd, sel = p, 0
            else: _outside(lambda: subprocess.call(["nano", p] if _is_text(p) else ["less", p]))
        elif key == "c" and idx: clip = ("copy", p)
        elif key == "x" and idx: clip = ("move", p)
        elif key == "v" and clip:
            op, src = clip; dst = os.path.join(cwd, os.path.basename(src))
            try:
                if os.path.exists(dst): ui.say("Files", f"{os.path.basename(dst)} is already here."); continue
                (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, dst) if op == "copy" else shutil.move(src, dst); clip = None if op == "move" else clip
            except OSError as e: ui.say("Files", f"That didn't work: {e.strerror}")
        elif key == "r" and idx:
            n = ui.ask("Files", f"New name for {os.path.basename(p)}:", os.path.basename(p))
            if n and "/" not in n:
                try: os.rename(p, os.path.join(cwd, n))
                except OSError as e: ui.say("Files", f"That didn't work: {e.strerror}")
        elif key == "d" and idx:
            if ui.ask("Files", f"Move {os.path.basename(p)} to the recycle bin? Type yes:") == "yes":
                from . import tiers
                try: tiers.trash(p)
                except OSError as e: ui.say("Files", f"That didn't work: {e.strerror}")
        elif key == "n":
            n = ui.ask("Files", "Name of the new folder:")
            if n and "/" not in n:
                try: os.mkdir(os.path.join(cwd, n))
                except OSError as e: ui.say("Files", f"That didn't work: {e.strerror}")
        elif key == "i" and idx:
            st = os.lstat(p); ui.say("Files", f"{p}\n\nSize: {st.st_size:,} bytes\nModified: {datetime.datetime.fromtimestamp(st.st_mtime):%c}\nPermissions: {oct(st.st_mode)[-3:]}")
def _is_text(p):
    try:
        with open(p, "rb") as f: return b"\x00" not in f.read(4096)
    except OSError: return False

def tasks(ui):
    sel = 0; freq = {}
    while True:
        procs = []; hz = os.sysconf("SC_CLK_TCK"); mem_total = 1
        try: mem_total = int(open("/proc/meminfo").readline().split()[1])
        except (OSError, ValueError, IndexError): pass
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                st = open(f"/proc/{pid}/stat").read(); name = st[st.index("(") + 1: st.rindex(")")]; f = st[st.rindex(")") + 2:].split()
                t = int(f[11]) + int(f[12]); rss = int(f[21]) * 4; state = f[0]
                cpu = (t - freq.get(pid, t)) / hz * 100 / max(1, os.cpu_count()) / 1.0; freq[pid] = t
                procs.append((cpu, rss, int(pid), name, state))
            except (OSError, ValueError, IndexError): continue
        procs.sort(reverse=True)
        labels = [f"{p[2]:>7}  {p[3][:28]:<28} {p[0]:5.1f}% CPU  {p[1] / 1024:8.1f} MB  {'frozen' if p[4] == 'T' else ''}" for p in procs]
        ui.s.timeout(2000); r = ui.menu("Task Manager", labels, "e end · f freeze · u unfreeze · k force end · q back (refreshes every 2 s)", sel=min(sel, max(0, len(labels) - 1)), header=f"{len(procs)} processes · memory {mem_total // 1024} MB total"); ui.s.timeout(-1)
        if r is None: return
        if isinstance(r, tuple):
            key, sel = r[1], r[2]; pid = procs[sel][2]
            sig = {"e": signal.SIGTERM, "f": signal.SIGSTOP, "u": signal.SIGCONT, "k": signal.SIGKILL}.get(key)
            if sig:
                try: os.kill(pid, sig)
                except PermissionError: ui.say("Task Manager", f"{procs[sel][3]} belongs to another user. Use: limitless end {pid}")
                except ProcessLookupError: pass
        else: sel = r

def settings(ui):
    while True:
        r = ui.menu("Settings", ["Wi-Fi and network", "Sound volume", "Time zone", "Set time automatically", "Check for updates", "Restart", "Shut down"])
        if r is None or isinstance(r, tuple): return
        if r == 0: _outside(lambda: subprocess.call(["nmtui"]))
        elif r == 1:
            v = ui.ask("Settings", "Volume in percent (0-100):")
            if v and v.isdigit(): _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{min(100, int(v))}%"])
        elif r == 2:
            cur = _run(["timedatectl", "show", "-p", "Timezone", "--value"]).stdout.strip(); z = ui.ask("Settings", f"Time zone (now {cur}). Type one like Europe/Paris or America/Chicago:", cur)
            if z: _outside(lambda: subprocess.call(["sudo", "timedatectl", "set-timezone", z]))
        elif r == 3: _outside(lambda: subprocess.call(["sudo", "timedatectl", "set-ntp", "true"]))
        elif r == 4: _outside(lambda: subprocess.call(["mercury", "-c", "update system"]))
        elif r == 5 and ui.ask("Settings", "Restart now? Type yes:") == "yes": _run(["systemctl", "reboot"])
        elif r == 6 and ui.ask("Settings", "Shut down now? Type yes:") == "yes": _run(["systemctl", "poweroff"])

def store(ui):
    while True:
        q = ui.ask("App Store", "Search for an app (Enter on empty to go back):")
        if not q: return
        res = []
        r = _run(["apt-cache", "search", "--names-only", q]); res += [("apt", l.split(" - ")[0], l) for l in r.stdout.splitlines()[:25]]
        if shutil.which("flatpak"):
            r = _run(["flatpak", "search", "--columns=application,name,description", q], timeout=30); res += [("flatpak", l.split("\t")[0], "Flathub: " + l.replace("\t", " - ")) for l in r.stdout.splitlines()[:15] if "\t" in l]
        i = ui.menu("App Store", [x[2][:100] for x in res], "Enter to install · q back")
        if i is None or isinstance(i, tuple): continue
        _outside(lambda: (subprocess.call(["mercury", "-c", f"install {res[i][1]}"]), input("\nPress Enter to go back to the store.")))

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.FloorDiv: operator.floordiv}
def calc_eval(expr):
    """Arithmetic only: numbers and + - * / // % ** ( ). Nothing else is evaluated."""
    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            if isinstance(n.op, ast.Pow) and abs(ev(n.right)) > 1000: raise ValueError("That exponent is too big.")
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS: return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("Only numbers and + - × ÷ ^ % ( ) work here.")
    return ev(ast.parse(expr.replace("^", "**").replace("×", "*").replace("÷", "/"), mode="eval"))
def calculator(ui):
    hist = []
    while True:
        e = ui.ask("Calculator", "\n  ".join(hist[-8:] + ["Type a sum (Esc to go back):"]))
        if e is None: return
        try: v = calc_eval(e); hist.append(f"{e} = {v:g}" if isinstance(v, float) else f"{e} = {v}")
        except (ValueError, SyntaxError, ZeroDivisionError, OverflowError) as ex: hist.append(f"{e}: {ex}")

def clock(ui):
    ui.s.timeout(500)
    while True:
        n = datetime.datetime.now(); h, w = ui.frame("Clock", "t timer · q back")
        big = n.strftime("%-I:%M:%S %p"); ui.s.addnstr(h // 2 - 1, max(0, (w - len(big)) // 2), big, w, curses.A_BOLD); d = n.strftime("%A, %B %-d, %Y"); ui.s.addnstr(h // 2 + 1, max(0, (w - len(d)) // 2), d, w)
        ui.s.refresh(); k = ui.s.getch()
        if k in (ord("q"), 27): ui.s.timeout(-1); return
        if k == ord("t"):
            ui.s.timeout(-1); m = ui.ask("Clock", "Timer length in minutes:")
            if m and m.replace(".", "", 1).isdigit():
                end = time.monotonic() + float(m) * 60; ui.s.timeout(300)
                while True:
                    left = end - time.monotonic(); h, w = ui.frame("Timer", "q stop")
                    t = f"{int(max(0, left)) // 60:02d}:{int(max(0, left)) % 60:02d}" if left > 0 else "Done!"; ui.s.addnstr(h // 2, max(0, (w - len(t)) // 2), t, w, curses.A_BOLD); ui.s.refresh()
                    if left <= 0: curses.flash(); ui.s.timeout(-1); ui.s.getch(); break
                    if ui.s.getch() in (ord("q"), 27): break
            ui.s.timeout(500)

def weather(ui):
    city = ui.ask("Weather", "City:")
    if not city: return
    try:
        get = lambda u: json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mercury-Weather/1.0"}), timeout=15).read())
        g = get("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(city))
        if not g.get("results"): ui.say("Weather", f"Open-Meteo doesn't know a place called {city}."); return
        r = g["results"][0]; f = get(f"https://api.open-meteo.com/v1/forecast?latitude={r['latitude']}&longitude={r['longitude']}&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m&daily=temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=5")
        c = f["current"]; d = f["daily"]
        lines = [f"{r['name']}, {r.get('country', '')}", "", f"Now: {c['temperature_2m']}°C, feels like {c['apparent_temperature']}°C", f"Humidity {c['relative_humidity_2m']}%, wind {c['wind_speed_10m']} km/h", ""]
        lines += [f"{datetime.date.fromisoformat(t):%a %b %-d}:  {hi}° / {lo}°" for t, hi, lo in zip(d["time"], d["temperature_2m_max"], d["temperature_2m_min"])]
        ui.say("Weather", "\n".join(lines))
    except Exception as e: ui.say("Weather", f"Couldn't reach Open-Meteo: {e}")

APPS = {"files": files, "file manager": files, "task manager": tasks, "tasks": tasks, "settings": settings, "store": store, "app store": store,
        "application store": store, "calculator": calculator, "clock": clock, "weather": weather}
MENU = [("Files", files), ("Text editor", None), ("Task Manager", tasks), ("Settings", settings), ("App Store", store), ("Calculator", calculator), ("Clock", clock), ("Weather", weather)]
def home(ui):
    while True:
        r = ui.menu("Apps", [n for n, _ in MENU], "Enter to open · q to go back to the Mercury prompt")
        if r is None or isinstance(r, tuple): return
        name, fn = MENU[r]
        if fn: fn(ui)
        else:
            p = ui.ask("Text editor", "File to open or create:", os.path.expanduser("~/Documents/"))
            if p: _outside(lambda: subprocess.call(["nano", os.path.expanduser(p)]))
def run(name=None):
    """Opens the app menu, or one app by name. Returns False when there's no text app by that name."""
    fn = home if name is None else APPS.get(name.lower())
    if fn is None: return False
    os.environ.setdefault("ESCDELAY", "25"); curses.wrapper(lambda scr: fn(UI(scr))); return True
