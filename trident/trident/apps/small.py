#!/usr/bin/env python3
"""The smaller mandatory apps. Each runs as its own process: python3 -m trident.apps.small <name>."""
import ast, datetime, glob, json, math, mimetypes, operator, os, re, shutil, socket, subprocess, sys, time
from trident.apps.base import *
def notepad(args):
    gi.require_version("GtkSource", "4"); from gi.repository import GtkSource
    w = window("Notepad", 900, 640); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); s = dict(path=None, dirty=False); tb = Gtk.Toolbar(); o.pack_start(tb, False, False, 0); buf = GtkSource.Buffer(); v = GtkSource.View.new_with_buffer(buf); v.set_show_line_numbers(True); v.set_auto_indent(True); v.set_monospace(True); v.set_wrap_mode(Gtk.WrapMode.WORD_CHAR); sm = GtkSource.StyleSchemeManager.get_default(); sc = sm.get_scheme("oblivion");  buf.set_style_scheme(sc) if sc else None; o.pack_start(scrolled(v), True, True, 0); find = Gtk.SearchEntry(); find.set_placeholder_text("Find"); o.pack_start(find, False, False, 0); st = Gtk.Label(xalign=0, margin=4); o.pack_start(st, False, False, 0)
    def title(): w.set_title(("* " if s["dirty"] else "") + (os.path.basename(s["path"]) if s["path"] else "Untitled") + " - Notepad")
    def load(p):
        try: buf.set_text(open(p, encoding="utf8", errors="replace").read())
        except FileNotFoundError: buf.set_text("")
        except OSError as e: error(w, "That file can't be opened", e.strerror); return
        s["path"] = p; s["dirty"] = False; lang = GtkSource.LanguageManager.get_default().guess_language(p, None); buf.set_language(lang); title()
    def save(as_=False):
        p = s["path"]
        if as_ or not p:
            d = Gtk.FileChooserDialog(title="Save as", transient_for=w, action=Gtk.FileChooserAction.SAVE); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK); d.set_do_overwrite_confirmation(True); d.set_current_name(os.path.basename(p) if p else "Untitled.txt"); r = d.run(); p = d.get_filename(); d.destroy()
            if r != Gtk.ResponseType.OK or not p: return False
        try: open(p, "w", encoding="utf8").write(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True))
        except OSError as e: error(w, "That file couldn't be saved", e.strerror); return False
        s["path"] = p; s["dirty"] = False; title(); st.set_text(f"Saved {p}"); return True
    def opener(*_):
        d = Gtk.FileChooserDialog(title="Open", transient_for=w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK); r = d.run(); p = d.get_filename(); d.destroy()
        if r == Gtk.ResponseType.OK and p: load(p)
    def close(*_):
        if s["dirty"]:
            from trident import aquatica as AQ
            r = {None: Gtk.ResponseType.CANCEL, False: Gtk.ResponseType.NO, True: Gtk.ResponseType.YES}[AQ.dialog(w, "Save your changes?", "If you don't, they'll be lost.", (("Cancel", None), ("Don't save", False), ("Save", True)))]
            if r == Gtk.ResponseType.CANCEL or r == Gtk.ResponseType.DELETE_EVENT: return True
            if r == Gtk.ResponseType.YES and not save(): return True
        return False
    for l, fn in (("New", lambda *_: (buf.set_text(""), s.update(path=None, dirty=False), title())), ("Open", opener), ("Save", lambda *_: save()), ("Save as", lambda *_: save(True))):
        b = Gtk.ToolButton(label=l); b.set_is_important(True); b.connect("clicked", fn); tb.insert(b, -1)
    buf.connect("changed", lambda *_: (s.update(dirty=True), title())); w.connect("delete-event", close); cfg = GtkSource.SearchSettings(); ctx = GtkSource.SearchContext.new(buf, cfg); find.connect("search-changed", lambda e: cfg.set_search_text(e.get_text() or None))
    w.connect("key-press-event", lambda _, e: (save(), True)[1] if (e.state & Gdk.ModifierType.CONTROL_MASK and e.keyval == Gdk.KEY_s) else False)
    if args: load(os.path.abspath(args[0]))
    title(); run(w)
def imageviewer(args):
    w = window("Image Viewer", 1000, 720); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); img = Gtk.Image(); sc = scrolled(img); o.pack_start(sc, True, True, 0); bar = Gtk.Box(spacing=6, margin=6); o.pack_start(bar, False, False, 0); lab = Gtk.Label(xalign=0); s = dict(files=[], i=0, zoom=None, pb=None, rot=0)
    def draw():
        if not s["pb"]: return
        pb = s["pb"]
        for _ in range(s["rot"] % 4): pb = pb.rotate_simple(GdkPixbuf.PixbufRotation.CLOCKWISE)
        aw, ah = max(sc.get_allocated_width(), 200), max(sc.get_allocated_height(), 200); z = s["zoom"] or min(aw / pb.get_width(), ah / pb.get_height(), 1); img.set_from_pixbuf(pb.scale_simple(max(1, int(pb.get_width() * z)), max(1, int(pb.get_height() * z)), GdkPixbuf.InterpType.BILINEAR)); lab.set_text(f"{os.path.basename(s['files'][s['i']])}  {s['pb'].get_width()}x{s['pb'].get_height()}  {int(z * 100)}%  ({s['i'] + 1}/{len(s['files'])})")
    def show(i):
        if not s["files"]: return
        s["i"] = i % len(s["files"]); s["rot"] = 0; s["zoom"] = None
        try: s["pb"] = GdkPixbuf.Pixbuf.new_from_file(s["files"][s["i"]]); draw()
        except GLib.Error as e: lab.set_text(f"This image can't be shown: {e.message}")
    def load(p):
        d = os.path.dirname(os.path.abspath(p)); s["files"] = sorted(f for f in glob.glob(glob.escape(d) + "/*") if (mimetypes.guess_type(f)[0] or "").startswith("image/")) or [p]; show(s["files"].index(os.path.abspath(p)) if os.path.abspath(p) in s["files"] else 0)
    def opener(*_):
        d = Gtk.FileChooserDialog(title="Open image", transient_for=w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK); f = Gtk.FileFilter(); f.add_pixbuf_formats(); f.set_name("Images"); d.add_filter(f); r = d.run(); p = d.get_filename(); d.destroy()
        if r == Gtk.ResponseType.OK and p: load(p)
    def z(k):
        pb = s["pb"]
        if pb: s["zoom"] = (s["zoom"] or min(sc.get_allocated_width() / pb.get_width(), 1)) * k; draw()
    for l, fn in (("Open", opener), ("Previous", lambda *_: show(s["i"] - 1)), ("Next", lambda *_: show(s["i"] + 1)), ("Zoom in", lambda *_: z(1.25)), ("Zoom out", lambda *_: z(.8)), ("Fit", lambda *_: (s.update(zoom=None), draw())), ("Rotate", lambda *_: (s.update(rot=s["rot"] + 1), draw()))):
        b = Gtk.Button(label=l); b.connect("clicked", fn); bar.pack_start(b, False, False, 0)
    bar.pack_end(lab, False, False, 0); w.connect("key-press-event", lambda _, e: {Gdk.KEY_Left: lambda: show(s["i"] - 1), Gdk.KEY_Right: lambda: show(s["i"] + 1)}.get(e.keyval, lambda: None)() and False); w.show_all()
    if args: GLib.idle_add(lambda: (load(args[0]), False)[1])
    Gtk.main()
def videoplayer(args):
    """mpv does the decoding and hardware acceleration; this window embeds and controls it over its JSON IPC socket."""
    gi.require_version("GdkX11", "3.0"); from gi.repository import GdkX11
    w = window("Video Player", 1000, 640); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); area = Gtk.DrawingArea(); area.connect("draw", lambda a, cr: (cr.set_source_rgb(0, 0, 0), cr.paint())[1] and False); o.pack_start(area, True, True, 0); bar = Gtk.Box(spacing=6, margin=6); o.pack_start(bar, False, False, 0); sock = f"/tmp/mercury-mpv-{os.getpid()}.sock"; s = dict(proc=None, len=0, drag=False); tl = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1); tl.set_draw_value(False); t = Gtk.Label(label="0:00 / 0:00")
    def ipc(*cmd):
        try:
            c = socket.socket(socket.AF_UNIX); c.settimeout(.25); c.connect(sock); c.send((json.dumps({"command": list(cmd)}) + "\n").encode()); d = c.recv(4096).decode(); c.close(); return json.loads(d.splitlines()[0]).get("data")
        except (OSError, ValueError, IndexError): return None
    def play(p):
        if s["proc"]: s["proc"].terminate()
        s["proc"] = subprocess.Popen(["mpv", f"--wid={area.get_window().get_xid()}", f"--input-ipc-server={sock}", "--hwdec=auto-safe", "--keep-open=yes", "--idle=no", "--no-terminal", p]); w.set_title(os.path.basename(p) + " - Video Player")
    def opener(*_):
        d = Gtk.FileChooserDialog(title="Open video", transient_for=w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK); r = d.run(); p = d.get_filename(); d.destroy()
        if r == Gtk.ResponseType.OK and p: play(p)
    fmt = lambda x: f"{int(x) // 60}:{int(x) % 60:02d}"
    def tick():
        if s["proc"] and s["proc"].poll() is None:
            pos, ln = ipc("get_property", "time-pos"), ipc("get_property", "duration")
            if pos is not None and ln: tl.set_range(0, ln); tl.set_value(pos); t.set_text(f"{fmt(pos)} / {fmt(ln)}")
        return True
    for l, fn in (("Open", opener), ("Play/Pause", lambda *_: ipc("cycle", "pause")), ("Back 10s", lambda *_: ipc("seek", -10)), ("Forward 10s", lambda *_: ipc("seek", 10)), ("Fullscreen", lambda *_: w.fullscreen())):
        b = Gtk.Button(label=l); b.connect("clicked", fn); bar.pack_start(b, False, False, 0)
    tl.connect("change-value", lambda _, __, v: (ipc("seek", v, "absolute"), False)[1]); bar.pack_start(tl, True, True, 0); bar.pack_start(t, False, False, 0); w.connect("destroy", lambda *_: s["proc"].terminate() if s["proc"] else None); w.connect("key-press-event", lambda _, e: (ipc("cycle", "pause"), True)[1] if e.keyval == Gdk.KEY_space else (w.unfullscreen(), True)[1] if e.keyval == Gdk.KEY_Escape else False); w.show_all(); GLib.timeout_add(500, tick)
    if args: GLib.idle_add(lambda: (play(args[0]), False)[1])
    Gtk.main()
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
FN = dict(sqrt=math.sqrt, sin=lambda x: math.sin(math.radians(x)), cos=lambda x: math.cos(math.radians(x)), tan=lambda x: math.tan(math.radians(x)), log=math.log10, ln=math.log, abs=abs)
def calc_eval(s):
    """Evaluates only arithmetic: parsed to an AST and walked. No eval, so typed text can't run code."""
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 10000: raise ValueError("That power is too large.")
            return OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS: return OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FN and len(n.args) == 1: return FN[n.func.id](ev(n.args[0]))
        if isinstance(n, ast.Name) and n.id in ("pi", "e"): return getattr(math, n.id)
        raise ValueError("That isn't a calculation.")
    return ev(ast.parse(s.replace("×", "*").replace("÷", "/").replace("^", "**").replace("%", "/100"), mode="eval").body)
def calculator(args):
    w = window("Calculator", 380, 520); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=10); w.add(o); e = Gtk.Entry(); e.set_alignment(1); e.override_font(Pango.FontDescription("Mercury UI 26")); o.pack_start(e, False, False, 0); r = Gtk.Label(xalign=1); o.pack_start(r, False, False, 0); g = Gtk.Grid(row_homogeneous=True, column_homogeneous=True, row_spacing=6, column_spacing=6); o.pack_start(g, True, True, 0)
    def eq(*_):
        try:
            v = calc_eval(e.get_text()); v = int(v) if isinstance(v, float) and v.is_integer() and abs(v) < 1e15 else v; e.set_text(str(v)); e.set_position(-1); r.set_text("")
        except ZeroDivisionError: r.set_text("You can't divide by zero.")
        except (ValueError, SyntaxError, OverflowError, TypeError) as x: r.set_text(str(x) if isinstance(x, ValueError) else "That isn't a calculation.")
    rows = [["sqrt(", "(", ")", "C"], ["7", "8", "9", "÷"], ["4", "5", "6", "×"], ["1", "2", "3", "-"], ["0", ".", "=", "+"]]
    for y, row in enumerate(rows):
        for x, k in enumerate(row):
            b = Gtk.Button(label=k); b.connect("clicked", lambda _, k=k: eq() if k == "=" else e.set_text("") if k == "C" else (e.insert_text(k, e.get_position()), e.set_position(e.get_position() + len(k)))); g.attach(b, x, y, 1, 1)
    e.connect("activate", eq); run(w)
def archive(args):
    w = window("Archive Manager", 880, 600); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); tb = Gtk.Box(spacing=6, margin=6); o.pack_start(tb, False, False, 0); v, st = tree(["Name", "Size"]); o.pack_start(scrolled(v), True, True, 0); lab = Gtk.Label(xalign=0, margin=6); o.pack_start(lab, False, False, 0); s = dict(path=None)
    def load(p):
        s["path"] = p; st.clear(); r = sh(["bsdtar", "-tvf", p])
        if r.returncode: error(w, "That archive can't be read", r.stderr.strip()); return
        for l in r.stdout.splitlines():
            f = l.split(None, 8)
            if len(f) >= 9: st.append([f[8], human(int(f[4])) if f[4].isdigit() else f[4]])
        lab.set_text(f"{os.path.basename(p)}: {len(st)} items"); w.set_title(os.path.basename(p) + " - Archive Manager")
    def pick(act, title, name=None, folder=False):
        d = Gtk.FileChooserDialog(title=title, transient_for=w, action=act); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK); name and d.set_current_name(name); r = d.run(); p = d.get_filename(); d.destroy(); return p if r == Gtk.ResponseType.OK else None
    def do_open(*_):
        p = pick(Gtk.FileChooserAction.OPEN, "Open archive"); p and load(p)
    def extract(*_):
        if not s["path"]: info(w, "Open an archive first"); return
        d = pick(Gtk.FileChooserAction.SELECT_FOLDER, "Extract to")
        if d: lab.set_text("Extracting…"); run_async(lambda: subprocess.run(["bsdtar", "-xf", s["path"], "-C", d], check=True, capture_output=True), lambda _: lab.set_text(f"Extracted to {d}"), lambda x: error(w, "Extraction failed", getattr(x, "stderr", b"").decode() if hasattr(x, "stderr") else str(x)))
    def create(*_):
        src = pick(Gtk.FileChooserAction.SELECT_FOLDER, "Choose what to compress")
        if not src: return
        dst = pick(Gtk.FileChooserAction.SAVE, "Save archive as", os.path.basename(src) + ".zip")
        if not dst: return
        cmd = ["zip", "-qr", dst, os.path.basename(src)] if dst.endswith(".zip") else ["7z", "a", dst, os.path.basename(src)] if dst.endswith(".7z") else ["tar", "--auto-compress", "-cf", dst, os.path.basename(src)]; lab.set_text("Compressing…"); run_async(lambda: subprocess.run(cmd, check=True, cwd=os.path.dirname(src), capture_output=True), lambda _: load(dst), lambda x: error(w, "Compression failed", str(x)))
    for l, fn in (("Open", do_open), ("Extract", extract), ("New archive", create)):
        b = Gtk.Button(label=l); b.connect("clicked", fn); tb.pack_start(b, False, False, 0)
    if args: load(os.path.abspath(args[0]))
    run(w)
def screenshot(args):
    w = window("Screenshot Tool", 460, 300); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=14); w.add(o); lab = Gtk.Label(wrap=True, xalign=0); delay = Gtk.SpinButton.new_with_range(0, 30, 1); h = Gtk.Box(spacing=6); h.pack_start(Gtk.Label(label="Wait (seconds):"), False, False, 0); h.pack_start(delay, False, False, 0); o.pack_start(h, False, False, 0)
    def snap(mode):
        d = os.path.expanduser("~/Pictures/Screenshots"); os.makedirs(d, exist_ok=True); p = f"{d}/Screenshot {datetime.datetime.now():%Y-%m-%d %H-%M-%S}.png"; w.hide()
        def go():
            time.sleep(max(delay.get_value(), .4)); a = ["maim"] + {"full": [], "area": ["-s"], "window": ["-i", out("xdotool getactivewindow")]}[mode] + [p]; r = subprocess.run(a, capture_output=True, text=True); return p if r.returncode == 0 else None
        def fin(res):
            w.show_all()
            if not res: lab.set_text("No screenshot was taken."); return
            lab.set_text(f"Saved {res}"); subprocess.run(f"xclip -selection clipboard -t image/png -i {shlex.quote(res)} &", shell=True); launch(["xdg-open", res])
        run_async(go, fin)
    for l, m in (("Whole screen", "full"), ("Choose an area", "area"), ("Active window", "window")):
        b = Gtk.Button(label=l); b.connect("clicked", lambda _, m=m: snap(m)); o.pack_start(b, False, False, 0)
    o.pack_start(lab, False, False, 0)
    if args and args[0] in ("full", "area"): GLib.idle_add(lambda: (snap(args[0]), False)[1])
    run(w)
def _mercury_runner(win, log):
    """Runs a Mercury command on a thread, streaming its output into a text view."""
    from mercury.engine import Mercury
    def say(s): GLib.idle_add(lambda s=s: (log.get_buffer().insert(log.get_buffer().get_end_iter(), str(s) + "\n"), False)[1])
    m = Mercury(out=say, ask=lambda p="": "yes"); 
    def go(line):
        def t(): m.run_line(line, record=False)
        threading.Thread(target=t, daemon=True).start()
    return m, go
import threading
def backup_app(args):
    w = window("Backup Utility", 800, 560); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12); w.add(o); g = Gtk.Grid(row_spacing=8, column_spacing=8); o.pack_start(g, False, False, 0); src = Gtk.FileChooserButton(title="Back up", action=Gtk.FileChooserAction.SELECT_FOLDER); src.set_filename(os.path.expanduser("~/Documents")); dst = Gtk.FileChooserButton(title="To", action=Gtk.FileChooserAction.SELECT_FOLDER); g.attach(Gtk.Label(label="Back up:", xalign=1), 0, 0, 1, 1); g.attach(src, 1, 0, 1, 1); g.attach(Gtk.Label(label="To:", xalign=1), 0, 1, 1, 1); g.attach(dst, 1, 1, 1, 1); src.set_hexpand(True); log = Gtk.TextView(); log.set_editable(False); log.set_monospace(True); h = Gtk.Box(spacing=6); o.pack_start(h, False, False, 0); o.pack_start(scrolled(log), True, True, 0); m, go = _mercury_runner(w, log)
    def need():
        if not dst.get_filename(): info(w, "Choose where to save the backup first"); return False
        return True
    def pick_backup(title):
        d = Gtk.FileChooserDialog(title=title, transient_for=w, action=Gtk.FileChooserAction.SELECT_FOLDER); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "OK", Gtk.ResponseType.OK); r = d.run(); p = d.get_filename(); d.destroy(); return p if r == Gtk.ResponseType.OK else None
    b = Gtk.Button(label="Create backup"); b.connect("clicked", lambda *_: need() and go(f"create backup {src.get_filename()} to {dst.get_filename()}")); h.pack_start(b, False, False, 0)
    b = Gtk.Button(label="Verify a backup"); b.connect("clicked", lambda *_: (lambda p: p and go(f"verify backup {p}"))(pick_backup("Choose a backup"))); h.pack_start(b, False, False, 0)
    b = Gtk.Button(label="Restore a backup"); b.connect("clicked", lambda *_: (lambda p: p and confirm(w, "Restore this backup?", f"Files go back to {src.get_filename()}. Anything replaced is kept in a safety folder.", "Restore") and go(f"restore backup {p} to {src.get_filename()}"))(pick_backup("Choose a backup"))); h.pack_start(b, False, False, 0); run(w)
def recovery_app(args):
    w = window("Recovery Utility", 840, 600); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12); w.add(o); o.pack_start(text("Recovery", 30, bold=True), False, False, 0); o.pack_start(Gtk.Label(label="These fix the system. Your personal files aren't touched.", xalign=0), False, False, 0); h = Gtk.FlowBox(); h.set_selection_mode(Gtk.SelectionMode.NONE); o.pack_start(h, False, False, 0); log = Gtk.TextView(); log.set_editable(False); log.set_monospace(True); o.pack_start(scrolled(log), True, True, 0)
    def say(s): log.get_buffer().insert(log.get_buffer().get_end_iter(), s + "\n")
    def run_root(line, what):
        say(what + "…"); root(["mercury", "-c", "limitless " + line], w, done=lambda r: say("Done." if r.returncode == 0 else "That didn't finish. " + ((r.stderr or r.stdout).strip().splitlines() or [""])[-1]))
    for l, fn in (("Create a restore point", lambda: run_root("create restore point", "Creating a restore point")), ("Restore the latest point", lambda: confirm(w, "Restore system settings and packages?", "Apps installed since then may be removed.", "Restore") and run_root("restore system latest", "Restoring")), ("Repair the system", lambda: run_root("repair system", "Checking packages")), ("Repair the bootloader", lambda: run_root("repair bootloader", "Repairing Merloader")), ("Verify boot files", lambda: say(out("mercury -c 'verify boot configuration'"))), ("Restart into Recovery", lambda: confirm(w, "Restart into Recovery now?", "Save your work first.", "Restart") and run_root("boot into recovery", "Restarting"))):
        b = Gtk.Button(label=l); b.connect("clicked", lambda _, fn=fn: fn()); h.add(b)
    say(out("ls -1 /var/lib/mercury/restore-points 2>/dev/null | sed 's/^/Restore point: /'") or "No restore points yet."); run(w)
def devices(args):
    """Device Manager: real devices from lspci and lsusb, with drivers, firmware and diagnostics."""
    w = window("Device Manager", 1240, 700); o = Gtk.Paned(); w.add(o); st = Gtk.TreeStore(str, str); v = Gtk.TreeView(model=st); v.append_column(Gtk.TreeViewColumn("Device", Gtk.CellRendererText(), text=0)); v.append_column(Gtk.TreeViewColumn("Driver", Gtk.CellRendererText(), text=1)); o.pack1(scrolled(v), True, False); det = Gtk.TextView(); det.set_editable(False); det.set_monospace(True); r = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); h = Gtk.Box(spacing=6, margin=6); r.pack_start(h, False, False, 0); r.pack_start(scrolled(det), True, True, 0); o.pack2(r, True, False); v.get_column(0).set_resizable(True); v.get_column(0).set_min_width(380)
    o.set_position(540); cur = dict(addr=None, drv=None)
    def load():
        st.clear(); cats = {}
        for blk in out("lspci -Dnnk").split("\n\n" if False else "\n"):
            if blk and not blk[0].isspace():
                m = re.match(r"(\S+) ([^:]+): (.*)", blk)
                if m: cur_ = [m.group(1), m.group(2), m.group(3), ""]; cats.setdefault(m.group(2), []).append(cur_)
            elif "Kernel driver in use" in blk and cats: cur_[3] = blk.split(":", 1)[1].strip()
        for c in sorted(cats):
            p = st.append(None, [c, ""])
            for a, _, n, d in cats[c]: st.append(p, [re.sub(r" \[[0-9a-f]{4}:[0-9a-f]{4}\]| \(rev .*\)", "", n) + f"  ({a[5:]})", d or "No driver"])
        p = st.append(None, ["USB devices", ""])
        for l in out("lsusb").splitlines():
            m = re.match(r"Bus (\d+) Device (\d+): ID (\S+) (.*)", l)
            if m: st.append(p, [m.group(4) or m.group(3), m.group(3)])
        v.expand_all()
    def sel(s):
        m, it = s.get_selected()
        if not it: return
        n, drv = m[it][0], m[it][1]; a = re.search(r"\((\S+:\S+\.\S+)\)$", n); cur.update(addr=("0000:" + a.group(1)) if a else None, drv=drv if drv and drv != "No driver" else None); t = n + "\n\n"
        if m.iter_has_child(it):   # a category: what's in it, with drivers
            c = m.iter_children(it); rows = []
            while c: rows.append(f"  {m[c][0]}\n      driver: {m[c][1] or 'none'}"); c = m.iter_next(c)
            t += f"{len(rows)} device(s)\n\n" + "\n".join(rows)
        if a: t += out(f"lspci -vvnn -s {a.group(1)} 2>/dev/null")
        if cur["drv"]: t += "\n\nDriver:\n" + out(f"/sbin/modinfo {shlex.quote(cur['drv'])} 2>&1 | grep -E '^(filename|version|description|license|firmware|depends|vermagic)' | head -30")
        det.get_buffer().set_text(t)
    v.get_selection().connect("changed", sel)
    for l, fn in (("Rescan", lambda: (root("echo 1 > /sys/bus/pci/rescan", w, done=lambda r: load()))), ("Unload driver", lambda: cur["drv"] and confirm(w, f"Unload {cur['drv']}?", "This device stops working until the driver is loaded again. Unloading a display or storage driver can freeze the computer.", "Unload") and root(["modprobe", "-r", cur["drv"]], w, done=lambda r: load())), ("Load driver", lambda: (lambda n: n and root(["modprobe", n], w, done=lambda r: load()))(ask(w, "Load a driver", "Driver name:", cur["drv"] or ""))), ("Disable device", lambda: cur["addr"] and cur["drv"] and confirm(w, "Disable this device until restart?", "", "Disable") and root(f"echo {cur['addr']} > /sys/bus/pci/drivers/{cur['drv']}/unbind", w, done=lambda r: load())), ("Enable device", lambda: root("echo 1 > /sys/bus/pci/rescan", w, done=lambda r: load())), ("Missing firmware", lambda: det.get_buffer().set_text(out("dmesg 2>&1 | grep -iE 'firmware.*(fail|miss|not found)|Direct firmware' | tail -30") or "No missing firmware was reported."))):
        b = Gtk.Button(label=l); b.connect("clicked", lambda _, fn=fn: fn()); h.pack_start(b, False, False, 0)
    load(); run(w)
def sysmon(args):
    """System Monitor: Task Manager's Performance view on its own."""
    from trident.apps.taskmanager import App
    a = App(); a.nb.set_current_page(2); a.w.set_title("System Monitor"); Gtk.main()
def logs(args):
    w = window("Log Viewer", 1060, 680); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); h = Gtk.Box(spacing=6, margin=6); o.pack_start(h, False, False, 0); src = Gtk.ComboBoxText(); s = {"System (this boot)": "journalctl -b --no-pager -n 2000", "Errors only": "journalctl -b -p err --no-pager -n 500", "Kernel": "dmesg --color=never", "Hermes events": "cat /proc/hermes/log", "Package changes": "cat /var/log/dpkg.log | tail -500", "Administrator commands": "journalctl -t sudo --no-pager -n 300"}; [src.append_text(k) for k in s]; src.set_active(0); h.pack_start(src, False, False, 0); f = Gtk.SearchEntry(); f.set_placeholder_text("Filter"); h.pack_start(f, True, True, 0); v = Gtk.TextView(); v.set_editable(False); v.set_monospace(True); o.pack_start(scrolled(v), True, True, 0); data = dict(t="")
    def show(*_):
        q = f.get_text().lower(); v.get_buffer().set_text("\n".join(l for l in data["t"].splitlines() if q in l.lower()) if q else data["t"])
    def load(*_):
        c = s[src.get_active_text()]
        if c.startswith(("cat /proc/hermes", "dmesg")) and os.geteuid() != 0: root(c, w, done=lambda r: (data.update(t=r.stdout), show()))
        else: run_async(lambda: out(c), lambda t: (data.update(t=t), show()))
    src.connect("changed", load); f.connect("search-changed", show); r = Gtk.Button(label="Refresh"); r.connect("clicked", load); h.pack_start(r, False, False, 0); load(); run(w)
def fonts(args):
    w = window("Font Manager", 880, 620); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); h = Gtk.Box(spacing=6, margin=6); o.pack_start(h, False, False, 0); f = Gtk.SearchEntry(); h.pack_start(f, True, True, 0); v, st = tree(["Font", "Style", "File"]); o.pack_start(scrolled(v), True, True, 0); samp = Gtk.Label(label="The quick brown fox jumps over the lazy dog 0123456789", margin=14); o.pack_start(samp, False, False, 0); rows = sorted(set(l.split(":") [1].strip() + "\t" + (l.split("style=")[1] if "style=" in l else "") + "\t" + l.split(":")[0] for l in out("fc-list").splitlines() if ":" in l))
    def fill(*_):
        q = f.get_text().lower(); st.clear()
        for r in rows:
            if q in r.lower(): st.append(r.split("\t"))
    def sel(s_):
        m, it = s_.get_selected()
        if it: samp.set_markup(f'<span font_family="{markup_escape(m[it][0].split(",")[0])}" font_size="24000">The quick brown fox jumps over the lazy dog 0123456789</span>')
    v.get_selection().connect("changed", sel); f.connect("search-changed", fill)
    def add(*_):
        d = Gtk.FileChooserDialog(title="Install a font", transient_for=w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Install", Gtk.ResponseType.OK); ff = Gtk.FileFilter(); ff.set_name("Fonts"); [ff.add_pattern(x) for x in ("*.ttf", "*.otf", "*.TTF", "*.OTF")]; d.add_filter(ff); r = d.run(); p = d.get_filename(); d.destroy()
        if r == Gtk.ResponseType.OK and p:
            t = os.path.expanduser("~/.local/share/fonts"); os.makedirs(t, exist_ok=True); shutil.copy2(p, t); subprocess.run(["fc-cache", "-f", t]); info(w, "Installed", os.path.basename(p))
    b = Gtk.Button(label="Install a font"); b.connect("clicked", add); h.pack_start(b, False, False, 0); fill(); run(w)
def disks(args):
    w = window("Disk Utility", 1080, 640); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); h = Gtk.Box(spacing=6, margin=6); o.pack_start(h, False, False, 0); st = Gtk.TreeStore(str, str, str, str, str, str); v = Gtk.TreeView(model=st); [v.append_column(Gtk.TreeViewColumn(n, Gtk.CellRendererText(), text=i)) for i, n in enumerate(["Drive or partition", "Size", "Type", "Label", "Mounted at", "Model"])]; p = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL); o.pack_start(p, True, True, 0); p.pack1(scrolled(v), True, False); det = Gtk.TextView(); det.set_editable(False); det.set_monospace(True); p.pack2(scrolled(det), False, False); p.set_position(360)
    def load(*_):
        st.clear(); d = json.loads(out("lsblk -J -o NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT,MODEL") or '{"blockdevices":[]}')
        for b in d["blockdevices"]:
            if b["type"] != "disk": continue
            it = st.append(None, [b["name"], b["size"], "Drive", "", "", (b.get("model") or "")])
            for c in b.get("children") or []: st.append(it, [c["name"], c["size"], c.get("fstype") or "", c.get("label") or "", c.get("mountpoint") or "", ""])
        v.expand_all()
    def cur():
        m, it = v.get_selection().get_selected(); return m[it][0] if it else None
    def need(fn):
        n = cur()
        if not n: info(w, "Select a drive or partition first"); return
        fn(n)
    def show(cmd): run_async(lambda: out(cmd), lambda t: det.get_buffer().set_text(t or "No output."))
    def fmt(n):
        if not re.search(r"\d$", n): error(w, "Select a partition, not a whole drive", "Formatting works on one partition at a time."); return
        t = ask(w, f"Format {n}", f"This erases everything on {n}. Type its name to continue:")
        if t == n:
            kind = ask(w, "Filesystem", "ext4, vfat, exfat or ntfs:", "ext4")
            if kind in ("ext4", "vfat", "exfat", "ntfs"): root(f"umount /dev/{n} 2>/dev/null; mkfs.{kind} {'-F' if kind == 'ext4' else ''} /dev/{n}", w, done=load)
    for l, fn in (("Mount", lambda: need(lambda n: run_async(lambda: subprocess.run(["udisksctl", "mount", "-b", "/dev/" + n], capture_output=True, text=True), lambda r: (det.get_buffer().set_text(r.stdout + r.stderr), load())))), ("Unmount", lambda: need(lambda n: run_async(lambda: subprocess.run(["udisksctl", "unmount", "-b", "/dev/" + n], capture_output=True, text=True), lambda r: (det.get_buffer().set_text(r.stdout + r.stderr), load())))), ("Details", lambda: need(lambda n: show(f"lsblk -o NAME,SIZE,TYPE,FSTYPE,UUID,PARTUUID,MODEL,SERIAL,MOUNTPOINT /dev/{n}"))), ("Health", lambda: need(lambda n: root(["smartctl", "-H", "-A", "/dev/" + re.sub(r"(p?\d+)$", "", n)], None, done=lambda r: det.get_buffer().set_text(r.stdout + r.stderr)))), ("Check", lambda: need(lambda n: root(["fsck", "-n", "/dev/" + n], None, done=lambda r: det.get_buffer().set_text(r.stdout + r.stderr)))), ("Format", lambda: need(fmt)), ("Refresh", load)):
        b = Gtk.Button(label=l); b.connect("clicked", lambda _, fn=fn: fn()); h.pack_start(b, False, False, 0)
    load(); run(w)
def keys_app(args):
    """Password and Key Manager: the real keystore. Private keys are never displayed."""
    from mercury.keys import KeyStore, TYPES
    w = window("Password and Key Manager", 960, 560); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); w.add(o); h = Gtk.Box(spacing=6, margin=6); o.pack_start(h, False, False, 0); v, st = tree(["Key", "Type", "Algorithm", "State", "Created", "Protection", "Label"]); o.pack_start(scrolled(v), True, True, 0); note = Gtk.Label(xalign=0, margin=8, wrap=True); o.pack_start(note, False, False, 0); ks = KeyStore()
    def load():
        st.clear(); [st.append([r["id"], r["type"], r["algo"], r["state"], time.strftime("%Y-%m-%d", time.localtime(r["created"])), r.get("protection", "software"), r.get("label", "")]) for r in ks.list()]; note.set_text("Private keys are encrypted at rest and never leave this keystore. " + ("The keystore is unlocked for this window." if ks.master else "The keystore is locked."))
    def ready():
        if not ks.exists():
            p = ask(w, "Create your keystore", "Choose a password of at least 8 characters:", secret=True)
            if not p: return False
            if p != ask(w, "Create your keystore", "Type it again:", secret=True): error(w, "Those didn't match."); return False
            try: ph = ks.create(p)
            except Exception as x: error(w, "That didn't work", getattr(x, "message", str(x))); return False
            from trident import aquatica as AQ; AQ.dialog(w, "Write down your recovery phrase", ph + "\n\nIt's shown only this once, and it's the only way back in if you forget the password.", (("I've written it down", True),), selectable=True); return True
        if ks.master: return True
        p = ask(w, "Unlock your keystore", "Password:", secret=True)
        if not p: return False
        try: ks.unlock(p); return True
        except Exception as x: error(w, "That password isn't right"); return False
    def cur():
        m, it = v.get_selection().get_selected(); return m[it][0] if it else None
    def act(fn):
        if ready():
            try: fn()
            except Exception as x: error(w, "That didn't work", getattr(x, "message", str(x)))
            load()
    def gen():
        k = ask(w, "New key", "Kind: authentication, encryption, device or application:", "application")
        if k in TYPES: ks.generate(k, ask(w, "New key", "Label (optional):") or "")
    def backup():
        d = Gtk.FileChooserDialog(title="Save encrypted backup", transient_for=w, action=Gtk.FileChooserAction.SAVE); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK); d.set_current_name("mercury-keys.mrk"); r = d.run(); p = d.get_filename(); d.destroy()
        if r == Gtk.ResponseType.OK and p:
            pw = ask(w, "Backup passphrase", "At least 8 characters:", secret=True)
            if pw: ks.backup(p, pw); info(w, "Backup saved", p)
    for l, fn in (("New key", lambda: act(gen)), ("Rotate", lambda: cur() and act(lambda: ks.rotate(cur()))), ("Revoke", lambda: cur() and confirm(w, f"Revoke {cur()}?", "It can never be used again.", "Revoke") and act(lambda: ks.revoke(cur()))), ("Encrypted backup", lambda: act(backup)), ("Change password", lambda: act(lambda: (lambda p: p and ks.change_password(p))(ask(w, "New password", "At least 8 characters:", secret=True))))):
        b = Gtk.Button(label=l); b.connect("clicked", lambda _, fn=fn: fn()); h.pack_start(b, False, False, 0)
    load(); run(w)
APPS = dict(notepad=notepad, imageviewer=imageviewer, videoplayer=videoplayer, calculator=calculator, archive=archive, screenshot=screenshot, backup=backup_app, recovery=recovery_app, devices=devices, sysmon=sysmon, logs=logs, fonts=fonts, disks=disks, keys=keys_app)
if __name__ == "__main__": APPS[sys.argv[1]](sys.argv[2:])
