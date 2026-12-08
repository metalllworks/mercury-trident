"""Quicksilver Sync: bookmarks, extensions, settings and open tabs across devices, through the user's Cinnabar account.

Quicksilver never stores the Cinnabar password or tokens itself. A hidden page from the bundled Cinnabar
(quicksilver://cinnabar/qs-sync.html) is signed in with the same session as the Cinnabar app and does the
reading and writing; this module decides what to send and merges what comes back.

Merging: bookmarks and extensions are a union across devices plus deletion markers ("tombstones"), so a delete
on one device removes the item everywhere and a re-add brings it back. Settings are last-writer-wins.
Open tabs are per device and read-only on the others ("Tabs from other devices").
Extensions added from a folder or a file have no store to install from, so their files travel as well, zipped, one
row each ("extpkg:<id>"), and other devices fetch a package only when they need it.
"""
import base64, hashlib, io, json, os, platform, secrets, socket, sys, time, zipfile
from gi.repository import GLib, JavaScriptCore, WebKit2

SYNC_URL = "quicksilver://cinnabar/qs-sync.html"
KINDS = ("bookmarks", "extensions", "settings", "tabs")
SYNC_PREFS = ("engine", "homepage", "startup", "adblock", "https_upgrade", "default_zoom", "suggestions", "smooth_scroll",
              "popups_block", "cookies", "itp", "autoplay", "memory_saver")
SYNC_LOOK = ("theme", "clock", "home")
TOMB_DAYS = 120
STORE_KINDS = ("chrome", "edge", "firefox")
PACKAGE_KINDS = ("folder", "file")
MAX_SYNCED_PACKAGE = 5 << 20


def zip_folder(path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(path):
            dirs.sort()
            for f in sorted(files):
                full = os.path.join(root, f)
                info = zipfile.ZipInfo(os.path.relpath(full, path).replace(os.sep, "/"), (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                with open(full, "rb") as fh:
                    z.writestr(info, fh.read())
    return buf.getvalue()


class SyncManager:
    def __init__(self, app):
        self.app = app
        s = app.store
        self.device = s.kv_get("sync_device") or secrets.token_hex(12)
        s.kv_set("sync_device", self.device)
        self.view = None
        self.user = None
        self.busy = False
        self.again = False
        self.timer = None
        self.state, self.error, self.last = "off", "", s.kv_get("sync_last_time")
        self.devices, self.remote_tabs = [], []
        self.pushed = {}            # kind -> json of the last push (skip identical writes)
        self.install_queue = []

    def share_remote_tabs(self):
        """Tabs open on the user's other devices, for the desktop's Handoff ("Continue browsing"). Titles and URLs only."""
        try:
            DATA = getattr(sys.modules.get("__main__"), "DATA", None) or getattr(sys.modules.get("quicksilver"), "DATA")
            tmp = os.path.join(DATA, "remote-tabs.json.tmp")
            with open(tmp, "w") as f: json.dump({"devices": self.remote_tabs, "saved": time.time()}, f)
            os.replace(tmp, os.path.join(DATA, "remote-tabs.json"))
        except (OSError, AttributeError): pass

    # ---- settings -----------------------------------------------------------------------------------
    @property
    def name(self):
        return self.app.store.kv_get("sync_device_name") or f"{socket.gethostname()} (Quicksilver)"

    def prefs(self):
        p = {k: True for k in KINDS}
        p.update(self.app.store.kv_get("sync_prefs") or {})
        return p

    def set_pref(self, kind, on):
        if kind in KINDS:
            p = self.prefs(); p[kind] = bool(on)
            self.app.store.kv_set("sync_prefs", p)
            self.soon(1)

    def rename(self, name):
        self.app.store.kv_set("sync_device_name", (name or "").strip()[:80] or None)
        self.soon(1)

    def status(self):
        return {"user": self.user, "state": self.state, "error": self.error, "last": self.last, "prefs": self.prefs(),
                "device": {"id": self.device, "name": self.name},
                "devices": [d for d in self.devices if d["id"] != self.device], "tabs": self.remote_tabs}

    def _changed(self):
        self.app.emit("sync", [self.status()])

    # ---- hidden Cinnabar page -----------------------------------------------------------------------
    def start(self):
        if self.view is not None:
            return
        ucm = WebKit2.UserContentManager()
        ucm.register_script_message_handler_with_reply("qsSync", None)
        ucm.connect("script-message-with-reply-received::qsSync", self._msg)
        self.view = WebKit2.WebView(web_context=self.app.context, user_content_manager=ucm, settings=self.app.web_settings)
        self.view.connect("web-process-terminated", lambda *_: self._restart())
        self.view.load_uri(SYNC_URL)
        GLib.timeout_add_seconds(120, self._tick)

    def _restart(self):
        v, self.view = self.view, None
        if v is not None:
            GLib.idle_add(lambda: (v.destroy(), False)[1])
        GLib.timeout_add_seconds(5, lambda: (self.start(), False)[1])

    def account_changed(self):
        """Signed in or out in Cinnabar: reload the sync page so it picks up the new session."""
        if self.view is not None:
            self.view.reload()
        else:
            self.start()

    def _tick(self):
        if self.user:
            self.cycle()
        return True

    def _msg(self, ucm, value, reply):
        if not (self.view and (self.view.get_uri() or "").startswith(SYNC_URL)):
            reply.return_error_message("Not allowed"); return True
        try:
            msg = json.loads(value.to_json(0))
        except Exception:
            reply.return_error_message("bad message"); return True
        reply.return_value(JavaScriptCore.Value.new_null(value.get_context()))
        if msg.get("m") == "hello":
            u = msg.get("user")
            self.user = {"id": u.get("id"), "email": u.get("email"), "name": u.get("name")} if u else None
            if self.user:
                self.state = "ready"; self.soon(1)
            else:
                self.state, self.devices, self.remote_tabs = "off", [], []
            self._changed()
        elif msg.get("m") == "changed" and msg.get("device") != self.device:
            self.soon(2)
        return True

    def _call(self, body, done):
        def fin(v, res, *_):
            try:
                val = v.call_async_javascript_function_finish(res)
                done(None if val is None or val.is_undefined() or val.is_null() else json.loads(val.to_json(0) or "null"), None)
            except Exception as ex:
                done(None, ex)
        if self.view is None:
            return done(None, RuntimeError("Sync isn't running"))
        self.view.call_async_javascript_function(body, -1, None, None, None, None, fin)

    # ---- scheduling ---------------------------------------------------------------------------------
    def soon(self, delay=4):
        """Something changed locally (or remotely): sync in a few seconds, coalescing bursts."""
        if not self.user:
            return
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(int(delay * 1000), self._fire)

    def _fire(self):
        self.timer = None
        self.cycle()
        return False

    def cycle(self):
        if not self.user:
            return
        if self.busy:
            self.again = True; return
        self.busy, self.state = True, "syncing"
        self._changed()
        dev = {"id": self.device, "name": self.name, "platform": f"{platform.system()} {platform.machine()}"}

        def fail(err):
            self.busy, self.state, self.error = False, "error", str(err)[:300]
            self._changed()

        def pulled(r, err):
            if err:
                return fail(err)
            try:
                rows = self.merge(r or {"items": [], "devices": []})
            except Exception as ex:
                import traceback; traceback.print_exc()
                return fail(ex)
            self._call(f"return await qsSync.push({json.dumps(rows)});", pushed)

        def pushed(r, err):
            if err:
                self.pushed.clear()
                return fail(err)
            self.busy, self.state, self.error = False, "ok", ""
            self.last = time.time()
            self.app.store.kv_set("sync_last_time", self.last)
            self._changed()
            self._next_install()
            if self.again:
                self.again = False
                self.soon(1)
        self._call(f"await qsSync.heartbeat({json.dumps(dev)}); return await qsSync.pull();", pulled)

    def sync_now(self):
        self.pushed.clear()
        self.cycle()

    def forget(self, device_id, done):
        self._call(f"return await qsSync.forget({json.dumps(device_id)});", lambda r, err: (done(err), self.soon(0.5)))

    # ---- merge --------------------------------------------------------------------------------------
    def merge(self, remote):
        p = self.prefs()
        items = {(i["device"], i["kind"]): i for i in remote.get("items") or []}
        self.remote_pkgs = {i["kind"][7:]: i.get("h") for i in remote.get("pkgs") or []}
        self.devices = sorted(({"id": d["id"], "name": d["name"], "platform": d.get("platform", ""), "last_seen": d["last_seen"]}
                               for d in remote.get("devices") or []), key=lambda d: d["last_seen"], reverse=True)
        out = []

        def emit(kind, data, device="*"):
            j = json.dumps(data, sort_keys=True)
            if self.pushed.get((device, kind)) != j:
                out.append({"device": device, "kind": kind, "data": data})
                self.pushed[(device, kind)] = j
        if p["bookmarks"]:
            emit("bookmarks", self.merge_bookmarks((items.get(("*", "bookmarks")) or {}).get("data") or {}))
        if p["extensions"]:
            emit("extensions", self.merge_extensions((items.get(("*", "extensions")) or {}).get("data") or {}))
            out += self.pkg_rows
        if p["settings"]:
            data = self.merge_settings((items.get(("*", "settings")) or {}).get("data") or {})
            if data is not None:
                emit("settings", data)
        names = {d["id"]: d for d in self.devices}
        self.remote_tabs = []
        for (dev, kind), it in items.items():
            if kind == "tabs" and dev != self.device and dev in names:
                d = it.get("data") or {}
                self.remote_tabs.append({"device": dev, "name": names[dev]["name"], "last_seen": names[dev]["last_seen"], "windows": d.get("windows") or []})
        self.remote_tabs.sort(key=lambda d: d["last_seen"], reverse=True)
        self.share_remote_tabs()
        emit("tabs", self.local_tabs() if p["tabs"] else {"windows": []}, device=self.device)
        return out

    @staticmethod
    def _prune(tomb):
        cut = time.time() - TOMB_DAYS * 86400
        return {k: v for k, v in tomb.items() if v > cut}

    # bookmarks ----------------------------------------------------------------------------------------
    def local_bookmarks(self):
        s = self.app.store
        out = {}

        def walk(fid, path):
            for c in s.bm_children(fid):
                if c["type"] == "folder":
                    walk(c["id"], path + [c["title"]])
                elif c.get("url") and c["url"] not in out:
                    out[c["url"]] = {"t": c["title"], "p": path}
        walk("home", [])
        return out

    def _folder(self, path):
        s, fid = self.app.store, "home"
        for name in path:
            f = next((c for c in s.bm_children(fid) if c["type"] == "folder" and c["title"] == name), None)
            fid = f["id"] if f else s.bm_create(fid, name)["id"]
        return fid

    def merge_bookmarks(self, r):
        s = self.app.store
        local = self.local_bookmarks()
        last = set(s.kv_get("sync_bm_last") or [])
        tomb = dict(r.get("tomb") or {})
        now = time.time()
        changed = False
        for url in last - set(local):          # deleted here since the last sync
            tomb[url] = now
        for url in list(tomb):
            if url in local:
                if url in last:                 # deleted on another device
                    for row in s.db.execute("SELECT id FROM bookmarks WHERE kind='bookmark' AND url=?", (url,)).fetchall():
                        s.bm_remove(str(row[0]))
                    changed = True
                else:                           # added again here: un-delete
                    tomb.pop(url)
        for url, it in (r.get("items") or {}).items():
            if url not in local and url not in tomb and url.startswith(("http:", "https:", "file:")):
                s.bm_create(self._folder(it.get("p") or []), it.get("t") or url, url)
                changed = True
        if changed:
            self.app.bookmarks_changed()
            local = self.local_bookmarks()
        s.kv_set("sync_bm_last", sorted(local))
        return {"items": local, "tomb": self._prune(tomb)}

    # extensions ---------------------------------------------------------------------------------------
    def merge_extensions(self, r):
        s, x = self.app.store, self.app.ext
        local = {e.id: {"store": e.meta.get("store"), "source": e.meta.get("source"), "name": e.name}
                 for e in x.exts.values() if e.meta.get("store") in STORE_KINDS}
        for eid, (h, _) in self.local_packages().items():
            e = x.exts[eid]
            local[eid] = {"store": e.meta.get("store"), "source": e.meta.get("source"), "name": e.name, "h": h}
        seen = s.kv_get("sync_pkg_seen") or {}
        last = set(s.kv_get("sync_ext_last") or [])
        tomb = dict(r.get("tomb") or {})
        now = time.time()
        for eid in last - set(local):
            tomb[eid] = now
        for eid in list(tomb):
            if eid in local:
                if eid in last:
                    x.remove(eid); local.pop(eid, None)
                else:
                    tomb.pop(eid)
        queued = [q[0] for q in self.install_queue]
        for eid, it in (r.get("items") or {}).items():
            if eid in tomb:
                continue
            if eid not in local and eid not in x.exts and it.get("store") in STORE_KINDS and x.store_for(it.get("source"))[0]:
                if eid not in queued:
                    self.install_queue.append((eid, it["source"]))
                local[eid] = it                  # keep it in the shared list while it installs
            elif it.get("store") in PACKAGE_KINDS and it.get("h") and self.remote_pkgs.get(eid) == it["h"]:
                mine = local.get(eid)
                # Missing here, or re-added with new files on another device while this copy is the one last synced.
                if mine is None and eid not in x.exts or mine and mine.get("h") != it["h"] and seen.get(eid) == mine.get("h"):
                    if eid not in queued:
                        self.install_queue.append((eid, {"package": it}))
                    local[eid] = it
        for eid in tomb:
            if eid in self.remote_pkgs:
                self._call(f"return await qsSync.drop({json.dumps('extpkg:' + eid)});", lambda r, err: None)
        s.kv_set("sync_pkg_seen", {eid: it["h"] for eid, it in local.items() if it.get("h")})
        self.pkg_rows = [{"device": "*", "kind": "extpkg:" + eid, "data": data} for eid, (h, data) in self.local_packages().items()
                         if local.get(eid, {}).get("h") == h and self.remote_pkgs.get(eid) != h]
        s.kv_set("sync_ext_last", sorted(local))
        return {"items": local, "tomb": self._prune(tomb)}

    def _next_install(self):
        if not self.install_queue or getattr(self, "installing", False):
            return
        eid, src = self.install_queue.pop(0)
        self.installing = True

        def done(e, err):
            self.installing = False
            if err:
                print("sync: couldn't install", src, err)
            self._next_install()
        if isinstance(src, dict):
            it = src["package"]

            def got(r, err):
                if err or not r or not r.get("z"):
                    return done(None, err or "package missing")
                try:
                    pkg = base64.b64decode(r["z"])
                    if hashlib.sha256(pkg).hexdigest() != it["h"]:
                        raise ValueError("package doesn't match its hash")
                    self.app.ext.install_package(pkg, eid, it.get("source") or "", it.get("store") or "file")
                    done(None, None)
                except Exception as ex:
                    done(None, ex)
            self._call(f"return await qsSync.pkg({json.dumps('extpkg:' + eid)});", got)
            return
        self.app.ext.install_from_url(src, confirm=False, done=done)

    def local_packages(self):
        """Folder and file extensions small enough to carry: id -> (sha256 of the zip, row data)."""
        if not hasattr(self, "_pkgs"):
            self._pkgs = {}
        out = {}
        for e in self.app.ext.exts.values():
            if e.meta.get("store") not in PACKAGE_KINDS:
                continue
            key = (e.id, e.meta.get("installed"))
            if key not in self._pkgs:
                try:
                    z = zip_folder(e.path)
                except OSError:
                    continue
                h = hashlib.sha256(z).hexdigest()
                self._pkgs[key] = (h, None if len(z) > MAX_SYNCED_PACKAGE else
                                   {"h": h, "z": base64.b64encode(z).decode(), "name": e.name, "store": e.meta.get("store"), "source": e.meta.get("source") or ""})
            h, data = self._pkgs[key]
            if data:
                out[e.id] = (h, data)
        return out

    # settings -----------------------------------------------------------------------------------------
    def local_settings(self):
        prefs = {k: self.app.prefs.get(k) for k in SYNC_PREFS if k in self.app.prefs}
        look = self.app.store.kv_get("settings") or {}
        return {"prefs": prefs, "look": {k: look[k] for k in SYNC_LOOK if k in look}}

    def merge_settings(self, r):
        s = self.app.store
        snap = self.local_settings()
        last = s.kv_get("sync_settings_last") or {}
        first = not last
        if (first and not r.get("t")) or (not first and snap != last.get("snap")):   # changed here (or nothing synced yet): local wins
            t = time.time()
            s.kv_set("sync_settings_last", {"snap": snap, "t": t})
            return {**snap, "t": t}
        if r.get("t", 0) > last.get("t", 0):                 # changed on another device (or this device is new): apply it
            p = s.kv_get("prefs", {}) or {}
            p.update({k: v for k, v in (r.get("prefs") or {}).items() if k in SYNC_PREFS})
            s.kv_set("prefs", p)
            self.app.apply_prefs()
            look = s.kv_get("settings") or {}
            for k, v in (r.get("look") or {}).items():
                if k in SYNC_LOOK and isinstance(v, dict):
                    look[k] = {**(look.get(k) or {}), **v}
            s.kv_set("settings", look)
            self.app.emit("storage", [{"settings": {"newValue": look}}, "local"])
            if hasattr(self.app, "apply_look"):
                self.app.apply_look()
            s.kv_set("sync_settings_last", {"snap": self.local_settings(), "t": r["t"]})
        return None

    # tabs ---------------------------------------------------------------------------------------------
    def local_tabs(self):
        wins = []
        for w in self.app.get_windows():
            if getattr(w, "private", True) or not hasattr(w, "tabs"):
                continue
            tabs = [{"url": t.view.get_uri() or t.uri, "title": (t.view.get_title() or t.title.get_text() or "")[:200], "pinned": bool(t.pinned)}
                    for t in w.tabs if (t.view.get_uri() or t.uri or "").startswith(("http:", "https:"))]
            if tabs:
                wins.append(tabs[:500])
        return {"name": self.name, "windows": wins}
