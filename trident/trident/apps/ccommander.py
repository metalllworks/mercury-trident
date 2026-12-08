#!/usr/bin/env python3
"""cCommander: the advanced terminal. Tabs, split panes, Mercury autocomplete and history, highlighting, search, output filtering, scripting, saved sessions."""
import json, os, re, sys
from trident.apps.base import *
gi.require_version("Vte", "2.91"); from gi.repository import Vte
SESS = os.path.expanduser("~/.local/state/mercury/ccommander-sessions.json")
HL = {r"\b(error|failed|failure|fatal|denied|refused)\b": "#ff6b6b", r"\b(warning|warn)\b": "#ffcf6b", r"\b(ok|done|success|passed)\b": "#8ae68a"}
class Pane(Gtk.Box):
    def __init__(self, app, cwd=None, cmd=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL); self.app = app; self.t = Term.make(argv=cmd or ["mercury", "--herminical", "--tier", "ccommander"], cwd=cwd); self.t.connect("child-exited", lambda *_: app.pane_closed(self)); self.pack_start(self.t, True, True, 0); self.t.connect("focus-in-event", lambda *_: setattr(app, "active", self)); self.highlight()
    def highlight(self):
        # Syntax highlighting: Vte's regex match rules underline keywords as they appear in output.
        for p in HL:
            try: rx = Vte.Regex.new_for_match(f"(?i){p}", -1, 0x00000400); tag = self.t.match_add_regex(rx, 0); self.t.match_set_cursor_name(tag, "text")
            except GLib.Error: pass
    def cwd(self):
        u = self.t.get_current_directory_uri()
        return GLib.filename_from_uri(u)[0] if u else None
    def feed(self, s): self.t.feed_child(s.encode())
class App:
    def __init__(self):
        self.w = window("cCommander", 1180, 760); self.active = None; o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); self.w.add(o); tb = Gtk.Toolbar(); o.pack_start(tb, False, False, 0)
        for lbl, fn in (("New tab", lambda *_: self.new_tab()), ("Split right", lambda *_: self.split(Gtk.Orientation.HORIZONTAL)), ("Split down", lambda *_: self.split(Gtk.Orientation.VERTICAL)), ("Filter output", lambda *_: self.filter_dialog()), ("Run script", lambda *_: self.script()), ("Save session", lambda *_: self.save_session()), ("Load session", lambda *_: self.load_session())):
            b = Gtk.ToolButton(label=lbl); b.set_is_important(True); b.connect("clicked", fn); tb.insert(b, -1)
        self.nb = Gtk.Notebook(); self.nb.set_scrollable(True); o.pack_start(self.nb, True, True, 0)
        bar = Gtk.Box(spacing=6, margin=4); self.search = Gtk.SearchEntry(); self.search.set_placeholder_text("Search this terminal's output"); self.search.connect("activate", self.do_search); self.search.connect("search-changed", self.do_search); bar.pack_start(self.search, True, True, 0); o.pack_start(bar, False, False, 0)
        ib = Gtk.Box(spacing=6, margin=4); ib.pack_start(Gtk.Label(label="Mercury:"), False, False, 0); self.inp = Gtk.Entry(); self.inp.set_placeholder_text("Type a Mercury command or anything in plain words. Tab completes, Up and Down go through history."); self.inp.connect("activate", self.run_mercury); self.inp.connect("key-press-event", self.inp_key); ib.pack_start(self.inp, True, True, 0); o.pack_start(ib, False, False, 0)
        self.hist = self.load_hist(); self.hi = len(self.hist); self.setup_completion(); self.new_tab(); self.w.connect("key-press-event", self.global_key); self.w.show_all()
    def setup_completion(self):
        from mercury.engine import Mercury
        from mercury.registry import REG, ALIAS
        Mercury(out=lambda s: None)
        st = Gtk.ListStore(str); [st.append([n]) for n in sorted(set(REG) | set(ALIAS))]; c = Gtk.EntryCompletion(); c.set_model(st); c.set_text_column(0); c.set_inline_completion(True); c.set_popup_completion(True); self.inp.set_completion(c); self.names = sorted(set(REG) | set(ALIAS))
    def load_hist(self):
        try: return open(os.path.expanduser("~/.local/state/mercury/history")).read().splitlines()[-1000:]
        except OSError: return []
    def inp_key(self, w, e):
        if e.keyval == Gdk.KEY_Up and self.hist: self.hi = max(0, self.hi - 1); self.inp.set_text(self.hist[self.hi]); self.inp.set_position(-1); return True
        if e.keyval == Gdk.KEY_Down and self.hist:
            self.hi = min(len(self.hist), self.hi + 1); self.inp.set_text(self.hist[self.hi] if self.hi < len(self.hist) else ""); self.inp.set_position(-1); return True
        if e.keyval == Gdk.KEY_Tab:
            s = self.inp.get_text().lower(); m = [n for n in self.names if n.startswith(s)]
            if m: self.inp.set_text(os.path.commonprefix(m) if len(m) > 1 else m[0] + " "); self.inp.set_position(-1)
            return True
        return False
    def global_key(self, w, e):
        ctl = e.state & Gdk.ModifierType.CONTROL_MASK; sh_ = e.state & Gdk.ModifierType.SHIFT_MASK
        if ctl and sh_ and e.keyval in (Gdk.KEY_T, Gdk.KEY_t): self.new_tab(); return True
        if ctl and sh_ and e.keyval in (Gdk.KEY_E, Gdk.KEY_e): self.split(Gtk.Orientation.HORIZONTAL); return True
        if ctl and sh_ and e.keyval in (Gdk.KEY_O, Gdk.KEY_o): self.split(Gtk.Orientation.VERTICAL); return True
        if ctl and sh_ and e.keyval in (Gdk.KEY_F, Gdk.KEY_f): self.search.grab_focus(); return True
        return False
    def run_mercury(self, *_):
        s = self.inp.get_text().strip()
        if not s: return
        self.hist.append(s); self.hi = len(self.hist); self.inp.set_text("")
        if self.active:
            q = s.replace("'", "'\\''"); self.active.feed(f"mercury -c '{q}'\n"); self.active.t.grab_focus()
    def new_tab(self, cwd=None, cmd=None):
        p = Pane(self, cwd, cmd); self.active = p; lbl = Gtk.Box(spacing=4); title = Gtk.Label(label=f"Terminal {self.nb.get_n_pages() + 1}"); x = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU); x.set_relief(Gtk.ReliefStyle.NONE); lbl.pack_start(title, True, True, 0); lbl.pack_start(x, False, False, 0); lbl.show_all(); holder = Gtk.Box(); holder.pack_start(p, True, True, 0); x.connect("clicked", lambda *_: self.close_page(holder)); holder.show_all(); i = self.nb.append_page(holder, lbl); self.nb.set_tab_reorderable(holder, True); self.nb.set_current_page(i); p.t.grab_focus(); return p
    def close_page(self, h):
        n = self.nb.page_num(h) if h is not None else -1
        if n < 0: return   # already closed (a second click on the same tab's close button)
        self.nb.remove_page(n)
        if not self.nb.get_n_pages(): Gtk.main_quit()
    def split(self, orient):
        a = self.active
        if not a: return
        parent = a.get_parent(); new = Pane(self, a.cwd()); pan = Gtk.Paned(orientation=orient); parent.remove(a); pan.pack1(a, True, True); pan.pack2(new, True, True)
        if isinstance(parent, Gtk.Paned):
            (parent.pack1 if parent.get_child1() is None else parent.pack2)(pan, True, True)
        else: parent.pack_start(pan, True, True, 0)
        pan.show_all(); GLib.idle_add(lambda: pan.set_position((pan.get_allocated_width() if orient == Gtk.Orientation.HORIZONTAL else pan.get_allocated_height()) // 2)); new.t.grab_focus(); self.active = new
    def pane_closed(self, p):
        parent = p.get_parent()
        if isinstance(parent, Gtk.Paned):
            other = parent.get_child1() if parent.get_child2() is p else parent.get_child2(); gp = parent.get_parent(); parent.remove(other); gp.remove(parent)
            (gp.pack1 if isinstance(gp, Gtk.Paned) and gp.get_child1() is None else gp.pack2)(other, True, True) if isinstance(gp, Gtk.Paned) else gp.pack_start(other, True, True, 0)
            other.show_all()
        else: self.close_page(parent)
    def do_search(self, *_):
        s = self.search.get_text()
        if not self.active or not s: return
        rx = Vte.Regex.new_for_search(GLib.regex_escape_string(s, -1), -1, 0x00000400 | 0x00000001); self.active.t.search_set_regex(rx, 0); self.active.t.search_set_wrap_around(True); self.active.t.search_find_previous()
    def filter_dialog(self):
        """Output filtering: shows only the lines that match, across this terminal's scrollback."""
        p = ask(self.w, "Filter output", "Show only lines containing:")
        if not p or not self.active: return
        cols = self.active.t.get_column_count(); rows = self.active.t.get_row_count(); txt = self.active.t.get_text_range(0, 0, self.active.t.get_scrollback_lines() + rows, cols, None)
        res = txt[0] if isinstance(txt, tuple) else txt; lines = [l for l in (res or "").splitlines() if p.lower() in l.lower()]; d = Gtk.Dialog(transient_for=self.w, modal=True, title=f"{len(lines)} matching line(s)"); d.add_button("Close", Gtk.ResponseType.CLOSE); d.set_default_size(800, 500); v = Gtk.TextView(); v.set_monospace(True); v.set_editable(False); v.get_buffer().set_text("\n".join(lines)); d.get_content_area().pack_start(scrolled(v), True, True, 0); d.show_all(); d.run(); d.destroy()
    def script(self):
        d = Gtk.FileChooserDialog(title="Run a script", transient_for=self.w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Run", Gtk.ResponseType.OK); r = d.run(); f = d.get_filename(); d.destroy()
        if r == Gtk.ResponseType.OK and f and self.active: self.active.feed(("mercury --run " if f.endswith((".mer", ".mbc")) else "bash ") + shlex.quote(f) + "\n")
    def pages(self):
        out = []
        for i in range(self.nb.get_n_pages()):
            def walk(w):
                if isinstance(w, Pane): return [w.cwd()]
                if isinstance(w, Gtk.Paned): return walk(w.get_child1()) + walk(w.get_child2())
                if isinstance(w, Gtk.Box): return [c for x in w.get_children() for c in walk(x)]
                return []
            out.append(walk(self.nb.get_nth_page(i)))
        return out
    def save_session(self):
        n = ask(self.w, "Save session", "Name:", "default")
        if not n: return
        try: d = json.load(open(SESS))
        except (OSError, ValueError): d = {}
        d[n] = self.pages(); os.makedirs(os.path.dirname(SESS), exist_ok=True); json.dump(d, open(SESS, "w")); info(self.w, "Saved", f"Session \"{n}\" has {len(d[n])} tab(s).")
    def load_session(self):
        try: d = json.load(open(SESS))
        except (OSError, ValueError): d = {}
        if not d: info(self.w, "No saved sessions yet"); return
        n = ask(self.w, "Load session", "Saved: " + ", ".join(d), next(iter(d)))
        if n in d:
            for tab in d[n]:
                self.new_tab(tab[0] if tab else None)
                for c in tab[1:]: self.active.cwd = (lambda c=c: c); self.split(Gtk.Orientation.HORIZONTAL)
    def pane_title(self): pass
def main(): App(); Gtk.main()
if __name__ == "__main__": main()
