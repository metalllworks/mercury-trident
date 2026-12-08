#!/usr/bin/env python3
"""File Manager: tabs, windows, drag and drop, previews, search, sort, hidden files, properties, recycle bin, associations and storage info."""
import datetime, mimetypes, os, re, shutil, stat, subprocess, sys, threading, urllib.parse
from trident.apps.base import *
from mercury import tiers as T, paths as PATHS
from trident import aquatica as AQ
TARGET = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]
TRASH = "trash:///"
COL_ICON, COL_NAME, COL_SIZE, COL_TYPE, COL_DATE, COL_PATH, COL_ISDIR, COL_BYTES, COL_MTIME, COL_THUMB = range(10)
THUMB_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".svg", ".ico")
def icon_for(path, is_dir):
    if is_dir: return "folder"
    t = mimetypes.guess_type(path)[0] or ""
    return {"image": "image-x-generic", "video": "video-x-generic", "audio": "audio-x-generic", "text": "text-x-generic"}.get(t.split("/")[0], "application-x-executable" if os.access(path, os.X_OK) else "text-x-generic" if t.startswith("text") else "application-octet-stream")
_VIEWCONF = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mercury/files.json")
def _view(v=None):
    """Icons or list, remembered between windows."""
    import json
    if v is None:
        try: return json.load(open(_VIEWCONF)).get("view", "icons")
        except (OSError, ValueError): return "icons"
    try:
        os.makedirs(os.path.dirname(_VIEWCONF), exist_ok=True); json.dump({"view": v}, open(_VIEWCONF, "w"))
    except OSError: pass
class Tab(Gtk.Box):
    def __init__(self, app, path):
        super().__init__(orientation=Gtk.Orientation.VERTICAL); self.app = app; self.path = path; self.hist = []; self.show_hidden = False; self.search_term = None
        self.big = cls(Gtk.Label(xalign=0, margin_start=22, margin_top=16), "st-title"); self.big.set_ellipsize(Pango.EllipsizeMode.MIDDLE); self.pack_start(self.big, False, False, 0)
        home = os.path.expanduser("~"); self.heroes = Gtk.Box(spacing=12, homogeneous=True, margin_start=22, margin_end=22, margin_top=10)   # shown at Home: the main folders as pictures
        for name, icon, col in (("Documents", "folder-documents", "#0a84ff"), ("Pictures", "folder-pictures", "#bf5af2"), ("Downloads", "folder-download", "#30d158"), ("Music", "folder-music", "#ff375f"), ("Videos", "folder-videos", "#ff9f0a")):
            d = os.path.join(home, name)
            if os.path.isdir(d):
                try: n = sum(1 for e in os.scandir(d) if not e.name.startswith("."))
                except OSError: n = 0
                self.heroes.pack_start(hero("", name, f"{n} item{'s' if n != 1 else ''}", icon, col, lambda d=d: self.go(d), 112, tip=f"Open {name}", w=100), True, True, 0)
        self.heroes.set_no_show_all(True); self.pack_start(self.heroes, False, False, 0)
        self.recents = Gtk.Box(spacing=10, margin_start=22, margin_end=22, margin_top=10); self.recents.set_no_show_all(True); self.pack_start(self.recents, False, False, 0)   # at Home: the last few files opened, as cards
        tb = Gtk.Box(spacing=6, margin=10, margin_start=22, margin_end=22); self.pack_start(tb, False, False, 0)
        for icon, tip, fn in (("go-previous-symbolic", "Back", self.back), ("go-up-symbolic", "Up", self.up), ("go-home-symbolic", "Home", lambda: self.go(os.path.expanduser("~"))), ("view-refresh-symbolic", "Refresh", self.load)):
            b = cls(Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON), "st-get"); b.set_tooltip_text(tip); b.connect("clicked", lambda _, f=fn: f()); tb.pack_start(b, False, False, 0)
        for icon, tip, fn in (("folder-new-symbolic", "New folder", self.new_folder), ("document-new-symbolic", "New file", self.new_file), ("edit-paste-symbolic", "Paste here", self.paste)):
            b = cls(Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON), "st-get"); b.set_tooltip_text(tip); b.connect("clicked", lambda _, f=fn: f()); tb.pack_start(b, False, False, 0)
        self.loc = Gtk.Entry(); self.loc.set_placeholder_text("Type a path, or anything like: Notes.txt in Documents"); self.loc.connect("activate", self.loc_go); tb.pack_start(self.loc, True, True, 0)
        self.find = Gtk.SearchEntry(); self.find.set_placeholder_text("Search here"); self.find.set_width_chars(12); self.find.connect("activate", self.do_search); self.find.connect("search-changed", lambda e: self.load() if not e.get_text() and self.search_term else None); tb.pack_start(self.find, False, False, 0)
        h = cls(Gtk.ToggleButton(), "st-get"); h.add(Gtk.Image.new_from_icon_name("view-reveal-symbolic", Gtk.IconSize.BUTTON)); h.set_tooltip_text("Show hidden files"); h.connect("toggled", lambda c: (setattr(self, "show_hidden", c.get_active()), self.load())); tb.pack_start(h, False, False, 0)
        self.grid_btn = cls(Gtk.ToggleButton(), "st-get"); self.grid_btn.add(Gtk.Image.new_from_icon_name("view-grid-symbolic", Gtk.IconSize.BUTTON)); self.grid_btn.set_tooltip_text("Icons or list (Ctrl+1 / Ctrl+2)"); tb.pack_start(self.grid_btn, False, False, 0)
        self.prev_btn = cls(Gtk.ToggleButton(label="Preview"), "st-get"); self.prev_btn.set_active(True); self.prev_btn.connect("toggled", lambda *_: self.psc.set_visible(self.prev_btn.get_active())); tb.pack_start(self.prev_btn, False, False, 0)
        pan = Gtk.Paned(); self.pack_start(pan, True, True, 0); self.st = Gtk.ListStore(str, str, str, str, str, str, bool, GObj.TYPE_INT64, GObj.TYPE_INT64, GdkPixbuf.Pixbuf); self.thumb_gen = 0; self.tv = Gtk.TreeView(model=self.st); self.tv.set_enable_search(False); self.tv.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE); self.tv.set_rubber_banding(True)
        c = Gtk.TreeViewColumn("Name"); ic = Gtk.CellRendererPixbuf(); c.pack_start(ic, False); c.add_attribute(ic, "icon-name", COL_ICON); tx = Gtk.CellRendererText(); c.pack_start(tx, True); c.add_attribute(tx, "text", COL_NAME); c.set_sort_column_id(COL_NAME); c.set_resizable(True); c.set_expand(True); self.tv.append_column(c)
        for n, i, s in (("Size", COL_SIZE, COL_BYTES), ("Type", COL_TYPE, COL_TYPE), ("Modified", COL_DATE, COL_MTIME)):
            k = Gtk.TreeViewColumn(n, Gtk.CellRendererText(), text=i); k.set_sort_column_id(s); k.set_resizable(True); self.tv.append_column(k)
        self.st.set_default_sort_func(lambda m, a, b, _: (m[b][COL_ISDIR] - m[a][COL_ISDIR]) or ((m[a][COL_NAME].lower() > m[b][COL_NAME].lower()) - (m[a][COL_NAME].lower() < m[b][COL_NAME].lower())), None); self.st.set_sort_column_id(Gtk.TREE_SORTABLE_DEFAULT_SORT_COLUMN_ID, Gtk.SortType.ASCENDING)
        self.tv.connect("row-activated", self.activated); self.tv.connect("button-press-event", self.click); self.tv.connect("key-press-event", self.key); self.tv.get_selection().connect("changed", lambda *_: self.preview())
        self.tv.enable_model_drag_source(Gdk.ModifierType.BUTTON1_MASK, TARGET, Gdk.DragAction.COPY | Gdk.DragAction.MOVE); self.tv.enable_model_drag_dest(TARGET, Gdk.DragAction.COPY | Gdk.DragAction.MOVE); self.tv.connect("drag-data-get", self.drag_get); self.tv.connect("drag-data-received", self.drag_recv)
        # Icon grid (the default, like Finder) over the same rows as the list
        self.iv = Gtk.IconView(model=self.st); self.iv.set_selection_mode(Gtk.SelectionMode.MULTIPLE); self.iv.set_item_width(116); self.iv.set_column_spacing(10); self.iv.set_row_spacing(10); self.iv.set_margin(18); self.iv.set_activate_on_single_click(False)
        pr = Gtk.CellRendererPixbuf(); pr.set_property("stock-size", Gtk.IconSize.DIALOG); self.iv.pack_start(pr, False); self.iv.set_cell_data_func(pr, self._icon_cell)
        tr = Gtk.CellRendererText(); tr.set_property("alignment", Pango.Alignment.CENTER); tr.set_property("xalign", .5); tr.set_property("wrap-mode", Pango.WrapMode.WORD_CHAR); tr.set_property("wrap-width", 108); tr.set_property("ellipsize", Pango.EllipsizeMode.END)
        self.iv.pack_start(tr, False); self.iv.add_attribute(tr, "text", COL_NAME);
        self.iv.connect("item-activated", lambda v, path: self.activated(v, path, None)); self.iv.connect("button-press-event", self.click); self.iv.connect("key-press-event", self.key); self.iv.connect("selection-changed", lambda *_: self.preview())
        self.iv.enable_model_drag_source(Gdk.ModifierType.BUTTON1_MASK, TARGET, Gdk.DragAction.COPY | Gdk.DragAction.MOVE); self.iv.enable_model_drag_dest(TARGET, Gdk.DragAction.COPY | Gdk.DragAction.MOVE); self.iv.connect("drag-data-get", self.drag_get); self.iv.connect("drag-data-received", self.drag_recv)
        self.views = Gtk.Stack(); self.views.set_transition_type(Gtk.StackTransitionType.CROSSFADE); self.views.add_named(scrolled(self.iv), "icons"); self.views.add_named(scrolled(self.tv), "list")
        self.grid_btn.set_active(_view() == "icons"); self.grid_btn.connect("toggled", lambda b: self.set_view("icons" if b.get_active() else "list"))
        pan.pack1(self.views, True, False); self.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=10); self.preview_box.set_size_request(280, -1); self.pimg = Gtk.Image(); self.ptxt = Gtk.Label(xalign=0, wrap=True, selectable=True); self.ptxt.set_max_width_chars(36); self.preview_box.pack_start(self.pimg, False, False, 0); self.preview_box.pack_start(self.ptxt, False, False, 0); self.psc = scrolled(self.preview_box, h=False); self.psc.set_size_request(280, -1); pan.pack2(self.psc, False, False)   # never squeezed to a sliver
        self.status = Gtk.Label(xalign=0, margin=4); self.pack_start(self.status, False, False, 0); self.load(); self.views.show_all(); self.views.set_visible_child_name(_view()); self.preview_box.show_all(); self.psc.set_no_show_all(True); self.psc.hide()
    def set_view(self, v):
        _view(v); self.views.set_visible_child_name(v)
        if self.grid_btn.get_active() != (v == "icons"): self.grid_btn.set_active(v == "icons")
    def icons(self): return self.views.get_visible_child_name() == "icons"
    def title(self): return "Recycle Bin" if self.path == TRASH else "Home" if self.path.rstrip("/") == os.path.expanduser("~") else os.path.basename(self.path.rstrip("/")) or "/"
    def go(self, p, push=True):
        if push and p != self.path: self.hist.append(self.path)
        self.path = p; self.search_term = None; self.find.set_text(""); self.load(); self.app.retitle(self)
    def back(self):
        if self.hist: self.go(self.hist.pop(), push=False)
    def up(self):
        if self.path != TRASH: self.go(os.path.dirname(self.path.rstrip("/")) or "/")
    def loc_go(self, e):
        try: p = PATHS.resolve(e.get_text(), self.path if self.path != TRASH else os.path.expanduser("~"))
        except Exception as x: error(self.app.w, getattr(x, "message", "Not found"), "\n".join(getattr(x, "options", []))); return
        self.go(p) if os.path.isdir(p) else self.open(p)
    def row(self, p, st=None, name=None):
        try: st = st or os.lstat(p)
        except OSError: return None
        d = stat.S_ISDIR(st.st_mode) or (stat.S_ISLNK(st.st_mode) and os.path.isdir(p)); mt = mimetypes.guess_type(p)[0] or ("Folder" if d else "File")
        return [icon_for(p, d), name or os.path.basename(p), "" if d else human(st.st_size), "Folder" if d else mt, datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"), p, d, st.st_size, int(st.st_mtime), None]
    def load(self):
        self.st.clear(); self.loc.set_text("Recycle Bin" if self.path == TRASH else self.path); n = 0
        at_home = self.path.rstrip("/") == os.path.expanduser("~"); self.big.set_text("Home" if at_home else self.title()); self.heroes.set_visible(at_home)
        if at_home: self.heroes.foreach(lambda c: c.show_all())
        self.recents.foreach(lambda c: c.destroy()); self.recents.set_visible(False)
        if at_home:
            items = sorted((i for i in Gtk.RecentManager.get_default().get_items() if i.get_uri().startswith("file://")), key=lambda i: -i.get_modified()); shown = 0
            for i in items:
                f = GLib.filename_from_uri(i.get_uri())[0]
                if shown >= 4 or not os.path.isfile(f): continue
                b = cls(Gtk.Button(), "st-tile"); r = Gtk.Box(spacing=10); mt = mimetypes.guess_type(f)[0] or ""; im = None
                if mt.startswith("image/"):
                    try: im = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(f, 44, 44, True))
                    except GLib.Error: pass
                r.pack_start(im or Gtk.Image.new_from_icon_name(icon_for(f, False), Gtk.IconSize.DND), False, False, 0); t = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); nm = Gtk.Label(label=os.path.basename(f), xalign=0); nm.set_ellipsize(Pango.EllipsizeMode.MIDDLE); nm.set_max_width_chars(16)
                t.pack_start(nm, False, False, 0); t.pack_start(cls(Gtk.Label(label="Opened recently", xalign=0), "st-sub"), False, False, 0); t.set_valign(Gtk.Align.CENTER); r.pack_start(t, True, True, 0); b.add(r); b.set_tooltip_text(f); b.connect("clicked", lambda _b, f=f: self.open(f)); self.recents.pack_start(b, True, True, 0); shown += 1
            if shown: self.recents.set_visible(True); self.recents.foreach(lambda c: c.show_all())
        if self.path == TRASH:
            for t in T.trash_items():
                r = self.row(t["file"], name=os.path.basename(t["original"]))
                if r: r[COL_TYPE] = "From " + os.path.dirname(t["original"]); self.st.append(r); n += 1
        else:
            try:
                for e in os.scandir(self.path):
                    if e.name.startswith(".") and not self.show_hidden: continue
                    r = self.row(e.path)
                    if r: self.st.append(r); n += 1
            except OSError as x: self.status.set_text(f"This folder can't be opened: {x.strerror}"); return
        self.status.set_text(f"{n} item(s)   {self.storage()}"); self.thumbnails()
    def _icon_cell(self, layout, cell, model, it, _data=None):
        pb = model[it][COL_THUMB]
        if pb is not None: cell.set_property("icon-name", None); cell.set_property("pixbuf", pb)
        else: cell.set_property("pixbuf", None); cell.set_property("icon-name", model[it][COL_ICON])
    def thumbnails(self):
        """Pictures show as pictures: decoded off the main thread, 64 px, up to 300 per folder, skipped above 40 MB."""
        self.thumb_gen += 1; gen = self.thumb_gen
        todo = [r[COL_PATH] for r in self.st if not r[COL_ISDIR] and r[COL_PATH].lower().endswith(THUMB_EXT) and r[COL_BYTES] < 40 << 20][:300]
        if not todo: return
        def work():
            for p in todo:
                if gen != self.thumb_gen: return
                try: pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(p, 64, 64, True)
                except GLib.Error: continue
                GLib.idle_add(put, p, pb)
        def put(p, pb):
            if gen == self.thumb_gen:
                for r in self.st:
                    if r[COL_PATH] == p: r[COL_THUMB] = pb; break
            return False
        threading.Thread(target=work, daemon=True).start()
    def storage(self):
        if self.path == TRASH: return ""
        try: u = shutil.disk_usage(self.path); return f"{human(u.free)} free of {human(u.total)}"
        except OSError: return ""
    def do_search(self, e):
        q = e.get_text().strip()
        if not q: return
        self.search_term = q; self.st.clear(); self.status.set_text("Searching…"); base = self.path if self.path != TRASH else os.path.expanduser("~")
        def show(res):
            for p in res[:2000]:
                r = self.row(p)
                if r: r[COL_TYPE] = os.path.dirname(p); self.st.append(r)
            self.status.set_text(f"{len(res)} found")
        run_async(lambda: PATHS.search_tree(base, q, exact=False), show)
    def selected(self):
        if self.icons(): return [self.st[p][COL_PATH] for p in self.iv.get_selected_items()]
        m, ps = self.tv.get_selection().get_selected_rows(); return [m[p][COL_PATH] for p in ps]
    def open(self, p):
        if p.endswith(".mer"): launch(["trident-ccommander"]); return
        launch(["xdg-open", p])
    def activated(self, v, path, c):
        r = self.st[path]
        if self.path == TRASH: self.restore(); return
        self.go(r[COL_PATH]) if r[COL_ISDIR] else self.open(r[COL_PATH])
    def preview(self):
        sel = self.selected(); self.pimg.clear(); self.psc.set_visible(bool(sel) and self.prev_btn.get_active())   # the side pane only takes room when something is picked
        if len(sel) != 1 or not self.prev_btn.get_active(): self.ptxt.set_text(f"{len(sel)} selected" if sel else ""); return
        p = sel[0]; t = mimetypes.guess_type(p)[0] or ""
        try: st = os.stat(p)
        except OSError: self.ptxt.set_text(""); return
        info_ = f"{os.path.basename(p)}\n{human(st.st_size)}\n{t}\n{datetime.datetime.fromtimestamp(st.st_mtime):%c}"
        if t.startswith("image/"):
            try:
                _f, w, h = GdkPixbuf.Pixbuf.get_file_info(p); n = 260 if not w else min(260, max(w, h))   # never enlarged past its own size
                self.pimg.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(p, n, n, True))
            except GLib.Error: pass
        elif t.startswith("text/") or p.endswith((".mer", ".md", ".json", ".conf", ".log", ".py", ".sh")):
            try: info_ += "\n\n" + open(p, errors="replace").read(1200)
            except OSError: pass
        self.ptxt.set_text(info_)
    def key(self, w, e):
        ctl = e.state & Gdk.ModifierType.CONTROL_MASK; shift = e.state & Gdk.ModifierType.SHIFT_MASK
        if e.keyval == Gdk.KEY_Delete: self.erase() if shift else self.delete(); return True
        if e.keyval == Gdk.KEY_F2: self.rename(); return True
        if e.keyval == Gdk.KEY_space and not ctl and self.selected():   # Quick Look
            from trident.macos import QuickLook
            QuickLook(self.selected()[0], self.get_toplevel()); return True
        if e.keyval == Gdk.KEY_BackSpace: self.up(); return True
        if ctl and e.keyval == Gdk.KEY_c: self.app.clip = ("copy", self.selected()); return True
        if ctl and e.keyval == Gdk.KEY_x: self.app.clip = ("move", self.selected()); return True
        if ctl and e.keyval == Gdk.KEY_v: self.paste(); return True
        if ctl and e.keyval in (Gdk.KEY_1, Gdk.KEY_2): self.set_view("icons" if e.keyval == Gdk.KEY_1 else "list"); return True
        if ctl and e.keyval == Gdk.KEY_h: self.show_hidden = not self.show_hidden; self.load(); return True
        return False
    def click(self, v, e):
        if e.button != 3: return False
        if isinstance(v, Gtk.IconView):
            ip = v.get_path_at_pos(int(e.x), int(e.y))
            if ip is None: v.unselect_all()
            elif not v.path_is_selected(ip): v.unselect_all(); v.select_path(ip)
        else:
            path = v.get_path_at_pos(int(e.x), int(e.y))
            if path and not v.get_selection().path_is_selected(path[0]): v.get_selection().unselect_all(); v.get_selection().select_path(path[0])
        m = Gtk.Menu(); sel = self.selected(); 
        def add(l, f): i = Gtk.MenuItem(label=l); i.connect("activate", lambda *_: f()); m.append(i)
        if self.path == TRASH:
            if sel: add("Restore", self.restore); add("Delete forever", self.erase)
            add("Empty Recycle Bin", self.empty)
        elif sel:
            if len(sel) == 1: add("Open", lambda: self.open(sel[0])); add("Open With…", lambda: self.open_with(sel[0])); add("Rename", self.rename); add("Properties", self.props)
            add("Cut", lambda: setattr(self.app, "clip", ("move", sel))); add("Copy", lambda: setattr(self.app, "clip", ("copy", sel))); add("Duplicate", self.duplicate); add("Compress", self.compress); add("Move to Recycle Bin", self.delete); add("Delete forever", self.erase)
            if len(sel) == 1 and os.path.isdir(sel[0]): add("Open in new tab", lambda: self.app.new_tab(sel[0])); add("Open in new window", lambda: launch(["trident-files", sel[0]]))
        else:
            add("New folder", self.new_folder); add("New file", self.new_file)
            if self.app.clip: add("Paste", self.paste)
            add("Open terminal here", lambda: subprocess.Popen(["trident-terminal"], cwd=self.path, start_new_session=True))
        m.show_all(); m.popup_at_pointer(e); return True
    def _unique(self, d):
        if not os.path.lexists(d): return d
        s, x = os.path.splitext(d); i = 2
        while os.path.lexists(f"{s} ({i}){x}"): i += 1
        return f"{s} ({i}){x}"
    def transfer(self, how, paths, dest):
        def go():
            for p in paths:
                d = self._unique(os.path.join(dest, os.path.basename(p.rstrip("/"))))
                if how == "copy": shutil.copytree(p, d, symlinks=True) if os.path.isdir(p) and not os.path.islink(p) else shutil.copy2(p, d, follow_symlinks=False)
                else: shutil.move(p, d)
        self.status.set_text(f"{how.capitalize()}ing {len(paths)} item(s)…")
        run_async(go, lambda _: self.load(), lambda x: (error(self.app.w, "That didn't work", str(x)), self.load()))
    def paste(self):
        if self.app.clip and self.path != TRASH: h, p = self.app.clip; self.transfer(h, p, self.path); self.app.clip = None if h == "move" else self.app.clip
    def rename(self):
        s = self.selected()
        if len(s) != 1: return
        n = ask(self.app.w, "Rename", "New name:", os.path.basename(s[0]))
        if n and n != os.path.basename(s[0]):
            d = os.path.join(os.path.dirname(s[0]), n)
            if os.path.lexists(d): error(self.app.w, f"{n} already exists."); return
            os.rename(s[0], d); self.load()
    def duplicate(self):
        for s in self.selected():
            st, x = os.path.splitext(s); d = self._unique(f"{st} copy{x}"); shutil.copytree(s, d, symlinks=True) if os.path.isdir(s) else shutil.copy2(s, d)
        self.load()
    def compress(self):
        s = self.selected(); n = ask(self.app.w, "Compress", "Archive name:", (os.path.basename(s[0]) if len(s) == 1 else "Archive") + ".zip")
        if n: run_async(lambda: subprocess.run(["zip", "-qr", os.path.join(self.path, n)] + [os.path.basename(x) for x in s], cwd=self.path, check=True), lambda _: self.load(), lambda x: error(self.app.w, "Compression failed", str(x)))
    def delete(self):
        for s in self.selected():
            try: T.trash(s)
            except OSError as x: error(self.app.w, f"{os.path.basename(s)} couldn't be moved to the Recycle Bin", x.strerror)
        self.load()
    def erase(self):
        s = self.selected()
        if not s or not confirm(self.app.w, f"Delete {len(s)} item(s) forever?", "This can't be undone.", "Delete forever"): return
        for p in s:
            try: T._rm(p)
            except OSError as x: error(self.app.w, f"{os.path.basename(p)} couldn't be deleted", x.strerror)
            if self.path == TRASH:
                for t in T.trash_items():
                    if t["file"] == p: pass
                inf = os.path.join(os.path.dirname(os.path.dirname(p)), "info", os.path.basename(p) + ".trashinfo")
                if os.path.exists(inf): os.unlink(inf)
        self.load()
    def restore(self):
        for p in self.selected():
            n = next((t for t in T.trash_items() if t["file"] == p), None)
            if n:
                try: T.restore(n["original"])
                except Exception as x: error(self.app.w, "That couldn't be restored", getattr(x, "message", str(x)))
        self.load()
    def empty(self):
        if confirm(self.app.w, "Empty the Recycle Bin?", "Everything in it will be deleted forever.", "Empty"): T.empty_trash(); self.load()
    def new_folder(self):
        n = ask(self.app.w, "New folder", "Name:", "New Folder")
        if n: os.makedirs(self._unique(os.path.join(self.path, n))); self.load()
    def new_file(self):
        n = ask(self.app.w, "New file", "Name:", "New File.txt")
        if n: open(self._unique(os.path.join(self.path, n)), "x").close(); self.load()
    def open_with(self, p):
        f = Gio.File.new_for_path(p); ct = Gio.content_type_guess(p, None)[0]; d = Gtk.AppChooserDialog.new_for_content_type(self.app.w, Gtk.DialogFlags.MODAL, ct); r = d.run(); a = d.get_app_info(); d.destroy()
        if r == Gtk.ResponseType.OK and a:
            if confirm(self.app.w, f"Always open these files with {a.get_display_name()}?", "", "Always"): a.set_as_default_for_type(ct)
            a.launch([f], None)
    def props(self):
        p = self.selected()[0]; st = os.lstat(p); d = Gtk.Dialog(transient_for=self.app.w, modal=True, title=f"{os.path.basename(p)} Properties"); d.add_button("Close", Gtk.ResponseType.CLOSE); g = Gtk.Grid(row_spacing=8, column_spacing=14, margin=16); d.get_content_area().add(g); lbl = Gtk.Label(xalign=0, label="Calculating…")
        def size_of():
            t = 0
            for dp, _, fs in os.walk(p, onerror=lambda e: None):
                for f in fs:
                    try: t += os.lstat(os.path.join(dp, f)).st_size
                    except OSError: pass
            return t if os.path.isdir(p) else st.st_size
        rows = [("Name", os.path.basename(p)), ("Location", os.path.dirname(p)), ("Type", (mimetypes.guess_type(p)[0] or ("Folder" if os.path.isdir(p) else "File"))), ("Modified", f"{datetime.datetime.fromtimestamp(st.st_mtime):%c}"), ("Access", stat.filemode(st.st_mode)), ("Owner", _owner(st.st_uid))]
        for i, (k, v) in enumerate(rows): g.attach(Gtk.Label(label=k + ":", xalign=1), 0, i, 1, 1); g.attach(Gtk.Label(label=v, xalign=0, selectable=True), 1, i, 1, 1)
        g.attach(Gtk.Label(label="Size:", xalign=1), 0, 6, 1, 1); g.attach(lbl, 1, 6, 1, 1); run_async(size_of, lambda n: lbl.set_text(human(n))); g.attach(Gtk.Label(label="Storage:", xalign=1), 0, 7, 1, 1); g.attach(Gtk.Label(label=self.storage(), xalign=0), 1, 7, 1, 1); d.show_all(); d.run(); d.destroy()
    def drag_get(self, w, ctx, data, info_, t): data.set_uris([GLib.filename_to_uri(p) for p in self.selected()])
    def drag_recv(self, w, ctx, x, y, data, info_, t):
        uris = data.get_uris(); paths = [GLib.filename_from_uri(u)[0] for u in uris if u.startswith("file:")]; dest = self.path; pos = (lambda r: (r[1],) if r[0] else None)(w.get_dest_item_at_pos(x, y)) if isinstance(w, Gtk.IconView) else w.get_dest_row_at_pos(x, y)
        if pos:
            r = self.st[pos[0]]
            if r[COL_ISDIR]: dest = r[COL_PATH]
        paths = [p for p in paths if os.path.dirname(p.rstrip("/")) != dest and p != dest]
        if paths and dest != TRASH:
            how = "move" if (ctx.get_selected_action() & Gdk.DragAction.MOVE) else "copy"; self.transfer(how, paths, dest)
        Gtk.drag_finish(ctx, True, False, t)
def _owner(u):
    try: import pwd; return pwd.getpwuid(u).pw_name
    except KeyError: return str(u)
from gi.repository import GObject as GObj
class App:
    def __init__(self, start):
        self.clip = None; self.w = window("Files", 1120, 720); card_css(); p = Gtk.Box(); self.w.add(p); side = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2), "st-side"); side.set_size_request(210, -1); self.side = side; self.places(); p.pack_start(side, False, False, 0); self.nb = Gtk.Notebook(); self.nb.set_scrollable(True); p.pack_start(self.nb, True, True, 0); self.nb.set_show_border(False); self.new_tab(start); self.w.connect("key-press-event", self.key); self.w.show_all()
    def places(self):
        home = os.path.expanduser("~"); B = "#0a84ff"
        fav = [("Home", home, "user-home", B), ("Documents", home + "/Documents", "folder-documents", B), ("Downloads", home + "/Downloads", "folder-download", "#30d158"), ("Pictures", home + "/Pictures", "folder-pictures", "#bf5af2"), ("Music", home + "/Music", "folder-music", "#ff375f"), ("Videos", home + "/Videos", "folder-videos", "#ff9f0a"), ("Recycle Bin", TRASH, "user-trash", "#8e8e93")]
        loc = [("Computer", "/", "drive-harddisk", "#636366")] + [(n, m, "drive-removable-media", "#636366") for n, m in sorted(PATHS.mounted_volumes().items())]
        for title, items in (("Favourites", fav), ("Locations", loc)):
            self.side.pack_start(cls(Gtk.Label(label=title, xalign=0, margin_top=8, margin_start=8), "st-sub"), False, False, 0)
            for n, pth, ic, col in items:
                if pth == TRASH or os.path.exists(pth):
                    b = cls(Gtk.Button(), "st-nav"); r = Gtk.Box(spacing=10); r.pack_start(AQ.chip(ic, col, 24), False, False, 0); r.pack_start(Gtk.Label(label=n, xalign=0), True, True, 0); b.add(r); b.connect("clicked", lambda _, x=pth: self.cur().go(x)); self.side.pack_start(b, False, False, 0)
        try:
            u = shutil.disk_usage(home); card = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6), "st-tile"); card.pack_start(Gtk.Label(label="This computer", xalign=0), False, False, 0)
            bar = Gtk.ProgressBar(); bar.set_fraction(u.used / u.total); card.pack_start(bar, False, False, 0); card.pack_start(cls(Gtk.Label(label=f"{human(u.free)} free of {human(u.total)}", xalign=0), "st-sub"), False, False, 0); self.side.pack_end(card, False, False, 0)
        except OSError: pass
    def cur(self): return self.nb.get_nth_page(self.nb.get_current_page())
    def new_tab(self, path):
        t = Tab(self, path); head = Gtk.Box(spacing=4); t.lbl = Gtk.Label(label=t.title()); x = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU); x.set_relief(Gtk.ReliefStyle.NONE); x.connect("clicked", lambda *_: self.close_tab(t)); head.pack_start(t.lbl, True, True, 0); head.pack_start(x, False, False, 0); head.show_all(); i = self.nb.append_page(t, head); self.nb.set_tab_reorderable(t, True); t.show_all(); self.nb.set_current_page(i); self.nb.set_show_tabs(self.nb.get_n_pages() > 1)   # one folder: no tab strip, like Finder
    def close_tab(self, t):
        self.nb.remove_page(self.nb.page_num(t)); self.nb.set_show_tabs(self.nb.get_n_pages() > 1)
        if not self.nb.get_n_pages(): Gtk.main_quit()
    def retitle(self, t): t.lbl.set_text(t.title())
    def key(self, w, e):
        ctl = e.state & Gdk.ModifierType.CONTROL_MASK
        if ctl and e.keyval == Gdk.KEY_t: self.new_tab(self.cur().path); return True
        if ctl and e.keyval == Gdk.KEY_w: self.close_tab(self.cur()); return True
        if ctl and e.keyval == Gdk.KEY_n: launch(["trident-files", self.cur().path]); return True
        return False
def main():
    a = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~"); a = GLib.filename_from_uri(a)[0] if a.startswith("file:") else a
    if a.startswith("trash:"): a = TRASH
    App(a); Gtk.main()
if __name__ == "__main__": main()
