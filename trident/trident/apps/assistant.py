"""Mercury Assistant: a private, offline AI assistant. The model runs on this computer (llama.cpp, Vulkan on the graphics card
when there is one) and nothing you type leaves it. The model is downloaded once, the first time a mode is used.
Lite, Normal and Max pick the model size from this computer's memory: Max is the largest that fits, Normal one size
down (faster), Lite two sizes down (fastest)."""
import glob, json, math, os, re, subprocess, sys, threading, time, urllib.request
from trident.ui import *
from trident import aquatica as AQ, license as LIC, voice as VOICE

# Qwen2.5 Instruct, Q4_K_M: (size in billions of parameters, GB it needs, Hugging Face repo)
LADDER = [(0.5, 0.6, "bartowski/Qwen2.5-0.5B-Instruct-GGUF"), (1.5, 1.2, "bartowski/Qwen2.5-1.5B-Instruct-GGUF"), (3, 2.1, "bartowski/Qwen2.5-3B-Instruct-GGUF"),
          (7, 4.9, "bartowski/Qwen2.5-7B-Instruct-GGUF"), (14, 9.2, "bartowski/Qwen2.5-14B-Instruct-GGUF"), (32, 20.5, "bartowski/Qwen2.5-32B-Instruct-GGUF"),
          (72, 48.0, "bartowski/Qwen2.5-72B-Instruct-GGUF")]
MODES = ("Lite", "Normal", "Max"); PORT = 8077
CONF = os.path.expanduser("~/.config/mercury/assistant.json")

def vram_gb():
    """Graphics memory: AMD and Intel report it in sysfs, NVIDIA through nvidia-smi."""
    best = 0
    for f in glob.glob("/sys/class/drm/card*/device/mem_info_vram_total"):
        try: best = max(best, int(open(f).read()) / 2**30)
        except (OSError, ValueError): pass
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5).stdout
        best = max([best] + [int(x) / 1024 for x in o.split() if x.isdigit()])
    except (OSError, subprocess.SubprocessError): pass
    return best
def ram_gb():
    for l in open("/proc/meminfo"):
        if l.startswith("MemTotal:"): return int(l.split()[1]) / 2**20
    return 2
def pick(mode, vram=None, ram=None):
    """The model for a mode: Max fits in graphics memory plus half the RAM (layers that don't fit run on the CPU)."""
    vram = vram_gb() if vram is None else vram; ram = ram_gb() if ram is None else ram
    budget = vram + max(0, ram - 3) * 0.5
    top = max([i for i, m in enumerate(LADDER) if m[1] <= budget] or [0])
    return LADDER[max(0, top - (2 - MODES.index(mode)))]
def server_bin():
    b = glob.glob("/usr/lib/mercury/llama/**/llama-server", recursive=True); return b[0] if b else None

class Server:
    """One llama-server for the chosen model, on this computer only (127.0.0.1)."""
    def __init__(self): self.p = None; self.repo = None; self.status = ""
    def start(self, repo, on_status):
        if self.p and self.repo == repo and self.p.poll() is None: return True
        self.stop(); b = server_bin()
        if not b: on_status("Mercury Assistant's engine isn't installed."); return False
        env = dict(os.environ, LD_LIBRARY_PATH=os.path.dirname(b)); self.repo = repo
        local = "/usr/share/mercury/models/qwen2.5-0.5b-instruct-q4_k_m.gguf"   # bundled on the install media
        offline = subprocess.run("nmcli -t -f CONNECTIVITY general status 2>/dev/null", shell=True, capture_output=True, text=True).stdout.strip() not in ("full", "")
        offline = offline or os.environ.get("MERCURY_ASSISTANT_LOCAL") == "1"   # during setup: always the bundled model, never a download
        src = ["-m", local] if os.path.exists(local) and ("0.5B" in repo or offline) else ["-hf", f"{repo}:Q4_K_M"]   # offline, a bigger mode falls back to the bundled model
        self.p = subprocess.Popen([b, *src, "--host", "127.0.0.1", "--port", str(PORT), "-ngl", "999", "-c", "8192", "--jinja"],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        def watch():
            for l in self.p.stdout:
                m = re.search(r"(\d+)%", l)
                if "download" in l.lower() and m: on_status(f"Downloading the model ({m.group(1)}%). This happens once.")
                elif "server is listening" in l or "all slots are idle" in l: on_status("")
        threading.Thread(target=watch, daemon=True).start()
        for _ in range(3600):
            if self.p.poll() is not None: on_status("The model couldn't start. Try a smaller mode."); return False
            try:
                if urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=1).status == 200: return True
            except OSError: pass
            time.sleep(1)
        return False
    def stop(self):
        if self.p and self.p.poll() is None: self.p.terminate()

CSS = b"""
.ma-pill { background: rgba(14,15,19,0.72); border-radius: 26px; border: 1px solid rgba(255,255,255,0.22); box-shadow: inset 0 1px 0 rgba(255,255,255,0.28); padding: 0 16px; }
.ma-entry, .ma-entry:focus { background: transparent; border: none; box-shadow: none; outline: none; font-size: 17px; color: #fff; min-height: 50px; caret-color: #fff; }
.ma-card { background: rgba(14,15,19,0.66); border-radius: 26px; border: 1px solid rgba(255,255,255,0.18); box-shadow: inset 0 1px 0 rgba(255,255,255,0.22); padding: 18px 22px 14px 22px; }
.ma-answer { color: #f5f5f7; font-size: 17px; }
.ma-hint { color: #a9adb7; font-size: 12px; }
"""
W = 460
def calc(q):
    """Sums are answered at once, without the model: "what is 12 * 7", "15% of 80", "2^10". None if q isn't a sum."""
    import ast, operator as O
    t = re.sub(r"^(what\s*(is|'s)|calculate|compute|how much is)\s+", "", q.strip().lower()).rstrip("?=. ")
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", r"\1/100*", t)
    for a, b in ((" plus ", "+"), (" minus ", "-"), (" times ", "*"), (" x ", "*"), ("×", "*"), ("÷", "/"), (" divided by ", "/"), (" over ", "/"), ("^", "**"), (",", "")): t = t.replace(a, b)
    if not re.fullmatch(r"[\d\s.+\-*/()%]+", t) or not re.search(r"\d\s*[-+*/%]", t): return None
    ops = {ast.Add: O.add, ast.Sub: O.sub, ast.Mult: O.mul, ast.Div: O.truediv, ast.Mod: O.mod, ast.Pow: O.pow, ast.FloorDiv: O.floordiv, ast.USub: O.neg, ast.UAdd: O.pos}
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            l, r = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(r) > 200 or abs(l) > 1e6): raise ValueError   # no numbers that take forever
            return ops[type(n.op)](l, r)
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops: return ops[type(n.op)](ev(n.operand))
        raise ValueError
    try: v = ev(ast.parse(t, mode="eval").body)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError): return None
    return f"{v:,.10g}" if isinstance(v, float) else f"{v:,}"
def quick(q):
    """Things the computer can just do, without the model: timers, a screenshot, locking, tiling. Returns what was done, or None."""
    t = q.strip().lower().rstrip(".!?"); run = lambda a: subprocess.Popen(a, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    U = r"(s|sec|secs|seconds?|m|min|mins|minutes?|h|hrs?|hours?)"
    m = re.match(r"(?:set |start )?(?:a )?timer (?:for )?(\d+) ?" + U + "$", t) or re.match(r"remind me in (\d+) ?" + U + r"(?: to (.+))?$", t)
    if m:
        n = int(m.group(1)); secs = n * {"s": 1, "m": 60, "h": 3600}[m.group(2)[0]]; what = m.group(3) if m.re.groups > 2 and m.group(3) else ""
        if not 0 < secs <= 86400: return "Timers can be up to 24 hours."
        tf = os.path.expanduser("~/.cache/mercury/timer"); os.makedirs(os.path.dirname(tf), exist_ok=True); open(tf, "w").write(f"{time.time() + secs}\n{what}")   # the notch counts it down
        run(["sh", "-c", 'sleep "$0"; notify-send -u critical -a "Mercury Assistant" "$1" "$2"', str(secs), "Reminder" if what else "Time's up", what or f"Your {n} {m.group(2)} timer is done."])
        return f"OK, I'll remind you in {n} {m.group(2)}" + (f" to {what}." if what else ".")
    if re.fullmatch(r"(take|grab) (a )?(screenshot|screen shot|picture of (the|my) screen)", t): run(["sh", "-c", "sleep 1.5; /usr/lib/mercury/snip full"]); return "Taking a screenshot. It goes to Pictures/Screenshots and the clipboard."
    if re.fullmatch(r"lock( the| my)?( screen| computer| pc)?", t): run(["dm-tool", "lock"]); return "Locking."
    m = re.fullmatch(r"(?:turn )?(?:tiling|tile windows|tile my windows) ?(on|off)?|turn (on|off) tiling", t)
    if m:
        on = (m.group(1) or m.group(2) or "on") == "on"; p = os.path.expanduser("~/.config/mercury/shell.json")
        try: d = json.load(open(p))
        except (OSError, ValueError): d = {}
        d["tiling"] = on; os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(d, open(p + ".tmp", "w")); os.replace(p + ".tmp", p)
        return f"Tiling is {'on: new windows will share the screen' if on else 'off'}."
    return None
HELP_FILES = ("/usr/share/mercury/help.json", os.path.join(os.path.dirname(__file__), "../../../rootfs/overlay/usr/share/mercury/help.json"))
SUPPORT = "main.doubleplay@gmail.com"
STOP = set("a an the i me my to of in on for and or is it do does how can what why where when which with you your this that be are was get use using mercury isnt dont doesnt cant wont not no working work works broken help please".split())
def _words(t): return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z0-9+#]+", t.lower().replace("'", "").replace("wi-fi", "wifi")) if w not in STOP}
def load_help():
    for f in HELP_FILES:
        try: return json.load(open(f))
        except (OSError, ValueError): pass
    return []
def help_for(q, n=3, entries=None):
    """The guide entries that best match a question: title words count most, then keywords, then the answer text."""
    qw = _words(q); out = []; trouble = bool(re.search(r"n'?t\b|\bnot\b|broken|error|fail|problem|wrong|stuck", q.lower()))
    for e in load_help() if entries is None else entries:
        sc = 3 * len(qw & _words(e["t"])) + 2 * len(qw & _words(e["k"])) + len(qw & _words(e["a"]))
        if sc and trouble and "problem" in e["k"]: sc += 3   # "my key isn't working" wants the fix, not the shop
        if sc: out.append((sc, e))
    out.sort(key=lambda x: -x[0]); return [e for sc, e in out[:n] if sc >= 2]
def help_prompt(q):
    hits = help_for(q)
    guide = "\n".join(f"- {e['t']}: {e['a']}" for e in hits) or "- (nothing in the guide matches this question)"
    return ("Answer like a good support agent: say exactly what to click or type, step by step, in as few words as that takes. "
            "For anything about Mercury, Quicksilver, Cinnabar, Final Edit, Metallitor, Metal, keys or the shop, use only the Mercury guide below; "
            "never invent menus, settings, prices or features. If the guide doesn't cover a Mercury question, say you aren't sure and suggest "
            f"emailing {SUPPORT}. General questions you can answer normally.\n\nMercury guide:\n{guide}")
SETTINGS = {"personalization": "personalization wallpaper theme appearance look", "display": "display screen monitor resolution", "sound": "sound audio volume speakers",
            "network": "network wifi wi-fi internet", "bluetooth": "bluetooth", "devices": "devices printer mouse keyboard", "storage": "storage disk space",
            "applications": "applications apps default apps", "accounts": "accounts users password", "security": "security firewall", "privacy": "privacy camera microphone location",
            "accessibility": "accessibility", "power": "power battery sleep", "updates": "updates update", "assistant": "assistant voice", "datetime": "date time clock timezone",
            "system": "system information about", "activation": "activation key product key", "timemachine": "time machine backup backups", "recovery": "recovery restore point",
            "developer": "developer ssh"}
def open_settings(q):
    """"open wifi settings", "settings for sound", "take me to display settings": opens that Settings page. None if q isn't that."""
    t = q.strip().lower().rstrip(".!?")
    m = re.fullmatch(r"(?:open|show|go to|take me to|launch)?\s*(?:the\s+)?(?:settings\s+(?:for|page for)\s+(.+)|(.+?)\s+settings|settings)", t)
    if not m or not re.match(r"(open|show|go to|take me to|launch|settings)", t): return None
    what = (m.group(1) or m.group(2) or "").strip()
    key = next((k for k, words in SETTINGS.items() if what and (what == k or what in words.split() or what in words)), None) if what else "personalization"
    if key is None: return None
    subprocess.Popen(["trident-settings", "--page", key], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return f"Opening Settings > {key.replace('timemachine', 'Time Machine').replace('datetime', 'Date & Time').capitalize() if key not in ('timemachine', 'datetime') else {'timemachine': 'Time Machine', 'datetime': 'Date & Time'}[key]}."
def markup(t):
    """The model writes light Markdown; show bold as bold and keep the rest as typed."""
    t = GLib.markup_escape_text(t); t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t); t = re.sub(r"(?m)^#{1,4} *(.+)$", r"<b>\1</b>", t); return re.sub(r"`([^`\n]+)`", r"<tt>\1</tt>", t)
class Assistant(Gtk.Window):
    """Like Siri on a Mac: a glass pill under the top-right corner to type in, and the answer in a glass card that drops below it.
    A ring of colour turns around the pill while it thinks."""
    def __init__(self):
        super().__init__(title="Mercury Assistant"); self.set_decorated(False); self.set_keep_above(True); self.set_resizable(False); self.set_skip_taskbar_hint(True)
        AQ.glass_window(self, radius=26); v = self.get_screen().get_rgba_visual(); v and not self.get_realized() and self.set_visual(v); self.set_app_paintable(True)
        p = Gtk.CssProvider(); p.load_from_data(CSS); Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), p, 800)
        try: self.conf = json.load(open(CONF))
        except (OSError, ValueError): self.conf = {}
        self.mode = LIC.perk("model"); self.srv = Server(); self.hist = []; self.phase = 0.0; self.busy = False
        self.connect("draw", self.glow); GLib.timeout_add(33, self.tick)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8); box.set_size_request(W, -1)
        pill = Gtk.Box(spacing=10); pill.get_style_context().add_class("ma-pill"); self.pill = pill
        pill.pack_start(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(asset("trident-small.png"), 22, 22, True)), False, False, 0)
        self.e = Gtk.Entry(); self.e.set_has_frame(False); self.e.set_placeholder_text("Ask Mercury Assistant"); self.e.get_style_context().add_class("ma-entry"); self.e.connect("activate", self.ask); pill.pack_start(self.e, True, True, 0)
        box.pack_start(pill, False, False, 0)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10); card.get_style_context().add_class("ma-card"); card.set_no_show_all(True); self.card = card
        sw = Gtk.ScrolledWindow(); sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC); sw.set_max_content_height(520); sw.set_propagate_natural_height(True); self.sw = sw
        self.ans = Gtk.Label(xalign=0, yalign=0, wrap=True, selectable=True); self.ans.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR); self.ans.set_max_width_chars(40); self.ans.get_style_context().add_class("ma-answer"); sw.add(self.ans); card.pack_start(sw, True, True, 0)
        self.hint = Gtk.Label(xalign=0, wrap=True); self.hint.set_max_width_chars(48); self.hint.get_style_context().add_class("ma-hint"); card.pack_start(self.hint, False, False, 0)
        box.pack_start(card, False, False, 0); self.add(box); self.connect("size-allocate", self.place)
        self.connect("key-press-event", lambda w, ev: (self.close(), True)[1] if ev.keyval == Gdk.KEY_Escape else False)
        self.connect("destroy", lambda *_: (VOICE.stop(getattr(self, "speaker", None)), self.srv.stop(), Gtk.main_quit())); self.set_mode(self.mode, save=False); self.show_all(); self.e.grab_focus()
    def place(self, *_):
        """Under the top bar's right end; the pill stays put while the answer drops below it."""
        scr = self.get_screen(); g = scr.get_monitor_geometry(scr.get_primary_monitor()); self.move(g.x + g.width - self.get_size()[0] - int(g.width * .045), g.y + int(g.height * .072))
    def set_mode(self, m, save=True):
        """No picker: the edition picks the mode (Lite on Home, Normal on Pro, Max on Ultimate) and this PC's memory picks the model for it."""
        self.mode = m; n, gb, _ = pick(m); more = {"Lite": " Pro and Ultimate run larger models.", "Normal": " Ultimate runs the largest model this PC can hold."}.get(m, "")
        self.hint.set_text("Mercury Assistant  ·  runs on this computer only")
    def glow(self, w, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE); cr.set_source_rgba(0, 0, 0, 0); cr.paint(); cr.set_operator(cairo.OPERATOR_OVER)
        if not self.busy: return False
        a = self.pill.get_allocation(); W_, H = a.width, a.height; r = H / 2 - 1
        g = cairo.LinearGradient(W_ / 2 + math.cos(self.phase) * W_, H / 2 + math.sin(self.phase) * H * 3, W_ / 2 - math.cos(self.phase) * W_, H / 2 - math.sin(self.phase) * H * 3)
        for i, c in enumerate(((1, .42, .21), (1, .18, .55), (.6, .35, 1), (.2, .6, 1), (1, .62, .2))): g.add_color_stop_rgba(i / 4, *c, .95)
        x, y, ww, hh = a.x + 1.5, a.y + 1.5, W_ - 3, H - 3; cr.new_sub_path()
        cr.arc(x + ww - r, y + r, r, -math.pi / 2, math.pi / 2); cr.arc(x + r, y + r, r, math.pi / 2, 3 * math.pi / 2); cr.close_path(); cr.set_source(g); cr.set_line_width(3); cr.stroke()
        return False
    def tick(self): self.phase += 0.06 if self.busy else 0.012; self.queue_draw(); return True
    def ask(self, *_):
        q = self.e.get_text().strip()
        if not q or self.busy: return
        self.e.set_text(""); self.busy = True; self.hist.append({"role": "user", "content": q}); self.say("…")
        threading.Thread(target=self.run, args=(q,), daemon=True).start()
    def talk(self, t):
        """Reads the answer aloud in the chosen voice (Settings or setup); a new question cuts the old answer off."""
        VOICE.stop(getattr(self, "speaker", None)); self.speaker = VOICE.speak(t)
    def say(self, t): GLib.idle_add(lambda: (self.ans.set_markup(markup(t)), self.card.show(), self.sw.show(), self.ans.show(), self.hint.show(), False)[-1])
    def web(self, q):
        """Quicksilver integration: "search (the web) for X", "look up X", "open example.com" open in the browser. Returns what was done, or None."""
        import urllib.parse
        m = re.match(r"(?:search(?: the web)?(?: for)?|look up|google)\s+(.+)", q, re.I)
        if m: url = "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(m.group(1)); said = f"Searching the web for “{m.group(1)}” in Quicksilver."
        else:
            m = re.match(r"(?:open|go to|visit)\s+((?:https?://)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?)$", q, re.I)
            if not m: return None
            url = m.group(1) if "://" in m.group(1) else "https://" + m.group(1); said = f"Opening {m.group(1)} in Quicksilver."
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True); return said
    def act(self, q):
        """Apple-style actions: if the request is a Mercury command ("turn on night shift", "open files"), do it instead of chatting.
        Runs at Terminal level, so it can't delete files, elevate or touch Hermes, and never asks questions (any prompt cancels)."""
        try:
            from mercury import parser as P
            from mercury.engine import Mercury
            out = []; e = Mercury(out=out.append, ask=lambda *_: (_ for _ in ()).throw(EOFError())); e.tier = "terminal"   # creating it loads the commands
            m = P.parse(q)
            if m is None or m.cmd.priv != "normal" or re.search(r"delete|remove|erase|wipe|format|empty|kill|shut|restart|reboot|log ?out|uninstall|revert|install|overwrite|move|rename", m.cmd.name, re.I): return None   # anything destructive stays a manual command
            rc = e.run_line(q, record=False)
            return ("\n".join(map(str, out)) or ("Done." if rc == 0 else "That didn't work.")).strip()
        except Exception: return None   # not a command after all: let the model answer
    def run(self, q):
        try:
            done = calc(q) or quick(q) or open_settings(q) or self.web(q) or self.act(q)
            if done is not None: self.say(done); self.hist.append({"role": "assistant", "content": done}); self.talk(done); return
            if not self.srv.start(pick(self.mode)[2], lambda s: s and self.say(s)):
                hits = help_for(q)   # no model on this PC: the guide still answers
                self.say("\n\n".join(f"**{e['t']}**\n{e['a']}" for e in hits[:2]) if hits else f"I can't answer that without my model. For help with Mercury, email {SUPPORT}."); return
            sysmsg = {"role": "system", "content": VOICE.system_prompt("You are Mercury Assistant, built into the Mercury operating system. You run offline on the user's own computer.") + " " + help_prompt(q)}
            body = json.dumps({"messages": [sysmsg] + self.hist[-12:], "stream": True}).encode()
            rq = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", body, {"Content-Type": "application/json"}); out = ""
            with urllib.request.urlopen(rq, timeout=600) as r:
                for l in r:
                    l = l.decode().strip()
                    if not l.startswith("data: ") or l == "data: [DONE]": continue
                    out += json.loads(l[6:])["choices"][0]["delta"].get("content") or ""; self.say(out)
            self.hist.append({"role": "assistant", "content": out}); self.talk(out)
        except (OSError, ValueError, KeyError) as e: self.say(f"Something went wrong: {e}")
        finally: self.busy = False

def main():
    if "--selftest" in sys.argv:
        assert pick("Max", 8, 16)[0] == 14 and pick("Normal", 8, 16)[0] == 7 and pick("Lite", 8, 16)[0] == 3   # RX 470 8 GB, 16 GB RAM
        assert pick("Max", 32, 64)[0] == 72 and pick("Max", 0, 2)[0] == 0.5 and pick("Lite", 0, 2)[0] == 0.5
        import unittest.mock as M
        with M.patch("subprocess.Popen") as po:
            w = Assistant.web
            assert "duckduckgo.com/?q=big+cats" in (w(None, "search the web for big cats") and po.call_args[0][0][1]) and w(None, "open files") is None and w(None, "what is 2+2") is None
            assert w(None, "open example.com/a") and po.call_args[0][0][1] == "https://example.com/a"
        assert markup("**a** <b") == "<b>a</b> &lt;b"
        with M.patch("subprocess.Popen") as po:
            assert "5 minutes" in quick("set a timer for 5 minutes") and po.call_args[0][0][3] == "300" and "call mum" in quick("remind me in 2 hours to call mum") and quick("timer 0 min") and quick("what is a timer") is None and quick("lock the screen") == "Locking."
        assert calc("what is 12 * 7?") == "84" and calc("15% of 80") == "12" and calc("2^10") == "1,024" and calc("1/0") is None and calc("open files") is None and calc("call 555-1234 now") is None and calc("9**9**9") is None
        assert help_for("how do I update")[0]["t"] == "Update Mercury" and help_for("where do I buy a key")[0]["t"] == "Buy a Mercury key"
        assert help_for("my wifi isn't working")[0]["t"].startswith("Wi-Fi") and help_for("how much is ultimate")[0]["t"] == "Prices of each edition"
        assert help_for("zzzz qqqq") == [] and SUPPORT in help_prompt("zzzz")
        with M.patch("subprocess.Popen") as po:
            assert open_settings("open wifi settings") and po.call_args[0][0][-1] == "network" and open_settings("settings for sound") and po.call_args[0][0][-1] == "sound"
            assert open_settings("open time machine settings") == "Opening Settings > Time Machine." and open_settings("what are settings") is None and open_settings("open files") is None
        print("selftest ok"); return
    if "--ask" in sys.argv:
        # Terminal: `ask how do I find big files` (a Mercury command) prints the answer as it comes.
        q = " ".join(sys.argv[sys.argv.index("--ask") + 1:]).strip() or sys.stdin.read().strip()
        mode = LIC.perk("model")
        srv = Server()
        if not srv.start(pick(mode)[2], lambda st: st and print(st, file=sys.stderr, flush=True)): sys.exit(1)
        sysmsg = VOICE.system_prompt("You are Mercury Assistant, answering in the Mercury terminal.") + " When a command helps, show it on its own line. Mercury runs Linux commands, plus Mercury's own plain-English commands. " + help_prompt(q)
        rq = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps({"messages": [{"role": "system", "content": sysmsg}, {"role": "user", "content": q}], "stream": True}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(rq, timeout=600) as r:
                for l in r:
                    l = l.decode().strip()
                    if l.startswith("data: ") and l != "data: [DONE]": print(json.loads(l[6:])["choices"][0]["delta"].get("content") or "", end="", flush=True)
            print()
        finally: srv.stop()
        return
    a = Assistant()
    if "--query" in sys.argv:   # from Spotlight or the terminal: ask straight away
        a.e.set_text(" ".join(sys.argv[sys.argv.index("--query") + 1:]).strip()[:500]); a.ask()
    Gtk.main()
if __name__ == "__main__": main()
