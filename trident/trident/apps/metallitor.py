#!/usr/bin/env python3
"""Metallitor: Mercury's code editor and IDE. A project folder on the left, tabbed editors with highlighting for most
languages, find and replace, find in project, quick open, Run (F5) into a real terminal, and Git status.
metallitor [folder or file]"""
import fnmatch, json, os, re, shlex, shutil, subprocess, sys, tempfile, threading
import gi
gi.require_version("GtkSource", "4")
from gi.repository import GtkSource, Gio, Pango, GObject
try: gi.require_version("Vte", "2.91"); from gi.repository import Vte
except (ValueError, ImportError): Vte = None   # Windows has no VTE (it needs Unix ptys): RunPanel stands in
from trident.apps.base import *
from trident.apps import lsp

class LspCompletion(GObject.Object, GtkSource.CompletionProvider):
    """Completion from the language server, as you type or with Ctrl+Space."""
    def __init__(self, doc): super().__init__(); self.doc = doc
    def do_get_name(self): return "Code"
    def do_get_priority(self): return 10
    def do_match(self, context): return self.doc.server is not None
    def do_populate(self, context):
        d = self.doc; it = context.get_iter()[1] if isinstance(context.get_iter(), tuple) else context.get_iter()
        d.flush()
        def got(res):
            items = (res or {}).get("items", []) if isinstance(res, dict) else (res or [])
            props = [GtkSource.CompletionItem(label=i.get("label", ""), text=(i.get("textEdit") or {}).get("newText") or i.get("insertText") or i.get("label", ""),
                                              info=(i.get("detail") or "") + ("\n" + i["documentation"] if isinstance(i.get("documentation"), str) else "")) for i in items[:200]]
            try: context.add_proposals(self, props, True)
            except Exception: pass
        d.server.request("textDocument/completion", d.server.at(d.path, it.get_line(), it.get_line_offset()), got)

CONF = os.path.expanduser("~/.config/mercury/metallitor.json")
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "target", "build", "dist", ".cache", ".mypy_cache", ".pytest_cache"}
COMMENT = {"python": "#", "sh": "#", "ruby": "#", "perl": "#", "yaml": "#", "toml": "#", "makefile": "#", "cmake": "#", "r": "#", "dockerfile": "#",
           "c": "//", "cpp": "//", "chdr": "//", "cpphdr": "//", "js": "//", "typescript": "//", "rust": "//", "go": "//", "java": "//", "kotlin": "//", "swift": "//", "csharp": "//", "php": "//", "dart": "//",
           "lua": "--", "sql": "--", "haskell": "--", "ini": ";", "latex": "%", "matlab": "%"}
TEMPLATES = {
    "Mercury Metal app": {"main.metal": '# {name}, written in Mercury Metal\nlet clicks = 0\n\nfunction hello()\n    set clicks to clicks + 1\n    put "Hello, " + field("who") + "! (" + clicks + ")" into answer\nend\n\npage "{name}"\n    heading "{name}"\n    input who "Your name"\n    button "Say hello" does hello\n    text "" called answer\nend\n',
                          "README.md": "# {name}\n\nRun: metal main.metal\nBuild one runnable file: metal build main.metal\n"},
    "Mercury Metal server": {"server.metal": '# {name}: a web server in Mercury Metal\nlet visits = 0\n\nserve on 8080\n    when get "/"\n        set visits to visits + 1\n        respond "<h1>{name}</h1><p>Visit number " + visits + "</p>"\n    end\n    when get "/api"\n        respond {"name": "{name}", "visits": visits}\n    end\nend\n'},
    "Python app": {"main.py": 'def main():\n    print("Hello from Python")\n\n\nif __name__ == "__main__":\n    main()\n', "README.md": "# {name}\n\nRun: python3 main.py\n"},
    "Web page": {"index.html": '<!doctype html>\n<html lang="en">\n<head>\n  <meta charset="utf-8">\n  <meta name="viewport" content="width=device-width, initial-scale=1">\n  <title>{name}</title>\n  <link rel="stylesheet" href="style.css">\n</head>\n<body>\n  <h1>{name}</h1>\n  <script src="app.js"></script>\n</body>\n</html>\n',
                 "style.css": "body {\n  font-family: system-ui, sans-serif;\n  margin: 40px;\n}\n", "app.js": 'console.log("ready");\n'},
    "C program": {"main.c": '#include <stdio.h>\n\nint main(void) {\n    printf("Hello from C\\n");\n    return 0;\n}\n', "Makefile": "main: main.c\n\tcc -Wall -O2 -o main main.c\n\nrun: main\n\t./main\n"},
    "Mercury app (.mrc)": {"manifest.json": '{\n  "id": "org.example.{slug}",\n  "name": "{name}",\n  "version": "1.0.0",\n  "entry": "main.metal",\n  "permissions": ["display", "network"]\n}\n',
                           "main.metal": 'page "{name}"\n    heading "Hello from {name}"\n    text "Made in Mercury Metal."\nend\n'},
    "Empty folder": {},
}

def fill(body, name, slug): return body.replace("{name}", name).replace("{slug}", slug)

def run_command(folder, path):
    """What Run does for this project or file, as a shell line (run from the project folder), or None."""
    has = lambda n: os.path.exists(os.path.join(folder, n)); q = shlex.quote
    linux = sys.platform.startswith("linux"); frozen = getattr(sys, "frozen", False)
    py = "python" if os.name == "nt" else "python3"
    out = "/tmp/metallitor-run" if linux else q(os.path.join(tempfile.gettempdir(), "metallitor-run" + (".exe" if os.name == "nt" else "")))
    ext = os.path.splitext(path or "")[1].lower()
    if has("manifest.json") and has("run"): return "mercury build project"
    if has("package.json"):
        try: scripts = json.load(open(os.path.join(folder, "package.json"))).get("scripts", {})
        except (OSError, ValueError): scripts = {}
        return "npm run dev" if "dev" in scripts else "npm start"
    if has("Cargo.toml"): return "cargo run"
    if has("go.mod"): return "go run ."
    if has("Makefile") or has("makefile"): return "make run 2>/dev/null || make"
    if ext == ".metal": return f"{q(sys.executable)} --metal {q(path)}" if frozen else f"metal {q(path)}"
    if ext == ".py": return f"{py} {q(path)}"
    if ext in (".sh", ".bash"): return f"bash {q(path)}"
    if ext == ".c": return f"cc -Wall -o {out} {q(path)} && {out}"
    if ext in (".cpp", ".cc", ".cxx"): return f"c++ -Wall -o {out} {q(path)} && {out}"
    if ext == ".js": return f"node {q(path)}"
    if ext in (".html", ".htm"): return f"quicksilver {q(path)}" if linux else f"open {q(path)}"
    if ext == ".rs": return f"rustc -o {out} {q(path)} && {out}"
    if ext == ".go": return f"go run {q(path)}"
    if ext == ".lua": return f"lua {q(path)}"
    if has("main.py"): return f"{py} main.py"
    return None

def split_chain(line):
    """A Run line such as  cd 'x y' && clear && make run 2>/dev/null || make  as [(op, argv)], op being "", "&&" or "||"."""
    lx = shlex.shlex(line, posix=True, punctuation_chars="&|>"); lx.whitespace_split = True
    out, op, argv, toks = [], "", [], list(lx)
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in ("&&", "||"): out.append((op, argv)); op, argv = t, []
        elif t in (">", ">>"):
            if argv and argv[-1] in ("1", "2"): argv.pop()
            i += 1   # output redirection: the panel shows everything anyway
        else: argv.append(t)
        i += 1
    if argv: out.append((op, argv))
    return out

class RunPanel(Gtk.Box):
    """Run output for systems without VTE: shows what the program prints, and the line typed below goes to it (or runs as a command)."""
    __gsignals__ = {"child-exited": (GObject.SignalFlags.RUN_FIRST, None, (int,))}
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL); self.cwd = os.path.expanduser("~"); self.proc = None; self.steps = []; self.limit = 10000
        self.view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR); self.buf = self.view.get_buffer()
        sw = Gtk.ScrolledWindow(); sw.add(self.view); self.pack_start(sw, True, True, 0)
        self.entry = Gtk.Entry(placeholder_text="Input for the running program, or a command (cd, python, git...), then Enter")
        self.entry.connect("activate", self.on_enter); self.pack_start(self.entry, False, False, 0)
    def set_scrollback_lines(self, n): self.limit = n
    def set_font(self, f): self.view.override_font(f)
    def grab_focus(self): self.entry.grab_focus()
    def spawn_async(self, _pty, cwd, *_): self.cwd = cwd or self.cwd
    def write(self, text):
        self.buf.insert(self.buf.get_end_iter(), text)
        if self.buf.get_line_count() > self.limit: self.buf.delete(self.buf.get_start_iter(), self.buf.get_iter_at_line(self.buf.get_line_count() - self.limit))
        self.view.scroll_to_iter(self.buf.get_end_iter(), 0, False, 0, 0); return False
    def feed_child(self, data):
        for line in data.decode(errors="replace").replace("\x15", "").splitlines():
            if line.strip(): self.start(line)
    def on_enter(self, e):
        line = e.get_text(); e.set_text("")
        if self.proc and self.proc.poll() is None:
            self.write(line + "\n")
            try: self.proc.stdin.write((line + "\n").encode()); self.proc.stdin.flush()
            except OSError: pass
        elif line.strip(): self.write(f"> {line}\n"); self.start(line)
    def start(self, line):
        if self.proc and self.proc.poll() is None: self.proc.kill()
        try: self.steps = split_chain(line)
        except ValueError as ex: self.write(f"Can't read that line: {ex}\n"); return
        self.step(0)
    def step(self, rc):
        while self.steps:
            op, argv = self.steps.pop(0)
            if (op == "&&" and rc != 0) or (op == "||" and rc == 0): continue
            if argv[0] == "cd":
                d = os.path.join(self.cwd, os.path.expanduser(argv[1] if len(argv) > 1 else "~"))
                if os.path.isdir(d): self.cwd, rc = os.path.normpath(d), 0
                else: self.write(f"No folder called {d}\n"); rc = 1
                continue
            if argv[0] == "clear": self.buf.set_text(""); rc = 0; continue
            if argv[0] == "open" and os.name == "nt":
                try: os.startfile(os.path.join(self.cwd, argv[1])); rc = 0
                except (OSError, IndexError) as ex: self.write(f"{ex}\n"); rc = 1
                continue
            exe = shutil.which(argv[0]) or argv[0]
            env = dict(os.environ, PYTHONUNBUFFERED="1")
            try: self.proc = subprocess.Popen([exe] + argv[1:], cwd=self.cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError: self.write(f"{argv[0]} isn't installed, or isn't on PATH.\n"); rc = 127; continue
            threading.Thread(target=self.pump, args=(self.proc,), daemon=True).start(); return
        if rc: self.write(f"\n[exited with code {rc}]\n")
    def pump(self, p):
        for chunk in iter(lambda: p.stdout.read1(4096), b""): GLib.idle_add(self.write, chunk.decode(errors="replace"))
        rc = p.wait(); GLib.idle_add(lambda: (self.step(rc) if p is self.proc else None, False)[1])

def project_files(folder, limit=20000):
    out = []
    for d, dirs, files in os.walk(folder):
        dirs[:] = sorted(x for x in dirs if x not in SKIP and not x.startswith("."))
        out += [os.path.relpath(os.path.join(d, f), folder) for f in sorted(files)]
        if len(out) > limit: break
    return out

def fuzzy(q, items, n=60):
    """Quick open: every letter of q in order; tighter and earlier matches first."""
    q = q.lower().replace(" ", ""); res = []
    for it in items:
        s = it.lower(); i = start = -1; gaps = 0; ok = True
        for ch in q:
            j = s.find(ch, i + 1)
            if j < 0: ok = False; break
            if start < 0: start = j
            gaps += j - i - 1; i = j
        if ok: res.append((gaps + (0 if os.path.basename(s).startswith(q[:1]) else 5) + start * .01, it))
    return [it for _, it in sorted(res)[:n]]

class Doc:
    def __init__(self, ide, path):
        self.ide, self.path = ide, path; lm = GtkSource.LanguageManager.get_default()
        self.buf = GtkSource.Buffer(); self.view = GtkSource.View.new_with_buffer(self.buf)
        sch = GtkSource.StyleSchemeManager.get_default(); self.buf.set_style_scheme(sch.get_scheme("oblivion") or sch.get_scheme("classic"))
        for k, v in (("show_line_numbers", True), ("highlight_current_line", True), ("auto_indent", True), ("indent_on_tab", True), ("insert_spaces_instead_of_tabs", True), ("smart_home_end", GtkSource.SmartHomeEndType.BEFORE), ("show_right_margin", True)):
            getattr(self.view, "set_" + k)(v)
        self.view.set_tab_width(4); self.view.set_right_margin_position(100); self.view.set_monospace(True); self.view.set_left_margin(6)
        self.view.override_font(Pango.FontDescription(ide.conf.get("font", "Monospace 11")))
        self.buf.set_highlight_matching_brackets(True)
        comp = self.view.get_completion(); words = GtkSource.CompletionWords.new("Words", None); words.register(self.buf); comp.add_provider(words); ide.words.append(words)
        self.search = GtkSource.SearchContext.new(self.buf, ide.settings)
        if path:
            try: data = open(path, "rb").read()
            except OSError as e: data = b""; error(ide.w, "Couldn't open the file", str(e))
            if b"\0" in data[:8000]: raise ValueError("binary")
            text = data.decode("utf-8", "replace")
            self.buf.begin_not_undoable_action(); self.buf.set_text(text); self.buf.end_not_undoable_action(); self.buf.place_cursor(self.buf.get_start_iter())
            ct, _ = Gio.content_type_guess(path, data[:4000]); lang = lm.guess_language(path, ct)
            if lang and lang.get_id() == "python" and lm.get_language("python3"): lang = lm.get_language("python3")
            self.buf.set_language(lang)
            self.view.set_insert_spaces_instead_of_tabs("\t" not in text[:20000] and not path.endswith(("Makefile", "makefile", ".mk", ".go")))
        self.buf.set_modified(False); self.server = None; self.pending = None
        self.err_tag = self.buf.create_tag("lsp-error", underline=Pango.Underline.ERROR); self.warn_tag = self.buf.create_tag("lsp-warn", underline=Pango.Underline.ERROR, underline_rgba=Gdk.RGBA(1, .7, .2, 1))
        self.diags = []; self.view.set_has_tooltip(True); self.view.connect("query-tooltip", self.tooltip); self.attach()
        self.label = Gtk.Label(); self.tab = Gtk.Box(spacing=6); self.tab.pack_start(self.label, False, False, 0)
        x = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU); x.set_relief(Gtk.ReliefStyle.NONE); x.connect("clicked", lambda *_: ide.close(self)); self.tab.pack_start(x, False, False, 0); self.tab.show_all()
        self.buf.connect("modified-changed", lambda *_: self.retitle()); self.buf.connect("notify::cursor-position", lambda *_: ide.status_pos(self))
        self.page = scrolled(self.view); self.page.doc = self; self.retitle()
    def metal_check(self):
        self.metal_pending = None
        from mercury import metal
        self.show_diags([{"range": {"start": {"line": ln - 1, "character": 0}, "end": {"line": ln - 1, "character": 999}}, "severity": 1, "message": msg} for ln, msg in metal.check(self.text())])
        self.ide.on_switch(); return False
    def attach(self):
        lang = self.buf.get_language()
        if lang and lang.get_id() == "metal" and not getattr(self, "metal_on", False):
            self.metal_on = True; self.metal_pending = None
            self.buf.connect("changed", lambda *_: self.metal_pending or setattr(self, "metal_pending", GLib.timeout_add(300, self.metal_check))); GLib.idle_add(self.metal_check); return
        if self.server or not self.path or not lang: return
        self.server, self.lsp_lang = self.ide.lsp.for_lang(lang.get_id(), self.ide.folder or os.path.dirname(self.path))
        if not self.server: return
        self.server.open(self.path, self.lsp_lang, self.text()); self.view.get_completion().add_provider(LspCompletion(self))
        self.buf.connect("changed", lambda *_: self.pending or setattr(self, "pending", GLib.timeout_add(250, self.flush)))
    def flush(self):
        if self.pending: GLib.source_remove(self.pending) if self.pending is not True else None
        self.pending = None
        if self.server: self.server.change(self.path, self.text())
        return False
    def show_diags(self, diags):
        self.diags = diags; self.buf.remove_tag(self.err_tag, self.buf.get_start_iter(), self.buf.get_end_iter()); self.buf.remove_tag(self.warn_tag, self.buf.get_start_iter(), self.buf.get_end_iter())
        for dg in diags:
            r = dg["range"]; a = self.pos_iter(r["start"]); b = self.pos_iter(r["end"])
            if a.equal(b): b.forward_to_line_end()
            self.buf.apply_tag(self.err_tag if dg.get("severity", 1) == 1 else self.warn_tag, a, b)
    def pos_iter(self, p):
        it = self.buf.get_iter_at_line(min(p["line"], self.buf.get_line_count() - 1)); it.forward_chars(min(p["character"], max(0, it.get_chars_in_line() - 1))); return it
    def tooltip(self, view, x, y, kb, tip):
        bx, by = view.window_to_buffer_coords(Gtk.TextWindowType.TEXT, x, y); ok, it = view.get_iter_at_location(bx, by)
        if not ok: return False
        msgs = [dg["message"] for dg in self.diags if dg["range"]["start"]["line"] <= it.get_line() <= dg["range"]["end"]["line"]]
        if not msgs: return False
        tip.set_text("\n".join(msgs[:5])); return True
    def name(self): return os.path.basename(self.path) if self.path else "Untitled"
    def retitle(self):
        self.label.set_text(("● " if self.buf.get_modified() else "") + self.name()); self.label.set_tooltip_text(self.path or "Not saved yet")
    def text(self): return self.buf.get_text(self.buf.get_start_iter(), self.buf.get_end_iter(), True)
    def save(self, path=None):
        path = path or self.path
        if not path: return self.ide.save_as(self)
        try:
            tmp = path + ".metallitor-tmp"
            with open(tmp, "w", encoding="utf-8") as f: f.write(self.text())
            if os.path.exists(path): os.chmod(tmp, os.stat(path).st_mode & 0o7777)
            os.replace(tmp, path)
        except OSError as e: error(self.ide.w, "Couldn't save", str(e)); return False
        self.path = path; self.buf.set_modified(False); self.retitle()
        if not self.buf.get_language(): self.buf.set_language(GtkSource.LanguageManager.get_default().guess_language(path, None))
        if self.server: self.server.save(path)
        else: self.attach()
        self.ide.refresh_git(); return True

class IDE:
    def __init__(self, target=None):
        try: self.conf = json.load(open(CONF))
        except (OSError, ValueError): self.conf = {}
        self.folder = None; self.docs = []; self.words = []; self.git = {}; self.lsp = lsp.Manager(self.on_diag)
        self.settings = GtkSource.SearchSettings(); self.settings.set_wrap_around(True)
        self.w = window("Metallitor (public beta)", 1400, 880, "applications-development"); self.w.disconnect_by_func(Gtk.main_quit); self.w.connect("delete-event", self.on_quit)
        css = Gtk.CssProvider(); css.load_from_data(b".ml-side { background: #1b1d21; } .ml-root { background: #22252a; } textview, textview text { background-color: #1e2024; } notebook header { background: #22252a; } .ml-side treeview { background: #1b1d21; } .ml-status { padding: 3px 10px; font-size: 12px; opacity: .85; } .ml-bar { padding: 4px 6px; } .ml-find entry { min-width: 220px; }")
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); root.get_style_context().add_class("ml-root"); self.w.add(root)
        bar = Gtk.Box(spacing=4); bar.get_style_context().add_class("ml-bar"); root.pack_start(bar, False, False, 0)
        for icon, tip, fn in (("folder-new-symbolic", "New project (Ctrl+Shift+N)", self.new_project), ("folder-open-symbolic", "Open folder (Ctrl+Shift+O)", self.open_folder), ("document-new-symbolic", "New file (Ctrl+N)", self.new_file),
                              ("document-open-symbolic", "Open file (Ctrl+O)", self.open_file_dialog), ("document-save-symbolic", "Save (Ctrl+S)", lambda: self.cur() and self.cur().save()),
                              ("edit-find-symbolic", "Find in file (Ctrl+F)", self.show_find), ("system-search-symbolic", "Find in project (Ctrl+Shift+F)", self.find_in_project), ("go-jump-symbolic", "Quick open (Ctrl+P)", self.quick_open)):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.SMALL_TOOLBAR); b.set_relief(Gtk.ReliefStyle.NONE); b.set_tooltip_text(tip); b.connect("clicked", lambda _b, f=fn: f()); bar.pack_start(b, False, False, 0)
        self.run_btn = Gtk.Button(label="▶  Run"); self.run_btn.set_tooltip_text("Run the project or this file (F5)"); self.run_btn.get_style_context().add_class("suggested-action"); self.run_btn.connect("clicked", lambda *_: self.run()); bar.pack_end(self.run_btn, False, False, 0)
        tb = Gtk.ToggleButton(); tb.add(Gtk.Image.new_from_icon_name("utilities-terminal-symbolic", Gtk.IconSize.SMALL_TOOLBAR)); tb.set_relief(Gtk.ReliefStyle.NONE); tb.set_tooltip_text("Terminal (Ctrl+`)"); bar.pack_end(tb, False, False, 0); self.term_btn = tb
        self.outer = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL); root.pack_start(self.outer, True, True, 0)
        # project tree
        self.store = Gtk.TreeStore(str, str, str, str)   # name, path, icon, colour
        self.tree = Gtk.TreeView(model=self.store); self.tree.set_headers_visible(False); self.tree.set_enable_search(True); self.tree.set_search_column(0)
        col = Gtk.TreeViewColumn(); ic = Gtk.CellRendererPixbuf(); tx = Gtk.CellRendererText(); col.pack_start(ic, False); col.pack_start(tx, True)
        col.add_attribute(ic, "icon-name", 2); col.add_attribute(tx, "text", 0); col.add_attribute(tx, "foreground", 3); self.tree.append_column(col)
        self.tree.connect("row-activated", self.on_row); self.tree.connect("row-expanded", self.on_expand); self.tree.connect("button-press-event", self.tree_menu)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); side.get_style_context().add_class("ml-side")
        self.proj_lbl = Gtk.Label(xalign=0); self.proj_lbl.set_margin_start(10); self.proj_lbl.set_margin_top(6); self.proj_lbl.set_margin_bottom(4); self.proj_lbl.set_ellipsize(Pango.EllipsizeMode.END); side.pack_start(self.proj_lbl, False, False, 0)
        side.pack_start(scrolled(self.tree), True, True, 0); side.set_size_request(240, -1); self.outer.pack1(side, False, False)
        # editors over the bottom panel
        self.vpane = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL); self.outer.pack2(self.vpane, True, False); self.outer.set_position(260)
        ed = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.nb = Gtk.Notebook(); self.nb.set_scrollable(True); self.nb.connect("switch-page", lambda nb, page, n: GLib.idle_add(self.on_switch)); ed.pack_start(self.nb, True, True, 0)
        self.welcome = Gtk.Label(); self.welcome.set_markup("<span size='x-large' weight='bold'>Metallitor</span>\n\nCtrl+Shift+N  new project\nCtrl+Shift+O  open a folder\nCtrl+P  quick open    F5  run"); self.welcome.set_justify(Gtk.Justification.CENTER); self.welcome.get_style_context().add_class("dim-label")
        self.nb.append_page(self.welcome, Gtk.Label(label="Start")); self.nb.set_show_tabs(False)
        ed.pack_start(self.find_bar(), False, False, 0)
        self.vpane.pack1(ed, True, False)
        # bottom: terminal and search results
        self.bottom = Gtk.Notebook(); self.term = Vte.Terminal() if Vte else RunPanel(); self.term.set_scrollback_lines(10000); self.term.set_font(Pango.FontDescription("Monospace 10"))
        self.term.connect("child-exited", lambda *_: GLib.timeout_add(300, lambda: (self.spawn_shell(), False)[1])); self.bottom.append_page(self.term, Gtk.Label(label="Terminal"))
        self.results = Gtk.ListStore(str, str, int, str); rv = Gtk.TreeView(model=self.results); rv.set_headers_visible(False); r = Gtk.CellRendererText(); r.set_property("ellipsize", Pango.EllipsizeMode.END)
        rv.append_column(Gtk.TreeViewColumn("", r, markup=0)); rv.connect("row-activated", lambda v, p, c: self.open_path(os.path.join(self.folder or "", self.results[p][1]), self.results[p][2]))
        self.bottom.append_page(scrolled(rv), Gtk.Label(label="Search results")); self.bottom.set_no_show_all(True)
        self.vpane.pack2(self.bottom, False, False)
        tb.connect("toggled", lambda b: self.show_bottom(b.get_active()))
        st = Gtk.Box(spacing=16); st.get_style_context().add_class("ml-status"); root.pack_start(st, False, False, 0)
        self.st_branch = Gtk.Label(xalign=0); self.st_pos = Gtk.Label(); self.st_lang = Gtk.Label(); st.pack_start(self.st_branch, False, False, 0); st.pack_end(self.st_lang, False, False, 0); st.pack_end(self.st_pos, False, False, 0)
        self.keys(); self.w.show_all(); self.find_box.hide(); self.spawn_shell()
        if target and os.path.isdir(target): self.load_folder(target)
        elif target: self.load_folder(os.path.dirname(os.path.abspath(target))); self.open_path(os.path.abspath(target))
        elif self.conf.get("folder") and os.path.isdir(self.conf["folder"]):
            self.load_folder(self.conf["folder"])
            for p in self.conf.get("open", []):
                if os.path.isfile(p): self.open_path(p)
        GLib.timeout_add_seconds(5, lambda: (self.refresh_git(), True)[1])
    # ---- keys
    def keys(self):
        ag = Gtk.AccelGroup(); self.w.add_accel_group(ag)
        for key, mod, fn in (("s", "<Control>", lambda: self.cur() and self.cur().save()), ("s", "<Control><Shift>", lambda: self.cur() and self.save_as(self.cur())), ("n", "<Control>", self.new_file),
                             ("n", "<Control><Shift>", self.new_project), ("o", "<Control>", self.open_file_dialog), ("o", "<Control><Shift>", self.open_folder), ("w", "<Control>", lambda: self.cur() and self.close(self.cur())),
                             ("p", "<Control>", self.quick_open), ("f", "<Control>", self.show_find), ("h", "<Control>", lambda: self.show_find(replace=True)), ("f", "<Control><Shift>", self.find_in_project),
                             ("g", "<Control>", self.goto_line), ("slash", "<Control>", self.toggle_comment), ("F5", "", self.run), ("grave", "<Control>", lambda: self.term_btn.set_active(not self.term_btn.get_active())),
                             ("Escape", "", lambda: self.find_box.hide()), ("Page_Down", "<Control>", lambda: self.nb.next_page()), ("Page_Up", "<Control>", lambda: self.nb.prev_page()),
                             ("F12", "", self.definition), ("F2", "", self.rename_symbol), ("i", "<Control><Shift>", self.format_doc), ("F8", "", self.next_problem),
                             ("plus", "<Control>", lambda: self.zoom(1)), ("equal", "<Control>", lambda: self.zoom(1)), ("minus", "<Control>", lambda: self.zoom(-1))):
            k, m = Gtk.accelerator_parse(mod + key); ag.connect(k, m, Gtk.AccelFlags.VISIBLE, lambda *_a, f=fn: (f(), True)[1])
    # ---- project
    def load_folder(self, folder):
        self.folder = os.path.abspath(folder); self.store.clear(); self.fill(None, self.folder); self.proj_lbl.set_markup(f"<b>{GLib.markup_escape_text(os.path.basename(self.folder))}</b>")
        self.w.set_title(f"{os.path.basename(self.folder)} — Metallitor (public beta)"); self.files_cache = None; self.refresh_git()
        self.term.feed_child(f"cd {shlex.quote(self.folder)} && clear\n".encode())
    def fill(self, parent, path):
        try: names = sorted(os.listdir(path), key=lambda n: (not os.path.isdir(os.path.join(path, n)), n.lower()))
        except OSError: return
        for n in names:
            if n in SKIP or n.startswith(".") and n not in (".gitignore", ".env.example"): continue
            p = os.path.join(path, n); isd = os.path.isdir(p) and not os.path.islink(p)
            it = self.store.append(parent, [n, p, "folder-symbolic" if isd else "text-x-generic-symbolic", self.git_colour(p)])
            if isd: self.store.append(it, ["", "", "", None])   # placeholder until opened
    def on_expand(self, tv, it, path):
        c = self.store.iter_children(it)
        if c and not self.store[c][1]: self.store.remove(c); self.fill(it, self.store[it][1])
    def on_row(self, tv, path, col):
        p = self.store[path][1]
        if os.path.isdir(p): tv.collapse_row(path) if tv.row_expanded(path) else tv.expand_row(path, False)
        else: self.open_path(p)
    def reload_tree(self):
        if self.folder: self.load_folder_keep()
    def load_folder_keep(self): self.store.clear(); self.fill(None, self.folder); self.files_cache = None
    def tree_menu(self, tv, e):
        if e.button != 3: return False
        hit = tv.get_path_at_pos(int(e.x), int(e.y)); p = self.store[hit[0]][1] if hit else self.folder
        if not p: return True
        base = p if os.path.isdir(p) else os.path.dirname(p)
        def mk(kind):
            n = ask(self.w, "New " + kind, "Name", "")
            if not n or "/" in n: return
            t = os.path.join(base, n)
            if os.path.exists(t): return error(self.w, "That name is taken")
            os.makedirs(t) if kind == "folder" else open(t, "x").close(); self.load_folder_keep()
            if kind == "file": self.open_path(t)
        def rename():
            n = ask(self.w, "Rename", "New name", os.path.basename(p))
            if n and "/" not in n and n != os.path.basename(p):
                t = os.path.join(os.path.dirname(p), n)
                if os.path.exists(t): return error(self.w, "That name is taken")
                os.rename(p, t)
                for d in self.docs:
                    if d.path == p: d.path = t; d.retitle()
                self.load_folder_keep()
        def trash():
            if confirm(self.w, f"Move {os.path.basename(p)} to the Trash?", "You can get it back from the Trash.", "Move to Trash"):
                try: Gio.File.new_for_path(p).trash(None)
                except GLib.Error as ex: return error(self.w, "Couldn't move it to the Trash", ex.message)
                self.load_folder_keep()
        items = [("New file…", lambda: mk("file")), ("New folder…", lambda: mk("folder"))]
        if hit: items += [(None, None), ("Rename…", rename), ("Move to Trash", trash), (None, None), ("Open terminal here", lambda: (self.term_btn.set_active(True), self.term.feed_child(f"cd {shlex.quote(base)}\n".encode())))]
        popup(e, items, tv); return True
    # ---- documents
    def cur(self):
        pg = self.nb.get_nth_page(self.nb.get_current_page()); return getattr(pg, "doc", None)
    def open_path(self, path, line=None):
        for d in self.docs:
            if d.path == path: self.nb.set_current_page(self.nb.page_num(d.page)); self.goto(d, line); return d
        try: d = Doc(self, path)
        except ValueError: launch(["xdg-open", path]); return None
        self.add_doc(d); self.goto(d, line); return d
    def add_doc(self, d):
        if self.nb.page_num(self.welcome) >= 0: self.nb.remove_page(self.nb.page_num(self.welcome)); self.nb.set_show_tabs(True)
        self.docs.append(d); n = self.nb.append_page(d.page, d.tab); self.nb.set_tab_reorderable(d.page, True); d.page.show_all(); self.nb.set_current_page(n); d.view.grab_focus()
    def goto(self, d, line):
        if line:
            it = d.buf.get_iter_at_line(max(line - 1, 0)); d.buf.place_cursor(it); GLib.idle_add(lambda: (d.view.scroll_to_iter(it, .2, True, 0, .3), False)[1])
    def new_file(self): self.add_doc(Doc(self, None))
    def open_file_dialog(self):
        dlg = Gtk.FileChooserNative.new("Open file", self.w, Gtk.FileChooserAction.OPEN, "Open", "Cancel"); dlg.set_current_folder(self.folder or os.path.expanduser("~"))
        if dlg.run() == Gtk.ResponseType.ACCEPT: self.open_path(dlg.get_filename())
    def open_folder(self):
        dlg = Gtk.FileChooserNative.new("Open folder", self.w, Gtk.FileChooserAction.SELECT_FOLDER, "Open", "Cancel"); dlg.set_current_folder(os.path.expanduser("~/Projects") if os.path.isdir(os.path.expanduser("~/Projects")) else os.path.expanduser("~"))
        if dlg.run() == Gtk.ResponseType.ACCEPT: self.load_folder(dlg.get_filename())
    def save_as(self, d):
        dlg = Gtk.FileChooserNative.new("Save as", self.w, Gtk.FileChooserAction.SAVE, "Save", "Cancel"); dlg.set_do_overwrite_confirmation(True); dlg.set_current_folder(self.folder or os.path.expanduser("~")); dlg.set_current_name(d.name())
        if dlg.run() != Gtk.ResponseType.ACCEPT: return False
        ok = d.save(dlg.get_filename()); self.load_folder_keep() if ok and self.folder else None; return ok
    def ask_save(self, d):
        """True when it's fine to close d."""
        if not d.buf.get_modified(): return True
        from trident import aquatica as AQ
        r = AQ.dialog(self.w, f"Save changes to {d.name()}?", "Your changes are lost if you don't save them.", (("Cancel", None), ("Don't save", False), ("Save", True)))
        return d.save() if r is True else r is False
    def close(self, d):
        if d not in self.docs or not self.ask_save(d): return
        self.nb.remove_page(self.nb.page_num(d.page)); self.docs.remove(d)
        if d.server: d.server.close(d.path)
        if not self.docs: self.nb.append_page(self.welcome, Gtk.Label(label="Start")); self.nb.set_show_tabs(False); self.welcome.show()
    def on_quit(self, *_):
        for d in list(self.docs):
            self.nb.set_current_page(self.nb.page_num(d.page))
            if not self.ask_save(d): return True
        try:
            os.makedirs(os.path.dirname(CONF), exist_ok=True); json.dump({**self.conf, "folder": self.folder, "open": [d.path for d in self.docs if d.path]}, open(CONF, "w"))
        except OSError: pass
        self.lsp.stop(); Gtk.main_quit(); return False
    # ---- language servers
    def on_diag(self, path, diags):
        for d in self.docs:
            if d.path and os.path.abspath(d.path) == path: d.show_diags(diags)
        self.on_switch()
    def _req(self, method, extra=None, cb=None):
        d = self.cur()
        if not d or not d.server:
            miss = d and d.buf.get_language() and self.lsp.missing(d.buf.get_language().get_id())
            return error(self.w, "No language server for this file", f"Install {miss} to turn this on." if miss else "This kind of file has no language server.")
        d.flush(); it = d.buf.get_iter_at_mark(d.buf.get_insert()); params = d.server.at(d.path, it.get_line(), it.get_line_offset()); params.update(extra or {})
        d.server.request(method, params, lambda r: cb(d, r))
    def definition(self):
        def got(d, r):
            r = (r[0] if isinstance(r, list) and r else r) or None
            if not r: return error(self.w, "No definition found")
            u = r.get("uri") or r.get("targetUri"); rg = r.get("range") or r.get("targetSelectionRange"); nd = self.open_path(lsp.path_of(u), rg["start"]["line"] + 1)
            if nd: it = nd.pos_iter(rg["start"]); nd.buf.place_cursor(it)
        self._req("textDocument/definition", cb=got)
    def rename_symbol(self):
        new = ask(self.w, "Rename symbol", "New name:")
        if not new: return
        def got(d, r):
            if not r: return error(self.w, "Couldn't rename that")
            changes = r.get("changes") or {dc["textDocument"]["uri"]: dc["edits"] for dc in r.get("documentChanges", []) if "edits" in dc}
            for u, edits in changes.items():
                nd = self.open_path(lsp.path_of(u))
                if nd: lsp.apply_edits(nd.buf, edits)
        self._req("textDocument/rename", {"newName": new}, got)
    def format_doc(self):
        d = self.cur()
        if d and d.buf.get_language() and d.buf.get_language().get_id() == "metal":   # Mercury Metal formats itself
            from mercury import metal
            new = metal.format_source(d.text())
            if new != d.text():
                ins = d.buf.get_iter_at_mark(d.buf.get_insert()).get_line(); d.buf.begin_user_action(); d.buf.set_text(new); d.buf.end_user_action(); self.goto(d, ins + 1)
            return
        if not d or not d.server: return self._req("textDocument/formatting")
        d.flush(); d.server.request("textDocument/formatting", {"textDocument": {"uri": lsp.uri(d.path)}, "options": {"tabSize": d.view.get_tab_width(), "insertSpaces": d.view.get_insert_spaces_instead_of_tabs()}},
                                    lambda r: r and lsp.apply_edits(d.buf, r))
    def next_problem(self):
        d = self.cur()
        if not d or not d.diags: return
        line = d.buf.get_iter_at_mark(d.buf.get_insert()).get_line(); ds = sorted(d.diags, key=lambda x: x["range"]["start"]["line"])
        nxt = next((x for x in ds if x["range"]["start"]["line"] > line), ds[0]); self.goto(d, nxt["range"]["start"]["line"] + 1)
    def on_switch(self):
        d = self.cur(); self.status_pos(d)
        lang = d.buf.get_language() if d else None; e = sum(1 for x in d.diags if x.get("severity", 1) == 1) if d else 0; wn = len(d.diags) - e if d else 0
        probs = (f"{e} error{'s' * (e != 1)}" if e else "") + (", " if e and wn else "") + (f"{wn} warning{'s' * (wn != 1)}" if wn else "")
        self.st_lang.set_text((lang.get_name() if lang else ("Plain text" if d else "")) + (f"  ·  {probs}" if probs else ""))
    def status_pos(self, d):
        if d is None or d is not self.cur(): self.st_pos.set_text("") if d is None else None; return
        it = d.buf.get_iter_at_mark(d.buf.get_insert()); self.st_pos.set_text(f"Line {it.get_line() + 1}, Column {it.get_line_offset() + 1}")
    def zoom(self, step):
        fd = Pango.FontDescription(self.conf.get("font", "Monospace 11")); size = max(7, min(32, fd.get_size() // Pango.SCALE + step)); fd.set_size(size * Pango.SCALE); self.conf["font"] = fd.to_string()
        for d in self.docs: d.view.override_font(fd)
    # ---- editing helpers
    def goto_line(self):
        d = self.cur(); n = d and ask(self.w, "Go to line", "Line number", "")
        if n and n.strip().isdigit(): self.goto(d, int(n))
    def toggle_comment(self):
        d = self.cur()
        if not d: return
        lang = d.buf.get_language(); mark = COMMENT.get(lang.get_id() if lang else "", "#")
        b = d.buf; s, e = b.get_selection_bounds() or (b.get_iter_at_mark(b.get_insert()),) * 2
        first, last = s.get_line(), e.get_line() - (1 if e.get_line_offset() == 0 and e.get_line() > s.get_line() else 0)
        lines = [b.get_text(b.get_iter_at_line(i), (lambda it: (it.forward_to_line_end() if not it.ends_line() else None, it)[1])(b.get_iter_at_line(i)), True) for i in range(first, last + 1)]
        on = all(l.lstrip().startswith(mark) for l in lines if l.strip())
        b.begin_user_action()
        for i, l in zip(range(first, last + 1), lines):
            if not l.strip(): continue
            st = b.get_iter_at_line(i); ind = len(l) - len(l.lstrip()); st.forward_chars(ind)
            if on:
                en = st.copy(); en.forward_chars(len(mark) + (1 if l.lstrip()[len(mark):len(mark) + 1] == " " else 0)); b.delete(st, en)
            else: b.insert(st, mark + " ")
        b.end_user_action()
    # ---- find / replace
    def find_bar(self):
        box = Gtk.Box(spacing=6); box.get_style_context().add_class("ml-find"); box.set_margin_start(6); box.set_margin_end(6); box.set_margin_top(4); box.set_margin_bottom(4)
        self.f_entry = Gtk.SearchEntry(); self.f_entry.set_placeholder_text("Find"); self.r_entry = Gtk.Entry(); self.r_entry.set_placeholder_text("Replace with")
        self.f_case = Gtk.CheckButton(label="Match case"); self.f_regex = Gtk.CheckButton(label="Regex"); self.f_count = Gtk.Label()
        def sync(*_):
            self.settings.set_search_text(self.f_entry.get_text() or None); self.settings.set_case_sensitive(self.f_case.get_active()); self.settings.set_regex_enabled(self.f_regex.get_active()); GLib.timeout_add(120, lambda: (self.count(), False)[1])
        for w_ in (self.f_entry,): w_.connect("search-changed", sync)
        for w_ in (self.f_case, self.f_regex): w_.connect("toggled", sync)
        self.f_entry.connect("activate", lambda *_: self.find_next()); self.r_entry.connect("activate", lambda *_: self.replace_one())
        box.pack_start(self.f_entry, False, False, 0)
        for lbl, fn in (("↑", lambda: self.find_next(back=True)), ("↓", self.find_next)): b = Gtk.Button(label=lbl); b.connect("clicked", lambda _b, f=fn: f()); box.pack_start(b, False, False, 0)
        box.pack_start(self.f_case, False, False, 0); box.pack_start(self.f_regex, False, False, 0); box.pack_start(self.f_count, False, False, 0)
        self.r_widgets = [self.r_entry]
        for lbl, fn in (("Replace", self.replace_one), ("Replace all", self.replace_all)): b = Gtk.Button(label=lbl); b.connect("clicked", lambda _b, f=fn: f()); box.pack_start(b, False, False, 0); self.r_widgets.append(b)
        box.pack_start(self.r_entry, False, False, 0); box.reorder_child(self.r_entry, 6)
        x = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU); x.set_relief(Gtk.ReliefStyle.NONE); x.connect("clicked", lambda *_: box.hide()); box.pack_end(x, False, False, 0)
        self.find_box = box; box.set_no_show_all(False); return box
    def show_find(self, replace=False):
        d = self.cur()
        if not d: return
        if d.buf.get_has_selection(): s, e = d.buf.get_selection_bounds(); t = d.buf.get_text(s, e, True); "\n" not in t and self.f_entry.set_text(t)
        self.find_box.show_all(); [w_.set_visible(replace) for w_ in self.r_widgets]; self.f_entry.grab_focus()
    def count(self):
        d = self.cur(); n = d.search.get_occurrences_count() if d else -1; self.f_count.set_text("" if n < 0 or not self.f_entry.get_text() else f"{n} found")
    def find_next(self, back=False):
        d = self.cur()
        if not d: return
        b = d.buf; s, e = b.get_selection_bounds() or (b.get_iter_at_mark(b.get_insert()),) * 2
        ok, ms, me, _w = d.search.backward(s) if back else d.search.forward(e)
        if ok: b.select_range(ms, me); d.view.scroll_to_iter(ms, .2, False, 0, 0)
    def replace_one(self):
        d = self.cur()
        if not d: return
        if d.buf.get_has_selection():
            s, e = d.buf.get_selection_bounds()
            try: d.search.replace(s, e, self.r_entry.get_text(), -1)
            except GLib.Error: pass
        self.find_next()
    def replace_all(self):
        d = self.cur()
        if d:
            try: n = d.search.replace_all(self.r_entry.get_text(), -1); self.f_count.set_text(f"Replaced {n}")
            except GLib.Error as ex: self.f_count.set_text(ex.message)
    def find_in_project(self):
        if not self.folder: return error(self.w, "Open a folder first", "Find in project searches the folder that's open.")
        q = ask(self.w, "Find in project", "Text to find", "")
        if not q: return
        self.results.clear(); self.show_bottom(True); self.bottom.set_current_page(1); self.term_btn.set_active(True)
        def work():
            a = ["git", "-C", self.folder, "grep", "-n", "-I", "--untracked", "-F", "-e", q] if os.path.isdir(os.path.join(self.folder, ".git")) else ["grep", "-rnIF", *[f"--exclude-dir={x}" for x in SKIP], "-e", q, "."]
            r = subprocess.run(a, cwd=self.folder, capture_output=True, text=True, timeout=30); return r.stdout.splitlines()[:2000]
        def show(lines):
            for l in lines:
                m = re.match(r"(?:\./)?(.+?):(\d+):(.*)", l)
                if m:
                    t = GLib.markup_escape_text(m.group(3).strip()[:200]); self.results.append([f"<b>{GLib.markup_escape_text(m.group(1))}</b>:{m.group(2)}  {t}", m.group(1), int(m.group(2)), ""])
            if not lines: self.results.append(["Nothing found.", "", 0, ""])
        run_async(work, show)
    def quick_open(self):
        if not self.folder: return self.open_file_dialog()
        if not getattr(self, "files_cache", None): self.files_cache = project_files(self.folder)
        dlg = Gtk.Dialog(title="Quick open", transient_for=self.w, modal=True); dlg.set_default_size(620, 420); box = dlg.get_content_area(); e = Gtk.SearchEntry(); box.pack_start(e, False, False, 6)
        ls = Gtk.ListStore(str); v = Gtk.TreeView(model=ls); v.set_headers_visible(False); v.append_column(Gtk.TreeViewColumn("", Gtk.CellRendererText(), text=0)); box.pack_start(scrolled(v), True, True, 0)
        def upd(*_):
            ls.clear(); [ls.append([f]) for f in (fuzzy(e.get_text(), self.files_cache) if e.get_text() else self.files_cache[:60])]
            if len(ls): v.set_cursor(Gtk.TreePath(0))
        def pick(*_):
            m, it = v.get_selection().get_selected()
            if it: dlg.destroy(); self.open_path(os.path.join(self.folder, m[it][0]))
        def key(_w, ev):
            if ev.keyval in (Gdk.KEY_Down, Gdk.KEY_Up):
                m, it = v.get_selection().get_selected(); n = (m.get_path(it)[0] if it else -1) + (1 if ev.keyval == Gdk.KEY_Down else -1)
                if 0 <= n < len(ls): v.set_cursor(Gtk.TreePath(n))
                return True
            return False
        e.connect("search-changed", upd); e.connect("activate", pick); e.connect("key-press-event", key); v.connect("row-activated", pick); upd(); dlg.show_all(); e.grab_focus()
    # ---- run, terminal, git
    def spawn_shell(self):
        if Vte is None: self.term.cwd = self.folder or os.path.expanduser("~"); return
        self.term.spawn_async(Vte.PtyFlags.DEFAULT, self.folder or os.path.expanduser("~"), [os.environ.get("SHELL", "/bin/bash")], None, GLib.SpawnFlags.DEFAULT, None, None, -1, None, None, None)
    def show_bottom(self, on):
        if on: self.bottom.set_no_show_all(False); self.bottom.show_all(); self.vpane.set_position(max(self.vpane.get_allocated_height() - 260, 200)); self.term.grab_focus() if self.bottom.get_current_page() == 0 else None
        else: self.bottom.hide()
        if self.term_btn.get_active() != on: self.term_btn.set_active(on)
    def run(self):
        for d in self.docs:
            if d.buf.get_modified() and d.path: d.save()
        d = self.cur(); folder = self.folder or (os.path.dirname(d.path) if d and d.path else None)
        cmd = run_command(folder, d.path if d else None) if folder else None
        if not cmd: return error(self.w, "Nothing to run", "Open a project folder, or a file such as .py, .c, .js, .sh or .html.")
        self.term_btn.set_active(True); self.bottom.set_current_page(0)
        self.term.feed_child(f"\x15cd {shlex.quote(folder)} && clear && {cmd}\n".encode()); self.term.grab_focus()
    def git_colour(self, p):
        st = self.git.get(p); return {"M": "#ffd479", "A": "#9fe8a8", "?": "#9fe8a8", "D": "#ff8a80"}.get(st[:1] if st else "", None)
    def refresh_git(self):
        if not self.folder or not os.path.isdir(os.path.join(self.folder, ".git")): self.st_branch.set_text(""); return True
        def work():
            b = subprocess.run(["git", "-C", self.folder, "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
            s = subprocess.run(["git", "-C", self.folder, "status", "--porcelain"], capture_output=True, text=True).stdout.splitlines()
            return b, {os.path.join(self.folder, l[3:].split(" -> ")[-1]): (l[:2].strip() or "M") for l in s}
        def show(r):
            b, st = r; changed = st != self.git; self.git = st
            self.st_branch.set_text(f"⎇ {b or 'detached'}" + (f"  ·  {len(st)} changed" if st else ""))
            if changed:
                def walk(m, path, it): m[it][3] = self.git_colour(m[it][1]); return False
                self.store.foreach(walk)
        run_async(work, show); return True
    # ---- new project
    def new_project(self):
        from trident import aquatica as AQ
        names = list(TEMPLATES); kind = AQ.dialog(self.w, "New project", "Pick a starting point. It goes in your Projects folder.", tuple((n, n) for n in names[:3]) + (("More…", "more"),))
        if kind == "more": kind = AQ.dialog(self.w, "New project", "", tuple((n, n) for n in names[3:]))
        if not kind or kind not in TEMPLATES: return
        name = ask(self.w, "Project name", "Name", "my-project")
        if not name: return
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"; base = os.path.expanduser("~/Projects"); t = os.path.join(base, slug); n = 2
        while os.path.exists(t): t = os.path.join(base, f"{slug}-{n}"); n += 1
        os.makedirs(t)
        for fn, body in TEMPLATES[kind].items():
            with open(os.path.join(t, fn), "w") as f: f.write(fill(body, name, slug.replace("-", "")))
            if fn == "run": os.chmod(os.path.join(t, fn), 0o755)
        subprocess.run(["git", "init", "-q", t], capture_output=True)
        self.load_folder(t); first = next(iter(TEMPLATES[kind]), None)
        if first: self.open_path(os.path.join(t, "main.py" if "main.py" in TEMPLATES[kind] else first))

def _selftest():
    import tempfile
    assert fuzzy("mpy", ["src/main.py", "README.md", "map.yaml"])[0] in ("src/main.py", "map.yaml")
    assert fuzzy("readme", ["a/b.c", "README.md"]) == ["README.md"]
    with tempfile.TemporaryDirectory() as t:
        assert run_command(t, os.path.join(t, "x.py")).startswith(("python3 ", "python "))
        open(os.path.join(t, "Cargo.toml"), "w").close(); assert run_command(t, None) == "cargo run"
        os.makedirs(os.path.join(t, "node_modules/x")); open(os.path.join(t, "node_modules/x/y.js"), "w").close(); open(os.path.join(t, "a.c"), "w").close()
        assert project_files(t) == ["Cargo.toml", "a.c"], project_files(t)
    assert split_chain("cd '/a b' && clear && make run 2>/dev/null || make") == [("", ["cd", "/a b"]), ("&&", ["clear"]), ("&&", ["make", "run"]), ("||", ["make"])]
    assert split_chain("python3 'C:\\Users\\x y\\a.py'") == [("", ["python3", "C:\\Users\\x y\\a.py"])]
    for k, files in TEMPLATES.items():
        for body in files.values(): assert "{name}" not in fill(body, "N", "n") and "{slug}" not in fill(body, "N", "n")
    print("selftest ok")

if __name__ == "__main__":
    if "--selftest" in sys.argv: _selftest()
    else: IDE(sys.argv[1] if len(sys.argv) > 1 else None); Gtk.main()
