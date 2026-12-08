#!/usr/bin/env python3
"""Task Manager: real processes, threads, trees, per-core CPU, RAM, GPU, disk, network, startup apps, services and priorities.
Ending processes uses the same six tiers as Mercury. Tiers 3-5 ask for an administrator through polkit; tier 6 needs Godmode."""
from trident import memstat as MS
import glob, json, os, re, signal, subprocess, sys, time
from collections import deque
import psutil
from trident.apps.base import *
from mercury import hermes, tiers as T
TIERS = [("End", 1), ("Terminate", 2), ("Kill", 3), ("Purge", 4), ("Obliterate", 5), ("Eviscerate", 6)]
class Graph(Gtk.DrawingArea):
    def __init__(self, n=120, h=120, label="", maxv=100.0): super().__init__(); self.vals = deque([0] * n, maxlen=n); self.maxv = maxv; self.auto = maxv is None; self.set_size_request(120, h); self.connect("draw", self.draw); self.label = label
    def push(self, v): self.vals.append(v); self.queue_draw()
    def draw(self, w, cr):
        W, H = self.get_allocated_width(), self.get_allocated_height(); cr.set_source_rgb(.06, .06, .06); cr.paint(); m = max(max(self.vals), 1) * 1.2 if self.auto else self.maxv; n = len(self.vals)
        cr.set_source_rgba(1, 1, 1, .09); cr.set_line_width(1)
        for i in range(1, 4): cr.move_to(0, H * i / 4); cr.line_to(W, H * i / 4); cr.stroke()
        cr.move_to(0, H)
        for i, v in enumerate(self.vals): cr.line_to(W * i / (n - 1), H - min(v / m, 1) * H)
        cr.line_to(W, H); cr.close_path(); cr.set_source_rgba(.85, .85, .82, .35); cr.fill_preserve(); cr.set_source_rgb(.95, .95, .92); cr.set_line_width(1.4); cr.stroke(); cr.set_source_rgb(1, 1, 1); cr.move_to(6, 15); cr.show_text(self.label)
def gpu_usage():
    """Reads what the driver reports, and returns None rather than invent a number."""
    for p in glob.glob("/sys/class/drm/card*/device/gpu_busy_percent"):
        try: return float(open(p).read())
        except (OSError, ValueError): pass
    for p in glob.glob("/sys/class/drm/card*/gt/gt0/rps_act_freq_mhz"): return None
    if os.path.exists("/usr/bin/nvidia-smi"):
        r = sh("nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits")
        if r.returncode == 0 and r.stdout.strip(): return float(r.stdout.split()[0])
    return None
class App:
    def __init__(self):
        self.w = window("Task Manager", 1180, 780); o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); self.w.add(o); self.nb = Gtk.Notebook(); o.pack_start(self.nb, True, True, 0); self.status = Gtk.Label(xalign=0, margin=6); o.pack_start(self.status, False, False, 0); self.prev_cpu = {}; self.tree_mode = True
        self.nb.append_page(self.apps_page(), Gtk.Label(label="Applications")); self.nb.append_page(self.proc_page(), Gtk.Label(label="Processes")); self.nb.append_page(self.perf_page(), Gtk.Label(label="Performance")); self.nb.append_page(self.startup_page(), Gtk.Label(label="Startup")); self.nb.append_page(self.services_page(), Gtk.Label(label="Services"))
        self.last_net = psutil.net_io_counters(); self.last_disk = psutil.disk_io_counters(); self.last_t = time.time(); self.tick(); GLib.timeout_add(1500, self.tick); self.w.show_all()
    # applications
    def apps_page(self):
        self.av, self.ast = tree(["Application", "Window", "PID", "Memory"], [str, str, int, str]); b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); b.pack_start(scrolled(self.av), True, True, 0); h = Gtk.Box(spacing=6, margin=6); e = Gtk.Button(label="End application"); e.connect("clicked", lambda *_: self.do_tier_selected(self.av, 2, 1)); h.pack_end(e, False, False, 0); b.pack_start(h, False, False, 0); return b
    def refresh_apps(self):
        if not self.nb.get_current_page() == 0: return
        rows = []
        for l in out("wmctrl -lp").splitlines():
            f = l.split(None, 4)
            if len(f) >= 5 and f[2].isdigit() and int(f[2]) > 0:
                try:
                    p = psutil.Process(int(f[2])); cl = p.cmdline()
                    if "trident.shell" in cl: continue  # the desktop's own pills and wallpaper aren't applications
                    # Trident apps are Python modules; show the app, not "python3".
                    name = f[4].split(" - ")[-1] if p.name().startswith("python") else p.name().capitalize()
                    rows.append((name, f[4], p.pid, human(p.memory_info().rss)))
                except psutil.Error: pass
        self.ast.clear(); [self.ast.append(r) for r in rows]
    # processes
    def proc_page(self):
        self.ts = Gtk.TreeStore(int, str, str, float, str, int, int, str, str, GObject_type_long())
        self.pv = Gtk.TreeView(model=self.ts)
        for i, n in enumerate(["PID", "Name", "User", "CPU %", "Memory", "Threads", "Priority", "State", "Command"]):
            r = Gtk.CellRendererText(); c = Gtk.TreeViewColumn(n, r, text=i); c.set_sort_column_id(i); c.set_resizable(True); self.pv.append_column(c)
            if n == "CPU %": c.set_cell_data_func(r, lambda col, cell, m, it, _: cell.set_property("text", f"{m[it][3]:.1f}"))
        self.pv.connect("button-press-event", self.proc_menu); b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); h = Gtk.Box(spacing=6, margin=6); self.filter = Gtk.SearchEntry(); self.filter.set_placeholder_text("Filter by name, PID or user"); self.filter.connect("search-changed", lambda *_: self.refresh_procs()); h.pack_start(self.filter, True, True, 0); t = Gtk.ToggleButton(label="Tree"); t.set_active(True); t.connect("toggled", lambda x: (setattr(self, "tree_mode", x.get_active()), self.refresh_procs())); h.pack_start(t, False, False, 0); self.pause = Gtk.ToggleButton(label="Pause updates"); h.pack_start(self.pause, False, False, 0)
        for n, tr in TIERS[:3]:
            x = Gtk.Button(label=n); x.connect("clicked", lambda _, tr=tr: self.do_tier_selected(self.pv, 0, tr)); h.pack_end(x, False, False, 0)
        b.pack_start(h, False, False, 0); b.pack_start(scrolled(self.pv), True, True, 0); return b
    def sample(self):
        rows = {}
        for p in psutil.process_iter(["pid", "ppid", "name", "username", "memory_info", "num_threads", "nice", "status", "cmdline"]):
            i = p.info
            try: pc = p.cpu_percent(None)
            except psutil.Error: pc = 0
            rows[i["pid"]] = dict(pid=i["pid"], ppid=i["ppid"], name=i["name"] or "?", user=i["username"] or "?", cpu=pc, rss=i["memory_info"].rss if i["memory_info"] else 0, threads=i["num_threads"] or 0, nice=i["nice"] if i["nice"] is not None else 0, state=i["status"] or "", cmd=" ".join(i["cmdline"] or [])[:200])
        return rows
    def refresh_procs(self):
        if self.pause.get_active(): return
        rows = self.sample(); q = self.filter.get_text().lower(); sel = self.selected_pid(self.pv, 0); self.ts.clear(); row = lambda r: [r["pid"], r["name"], r["user"], round(r["cpu"], 1), human(r["rss"]), r["threads"], r["nice"], r["state"], r["cmd"], r["rss"]]; expanded = bool(q) or True
        if q or not self.tree_mode:
            for r in sorted(rows.values(), key=lambda r: -r["rss"]):
                if not q or q in r["name"].lower() or q in str(r["pid"]) or q in r["user"].lower() or q in r["cmd"].lower(): self.ts.append(None, row(r))
        else:
            kids = {}
            for r in rows.values(): kids.setdefault(r["ppid"], []).append(r)
            def add(par, r, depth=0):
                it = self.ts.append(par, row(r))
                for k in sorted(kids.get(r["pid"], []), key=lambda x: x["pid"]): add(it, k, depth + 1)
            for r in sorted(rows.values(), key=lambda r: r["pid"]):
                if r["ppid"] not in rows: add(None, r)
            self.pv.expand_all()
    def selected_pid(self, view, col):
        m, it = view.get_selection().get_selected()
        return m[it][col] if it else None
    def proc_menu(self, v, e):
        if e.button != 3: return False
        path = v.get_path_at_pos(int(e.x), int(e.y))
        if not path: return False
        v.get_selection().select_path(path[0]); pid = self.ts[path[0]][0]; m = Gtk.Menu()
        for n, tr in TIERS:
            it = Gtk.MenuItem(label=f"{tr}. {n}" + {3: " (administrator)", 4: " (administrator)", 5: " (administrator)", 6: " (Godmode)"}.get(tr, "")); it.connect("activate", lambda _, tr=tr: self.do_tier(pid, tr)); m.append(it)
        m.append(Gtk.SeparatorMenuItem())
        for lbl, fn in (("Inspect", lambda: self.inspect(pid)), ("Change priority", lambda: self.set_prio(pid)), ("Pause", lambda: self.signal_(pid, "suspend")), ("Resume", lambda: self.signal_(pid, "resume"))):
            it = Gtk.MenuItem(label=lbl); it.connect("activate", lambda _, fn=fn: fn()); m.append(it)
        m.show_all(); m.popup_at_pointer(e); return True
    def signal_(self, pid, how):
        try: getattr(psutil.Process(pid), how)()
        except psutil.Error as x: error(self.w, "That didn't work", str(x))
    def do_tier_selected(self, view, col, tier):
        pid = self.selected_pid(view, col)
        if pid is None: info(self.w, "Select a process first"); return
        self.do_tier(pid, tier)
    def do_tier(self, pid, tier):
        name = dict((b, a) for a, b in TIERS)[tier]
        try: n = psutil.Process(pid).name()
        except psutil.Error: info(self.w, "That process has already gone."); return
        if tier >= 3 and not confirm(self.w, f"{name} {n} (PID {pid})?", {3: "Stops it immediately. Unsaved work is lost.", 4: "Stops it and its child processes.", 5: "Stops its whole process tree.", 6: "Force-stops everything associated with it, including groups. Needs Godmode from hCommander."}[tier], name): return
        if tier == 6 and hermes.available() and hermes.privilege() != "godmode":
            error(self.w, "Eviscerate needs Godmode", "Open hCommander, type godmode, then: eviscerate process " + str(pid)); return
        if tier <= 2:
            try:
                r = T.terminate_process(pid, tier, None); self.status.set_text(f"{name}: {n}: {r.get('how', '')}")
            except Exception as x: error(self.w, f"{name} didn't work", getattr(x, "message", str(x)))
            GLib.timeout_add(800, lambda: (self.refresh_procs(), False)[1]); return
        root(["python3", "-m", "mercury.priv_helper", "terminate", str(pid), str(tier)], self.w, done=lambda r: (self.status.set_text(f"{name}: {r.stdout.strip()}"), self.refresh_procs()))
    def inspect(self, pid):
        try:
            p = psutil.Process(pid)
            with p.oneshot():
                t = f"Name: {p.name()}\nPID: {pid}\nParent: {p.ppid()}\nUser: {p.username()}\nState: {p.status()}\nPriority (nice): {p.nice()}\nThreads: {p.num_threads()}\nMemory: {human(p.memory_info().rss)}\nStarted: {time.ctime(p.create_time())}\nCommand: {' '.join(p.cmdline())}\n\nChildren: {[c.pid for c in p.children()]}\nThreads:\n" + "\n".join(f"  {th.id}: user {th.user_time:.1f}s, system {th.system_time:.1f}s" for th in p.threads()[:40])
            try: t += "\n\nOpen files:\n" + "\n".join("  " + f.path for f in p.open_files()[:40])
            except psutil.Error: t += "\n\nOpen files: not yours to see."
            try: t += "\n\nConnections:\n" + "\n".join(f"  {c.laddr} {c.raddr} {c.status}" for c in p.net_connections()[:30])
            except psutil.Error: pass
        except psutil.Error as x: t = f"That process can't be read: {x}"
        d = Gtk.Dialog(transient_for=self.w, modal=True, title=f"Process {pid}"); d.add_button("Close", Gtk.ResponseType.CLOSE); d.set_default_size(720, 560); v = Gtk.TextView(); v.set_editable(False); v.set_monospace(True); v.get_buffer().set_text(t); d.get_content_area().pack_start(scrolled(v), True, True, 0); d.show_all(); d.run(); d.destroy()
    def set_prio(self, pid):
        v = ask(self.w, "Change priority", "Nice value, from -20 (first) to 19 (last):", "0")
        if v is None: return
        try:
            n = int(v); p = psutil.Process(pid)
            if n < p.nice(): root(["renice", str(n), "-p", str(pid)], self.w)
            else: p.nice(n)
        except (ValueError, psutil.Error) as x: error(self.w, "That didn't work", str(x))
    # performance
    def perf_page(self):
        g = Gtk.Grid(column_spacing=10, row_spacing=10, margin=12, column_homogeneous=True); self.g_cpu = Graph(label="CPU %"); self.g_ram = Graph(label="RAM %"); self.g_swap = Graph(label="Excursion % used"); self.g_gpu = Graph(label="GPU %"); self.g_disk = Graph(label="Disk MB/s", maxv=None); self.g_net = Graph(label="Network MB/s", maxv=None)
        for i, x in enumerate((self.g_cpu, self.g_ram, self.g_swap, self.g_gpu, self.g_disk, self.g_net)): g.attach(x, i % 3, i // 3, 1, 1); x.set_hexpand(True)
        self.perf_lbl = Gtk.Label(xalign=0); g.attach(self.perf_lbl, 0, 2, 3, 1); cores = Gtk.FlowBox(); cores.set_max_children_per_line(6); self.g_core = []
        for i in range(psutil.cpu_count()):
            c = Graph(n=60, h=70, label=f"Core {i}"); self.g_core.append(c); c.set_size_request(170, 70); cores.add(c)
        g.attach(cores, 0, 3, 3, 1); return scrolled(g)
    def refresh_perf(self):
        per = psutil.cpu_percent(percpu=True); avg = sum(per) / max(len(per), 1); self.g_cpu.push(avg)
        for c, v in zip(self.g_core, per): c.push(v)
        ms = MS.read(); self.g_ram.push(100 * ms["ram_used"] / ms["ram_total"]); self.g_swap.push(100 * ms["exc_used"] / ms["exc_size"] if ms["exc_size"] else 0); gp = gpu_usage(); self.g_gpu.label = "GPU %" if gp is not None else "GPU: this driver doesn't report usage"; self.g_gpu.push(gp or 0); now = time.time(); dt = max(now - self.last_t, .1); n, d = psutil.net_io_counters(), psutil.disk_io_counters()
        nr = ((n.bytes_recv - self.last_net.bytes_recv) + (n.bytes_sent - self.last_net.bytes_sent)) / dt / 1048576; dr = (((d.read_bytes - self.last_disk.read_bytes) + (d.write_bytes - self.last_disk.write_bytes)) / dt / 1048576) if d and self.last_disk else 0; self.g_net.push(nr); self.g_disk.push(dr); self.last_net, self.last_disk, self.last_t = n, d, now
        self.perf_lbl.set_text(f"CPU {avg:.0f}%   " + "   ".join(MS.summary(ms)) + f"\nDisk {dr:.1f} MB/s   Network {nr:.2f} MB/s   Processes {len(psutil.pids())}")
    # startup
    def startup_page(self):
        self.sv, self.sst = tree(["Name", "Command", "Enabled", "File"]); b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); b.pack_start(scrolled(self.sv), True, True, 0); h = Gtk.Box(spacing=6, margin=6); t = Gtk.Button(label="Enable or disable"); t.connect("clicked", self.toggle_startup); h.pack_end(t, False, False, 0); b.pack_start(h, False, False, 0); self.load_startup(); return b
    def load_startup(self):
        self.sst.clear(); seen = {}
        for d in ("/etc/xdg/autostart", os.path.expanduser("~/.config/autostart")):
            for f in sorted(glob.glob(d + "/*.desktop")):
                t = open(f, errors="replace").read(); seen[os.path.basename(f)] = (re.search(r"^Name=(.*)$", t, re.M).group(1) if "Name=" in t else os.path.basename(f), (re.search(r"^Exec=(.*)$", t, re.M) or [None, ""])[1], "No" if re.search(r"^Hidden=true", t, re.M) else "Yes", f)
        [self.sst.append(list(v)) for v in seen.values()]
    def toggle_startup(self, *_):
        m, it = self.sv.get_selection().get_selected()
        if not it: return
        f = m[it][3]; name = os.path.basename(f); dst = os.path.expanduser(f"~/.config/autostart/{name}"); os.makedirs(os.path.dirname(dst), exist_ok=True); t = open(f, errors="replace").read(); t = re.sub(r"^Hidden=.*\n", "", t, flags=re.M)
        if m[it][2] == "Yes": t = t.rstrip("\n") + "\nHidden=true\n"
        open(dst, "w").write(t); self.load_startup()
    # services
    def services_page(self):
        self.vv, self.vst = tree(["Service", "Loaded", "Active", "State", "Description"]); b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); b.pack_start(scrolled(self.vv), True, True, 0); h = Gtk.Box(spacing=6, margin=6)
        for lbl in ("start", "stop", "restart", "enable", "disable"):
            x = Gtk.Button(label=lbl.capitalize()); x.connect("clicked", lambda _, a=lbl: self.svc(a)); h.pack_end(x, False, False, 0)
        r = Gtk.Button(label="Refresh"); r.connect("clicked", lambda *_: self.load_services()); h.pack_start(r, False, False, 0); b.pack_start(h, False, False, 0); self.load_services(); return b
    def load_services(self):
        self.vst.clear()
        for l in out("systemctl list-units --type=service --all --no-legend --plain --no-pager").splitlines():
            f = l.split(None, 4)
            if len(f) >= 4: self.vst.append([f[0], f[1], f[2], f[3], f[4] if len(f) > 4 else ""])
    def svc(self, a):
        m, it = self.vv.get_selection().get_selected()
        if it: root(["systemctl", a, m[it][0]], self.w, done=lambda r: self.load_services())
    def tick(self):
        pg = self.nb.get_current_page(); self.refresh_perf()
        if pg == 0: self.refresh_apps()
        elif pg == 1: self.refresh_procs()
        return True
def GObject_type_long():
    from gi.repository import GObject
    return GObject.TYPE_INT64
def main(): App(); Gtk.main()
if __name__ == "__main__": main()
