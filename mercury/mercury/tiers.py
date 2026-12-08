"""The two six-tier hierarchies.
Files:     delete, erase, destroy, obliterate, annihilate, eviscerate
Processes: end, terminate, kill, purge, obliterate, eviscerate
Each tier reports exactly what it removed. Nothing claims secure erasure: SSDs, snapshots, backups elsewhere
and remote services can all retain data that Mercury cannot reach."""
import configparser, datetime, hashlib, json, os, re, shutil, stat, subprocess, sys, time, urllib.parse
from .errors import MercuryError, CommandFailed, NotFound, Ambiguous, Cancelled
from . import hermes, paths as P
FILE_TIERS = {"delete": 1, "erase": 2, "destroy": 3, "obliterate": 4, "annihilate": 5, "eviscerate": 6}
PROC_TIERS = {"end": 1, "terminate": 2, "kill": 3, "purge": 4, "obliterate": 5, "eviscerate": 6}
TIER_PRIV = {1: "normal", 2: "normal", 3: "limitless", 4: "limitless", 5: "limitless", 6: "god"}
PROTECTED = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/boot", "/etc", "/var/lib/dpkg", "/var/lib/apt",
             "/opt", "/srv", "/root", "/var/lib/flatpak", "/var/lib/mercury")
NEVER = ("/proc", "/sys", "/dev", "/run")                  # kernel and runtime pseudo-filesystems: never, in any mode
LOCAL_FS = {"ext2", "ext3", "ext4", "xfs", "btrfs", "f2fs", "vfat", "exfat", "ntfs", "ntfs3", "fuseblk", "jfs", "reiserfs", "hfsplus", "zfs"}
SECURE_NOTE = "This removes files from the filesystem. It is not a guarantee of secure erasure: SSD wear levelling, snapshots and copies Mercury can't reach may keep data."
MAX_WITHOUT_EXTRA_CONFIRM = 100

def _home(): return os.path.expanduser("~")
def _xdg(n, d): return os.environ.get(n) or os.path.join(_home(), d)
def _state():
    p = os.path.join(_xdg("XDG_STATE_HOME", ".local/state"), "mercury"); os.makedirs(p, exist_ok=True); return p
def backup_dirs():
    return [p for p in (os.path.join(_home(), "Backups"), os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), "mercury/backups")) if os.path.isdir(p)]

# ---- recycle bin (freedesktop Trash specification) ----
def _trash_dir_for(path):
    home_trash = os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), "Trash")
    os.makedirs(home_trash, exist_ok=True)
    if os.lstat(path).st_dev == os.stat(home_trash).st_dev: return home_trash
    top = path
    while not os.path.ismount(top): top = os.path.dirname(top)
    d = os.path.join(top, f".Trash-{os.getuid()}"); os.makedirs(d, mode=0o700, exist_ok=True); return d
def trash(path):
    path = os.path.abspath(path); root = _trash_dir_for(path)
    fd = os.path.join(root, "files"); inf = os.path.join(root, "info")
    os.makedirs(fd, exist_ok=True); os.makedirs(inf, exist_ok=True)
    base = os.path.basename(path.rstrip(os.sep)); name = base; i = 1
    while os.path.lexists(os.path.join(fd, name)) or os.path.exists(os.path.join(inf, name + ".trashinfo")):
        i += 1; stem, ext = os.path.splitext(base); name = f"{stem}.{i}{ext}"
    with open(os.path.join(inf, name + ".trashinfo"), "w") as f:
        f.write(f"[Trash Info]\nPath={urllib.parse.quote(path)}\nDeletionDate={datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n")
    os.rename(path, os.path.join(fd, name))
    return os.path.join(fd, name)
def trash_roots():
    roots = [os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), "Trash")]
    for v in local_volumes():
        d = os.path.join(v, f".Trash-{os.getuid()}")
        if os.path.isdir(d): roots.append(d)
    return roots
def trash_items():
    out = []
    for r in trash_roots():
        d = os.path.join(r, "info")
        if not os.path.isdir(d): continue
        for n in sorted(os.listdir(d)):
            if not n.endswith(".trashinfo"): continue
            c = configparser.ConfigParser(interpolation=None)
            try: c.read(os.path.join(d, n)); orig = urllib.parse.unquote(c["Trash Info"]["Path"]); when = c["Trash Info"].get("DeletionDate", "")
            except Exception: continue
            out.append(dict(name=n[:-10], original=orig, when=when, file=os.path.join(r, "files", n[:-10]), info=os.path.join(d, n)))
    return out
def restore(query):
    low = query.lower().strip()
    m = [t for t in trash_items() if os.path.basename(t["original"]).lower() == low or t["name"].lower() == low or t["original"].lower() == low]
    if not m: m = [t for t in trash_items() if low in os.path.basename(t["original"]).lower()]
    if not m: raise NotFound(f"\"{query}\" isn't in the recycle bin.", "show recycle bin")
    if len(m) > 1: raise Ambiguous("More than one deleted item matches. Which one?", [f"{t['original']} (deleted {t['when']})" for t in m])
    t = m[0]
    if os.path.lexists(t["original"]): raise CommandFailed(f"Something already exists at {t['original']}. Move it first.")
    os.makedirs(os.path.dirname(t["original"]), exist_ok=True); shutil.move(t["file"], t["original"]); os.unlink(t["info"])
    return t["original"]
def empty_trash():
    n = 0
    for t in trash_items(): _rm(t["file"]); os.unlink(t["info"]); n += 1
    return n

# ---- discovery ----
def _rm(path):
    st = os.lstat(path)
    if stat.S_ISDIR(st.st_mode): shutil.rmtree(path)
    else: os.unlink(path)
def local_volumes():
    roots = os.environ.get("MERCURY_VOLUMES")
    if roots: return [r for r in roots.split(":") if r]
    vols, seen = [], set()
    try:
        for line in open("/proc/mounts"):
            dev, mp, fs = line.split()[:3]; mp = mp.replace("\\040", " ")
            if fs in LOCAL_FS and mp not in seen and not mp.startswith(NEVER): seen.add(mp); vols.append(mp)
    except OSError: pass
    return vols
def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def _walk(roots, excluded):
    for r in roots:
        for dp, dns, fns in os.walk(r, onerror=lambda e: None):
            dns[:] = [d for d in dns if not _under(os.path.join(dp, d), excluded) and not os.path.ismount(os.path.join(dp, d))]
            for n in fns + dns: yield os.path.join(dp, n)
def _under(p, prefixes):
    p = os.path.abspath(p)
    return any(p == x or p.startswith(x.rstrip(os.sep) + os.sep) for x in prefixes)
def _name_key(path):
    n = os.path.basename(path.rstrip(os.sep)); s = n
    s = re.sub(r"^\.", "", s); s = re.sub(r"(\.swp|\.swo|\.bak|\.orig|\.old|~|\.tmp)$", "", s, flags=re.I)
    return os.path.splitext(s)[0].lower()

def _references(target, plan):
    """Links pointing at the target, thumbnails, recent-files entries and recycle-bin copies of it."""
    uri = "file://" + urllib.parse.quote(target); m = hashlib.md5(uri.encode()).hexdigest()
    for s in ("normal", "large", "x-large", "xx-large", "fail/gnome-thumbnail-factory"):
        t = os.path.join(_xdg("XDG_CACHE_HOME", ".cache"), "thumbnails", s, m + ".png")
        if os.path.exists(t): plan.add(t, "thumbnail")
    for t in trash_items():
        if t["original"] == target: plan.add(t["file"], "recycle bin copy"); plan.add(t["info"], "recycle bin record")
    plan.recent_uris.add(uri)

class Plan:
    def __init__(self, target): self.target = target; self.items = {}; self.recent_uris = set()
    def add(self, path, why):
        if os.path.lexists(path): self.items.setdefault(path, why)

def build_plan(target, tier, include_important=False, roots=None):
    target = os.path.abspath(target); plan = Plan(target)
    plan.add(target, "target")
    if tier < 3: return plan
    _references(target, plan)
    home = _home(); excluded = list(NEVER) + ([] if include_important else list(PROTECTED))
    if tier == 3: scope = [os.path.dirname(target), home]
    elif tier == 4: scope = [home] + backup_dirs()
    else: scope = local_volumes() + [home] + backup_dirs()
    if roots: scope = roots
    scope = list(dict.fromkeys(s for s in scope if os.path.isdir(s)))
    is_file = os.path.isfile(target) and not os.path.islink(target)
    size = os.path.getsize(target) if is_file else None
    digest = _sha(target) if is_file else None
    base = os.path.basename(target.rstrip(os.sep)); key = _name_key(target)
    for p in _walk(scope, excluded):
        if p == target or _under(p, [target]): continue
        try:
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                dest = os.path.realpath(p)
                if dest == os.path.realpath(target) or _under(dest, [target]): plan.add(p, "link to target")
                continue
            if tier >= 4 and stat.S_ISREG(st.st_mode):
                if size and st.st_size == size and _sha(p) == digest: plan.add(p, "identical copy")
                elif os.path.basename(p) == base and _under(p, backup_dirs()): plan.add(p, "backup")
            if tier == 6 and _name_key(p) == key: plan.add(p, "associated by name")
        except OSError: continue
    if not include_important:
        for p in list(plan.items):
            if p != target and _under(p, PROTECTED): del plan.items[p]
    return plan

def _scrub_recent(uris):
    p = os.path.join(_xdg("XDG_DATA_HOME", ".local/share"), "recently-used.xbel")
    if not uris or not os.path.exists(p): return False
    s = open(p, encoding="utf8", errors="replace").read(); changed = False
    for u in uris:
        s2 = re.sub(r'\s*<bookmark href="' + re.escape(u) + r'".*?</bookmark>', "", s, flags=re.S)
        if s2 != s: changed = True; s = s2
    if changed: open(p, "w", encoding="utf8").write(s)
    return changed

def execute_plan(plan):
    removed, failed = [], []
    # Deepest first, so a directory goes after anything listed inside it.
    for p, why in sorted(plan.items.items(), key=lambda kv: -len(kv[0])):
        if not os.path.lexists(p): continue
        try: _rm(p); removed.append((p, why))
        except OSError as e: failed.append((p, e.strerror))
    if _scrub_recent(plan.recent_uris): removed.append(("recently-used list", "reference"))
    return removed, failed

# ---- process tiers ----
import psutil
ESSENTIAL_NAMES = {"systemd", "systemd-logind", "systemd-journald", "systemd-udevd", "dbus-daemon", "dbus-broker", "Xorg", "lightdm", "NetworkManager", "polkitd", "wpa_supplicant"}
def find_processes(query):
    q = query.strip()
    m = re.fullmatch(r"(?:pid\s+)?(\d+)", q, re.I)
    if m:
        pid = int(m.group(1))
        if not psutil.pid_exists(pid): raise NotFound(f"No process has ID {pid}.", "show processes")
        return [psutil.Process(pid)]
    low = q.lower(); out = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            n = (p.info["name"] or "").lower(); cl = p.info["cmdline"] or []
            base = os.path.basename(cl[0]).lower() if cl else ""
            if low in (n, base) or (len(low) >= 3 and (low in n or low in base)): out.append(p)
        except psutil.Error: continue
    return out
def is_essential(p):
    try: return p.pid == 1 or p.ppid() == 2 or p.pid == 2 or p.name() in ESSENTIAL_NAMES
    except psutil.Error: return True
def _close_windows(pid):
    if not shutil.which("wmctrl") or not os.environ.get("DISPLAY"): return 0
    r = subprocess.run(["wmctrl", "-lp"], capture_output=True, text=True); n = 0
    for line in r.stdout.splitlines():
        f = line.split(None, 4)
        if len(f) >= 3 and f[2].isdigit() and int(f[2]) == pid:
            subprocess.run(["wmctrl", "-ic", f[0]], capture_output=True); n += 1
    return n
def terminate_process(pid, tier, priv):
    """Runs one tier against one PID. On Hermes the kernel's engine does the work and enforces the rules."""
    if tier == 1 and _close_windows(pid):
        # Ask the app to close first, so it can offer to save.
        try: psutil.Process(pid).wait(timeout=5); return dict(signalled=1, protected=0, denied=0, how="closed its window")
        except psutil.TimeoutExpired: return dict(signalled=0, protected=0, denied=0, how="asked it to close; it's still open (it may be waiting for you to save)")
        except psutil.Error: return dict(signalled=1, protected=0, denied=0, how="closed its window")
    if hermes.available():
        if tier >= 3 and os.geteuid() != 0:
            r = priv.root_run([sys.executable, "-m", "mercury.priv_helper", "terminate", str(pid), str(tier)])
            if r.returncode: raise CommandFailed(f"Hermes refused: {r.stderr.strip() or 'error ' + str(r.returncode)}")
            d = json.loads(r.stdout); d["how"] = "Hermes"; return d
        try: d = hermes.terminate(pid, tier); d["how"] = "Hermes"; return d
        except OSError as e:
            if e.errno == 1: raise CommandFailed(f"Hermes won't let this process be ended: it's protected or belongs to someone else ({e.strerror}).")
            raise CommandFailed(f"Hermes refused: {e.strerror}")
    return _terminate_without_hermes(pid, tier)
def _terminate_without_hermes(pid, tier):
    """Only used when running Mercury's tools on another kernel (development and tests)."""
    root = psutil.Process(pid)
    if is_essential(root): return dict(signalled=0, protected=1, denied=0, how="protected")
    targets = [root]
    if tier == 4: targets += root.children()
    elif tier >= 5: targets += root.children(recursive=True)
    if tier == 6:
        pg, sid = os.getpgid(pid), os.getsid(pid)
        for p in psutil.process_iter():
            try:
                if p not in targets and ((os.getpgid(p.pid) == pg and pg == pid) or (os.getsid(p.pid) == sid and sid == pid)): targets.append(p)
            except (OSError, psutil.Error): pass
    res = dict(signalled=0, protected=0, denied=0, how="signals")
    me = {os.getpid(), os.getppid()}
    for p in reversed(targets):
        try:
            if p.pid in me or is_essential(p): res["protected"] += 1; continue
            if tier == 1: p.terminate()
            elif tier == 2: p.resume(); p.terminate()
            else: p.kill()
            res["signalled"] += 1
        except psutil.AccessDenied: res["denied"] += 1
        except psutil.Error: pass
    return res

# ---- "everything" and "root" as targets
_EV_WORDS = r"(?:everything|all|all files|all folders|all data|all apps|all programs|all applications|every file|every folder|\*|/|/\*|root|root folder|root directory|root drive|root filesystem|root file system|system|operating system|os|computer|pc|machine|drive|drives|disk|disks|hard drive|storage|c:|c:\\|c:/)"
EVERYTHING_TARGET = re.compile(r"^(?:(?:the|my|this|entire|whole|all of|all of the|everything on|everything in)\s+)*" + _EV_WORDS + r"(?:\s+(?:folder|directory|drive))?(?:\s+include important)?$", re.I)
def is_everything(arg):
    """True when a target means the whole system: 'everything', 'root', '/', 'the whole computer', 'C:', and so on."""
    a = arg.strip().strip("\"'").strip()
    if not a: return False
    if EVERYTHING_TARGET.match(a): return True
    core = re.sub(r"\s+include important$", "", a, flags=re.I)
    if core.startswith("/") and core.replace("/", "").replace(".", "") == "": return True   # "/", "//", "/./", "/.."
    return False
def is_live():
    """Running from the Mercury USB (live session) rather than an installed system."""
    try: return os.path.exists("/run/live/medium") or " boot=live" in " " + open("/proc/cmdline").read()
    except OSError: return False
LIVE_SKIP = ("/run", "/media", "/mnt", "/drives", "/proc", "/sys", "/dev", "/lib/live")

def wipe(roots, excluded):
    """Removes every file and folder under roots, never crossing into another filesystem and skipping excluded paths.
    Returns (removed, failed)."""
    n = f = 0
    for r in roots:
        try: dev = os.lstat(r).st_dev
        except OSError: continue
        found = []
        for dp, dns, fns in os.walk(r, topdown=True, onerror=lambda e: None):
            keep = []
            for d in dns:
                p = os.path.join(dp, d)
                try: same = os.lstat(p).st_dev == dev
                except OSError: same = False
                if same and not _under(p, excluded) and not os.path.ismount(p): keep.append(d)
            dns[:] = keep
            found += [os.path.join(dp, x) for x in fns + keep if not _under(os.path.join(dp, x), excluded)]
        for p in reversed(found):
            try:
                if os.path.isdir(p) and not os.path.islink(p): os.rmdir(p)
                else: os.unlink(p)
                n += 1
            except OSError: f += 1
    return n, f
if __name__ == "__main__":
    import json, sys
    if sys.argv[1:2] == ["wipe"]:
        a = json.loads(sys.argv[2]); n, f = wipe(a["roots"], a["excluded"]); print(f"Removed {n} items. {f} couldn't be removed.")
