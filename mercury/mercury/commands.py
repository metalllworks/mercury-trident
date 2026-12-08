"""The Mercury command library (Section 12). Every entry runs something real and carries its own explanation."""
import datetime, getpass, glob, json, os, platform, re, shlex, shutil, stat, subprocess, sys, time
from .errors import MercuryError, NotFound, Ambiguous, Cancelled, CommandFailed, NeedsPrivilege
from .registry import C, REG, ALIAS, explain_text
from . import paths as PATHS, tiers as T, hermes, parser as PR
q = shlex.quote
RD = dict()  # read-only defaults come from the registry
def R(name, what, cmd, **kw):
    """A read-only command backed by a system tool."""
    def run(m, a): m.sh(cmd.replace("{a}", q(a) if a else "").replace("{A}", a)); return 0
    kw.setdefault("tech", f"Runs: {cmd}"); return C(name, what, run, **kw)
def A(name, what, cmd, changes, reversible="Yes, by running the opposite command.", risk="Low.", need=None, **kw):
    """An administrative command backed by a system tool. `need` is the argument it can't run without."""
    def run(m, a):
        if need and not a: raise MercuryError(f"{name} needs {need}.", kw.get("example") or name)
        m.sh(cmd.replace("{a}", q(a) if a else "").replace("{A}", a), root=True); return 0
    kw.setdefault("tech", f"Runs as root: {cmd}"); kw.setdefault("priv", "limitless")
    return C(name, what, run, changes=changes, reversible=reversible, risk=risk, **kw)
def U(name, what, cmd, changes, reversible="Yes, by running the opposite command.", risk="Low.", **kw):
    def run(m, a): m.sh(cmd.replace("{a}", q(a) if a else "").replace("{A}", a)); return 0
    kw.setdefault("tech", f"Runs: {cmd}"); return C(name, what, run, changes=changes, reversible=reversible, risk=risk, **kw)
def need_arg(a, what, example):
    if not a.strip(): raise MercuryError(f"Please say {what}.", example)
    return a.strip()
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB": return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
def extreme_text(verb, scope):
    s = scope.lower()
    if "process" in s:
        return ("This operation will try to end every process it is allowed to end. Open apps will close without saving, background services will stop, and the computer may log you out or stop responding until it restarts. Hermes still protects kernel threads and init.")
    return ("This operation will attempt to permanently remove all accessible files, applications, user data, configurations, backups, and associated system components across the selected storage devices. It could make the computer unbootable and destroy personal information. Remote information is only affected where the relevant service permits access. Some inaccessible or protected information may remain.")
# ---------------------------------------------------------------- help and information
G = "Help and information"
def _help_list(m, n):
    cmds = sorted((c for c in REG.values() if not c.hidden), key=lambda c: (c.rank, c.name))
    show = cmds if n is None else cmds[:n]
    last = None
    for c in sorted(show, key=lambda c: (c.group, c.rank, c.name)):
        if c.group != last: m.say(f"\n{c.group}:"); last = c.group
        m.say(f"  {c.name:<30} {c.what.split('. ')[0].rstrip('.')}")
    m.say(f"\n{len(show)} of {len(cmds)} commands shown." + ("" if n is None else "  Type: more help, all help, or tldr <command>."))
def _help(m, a):
    if a: return _explain(m, a, False)
    _help_list(m, 30)
def _lookup(a):
    a = a.strip().strip('"').lower()
    a = re.sub(r"^(the )?command ", "", a); a = " ".join(PR.normal(w) for w in a.split())
    if a in REG: return REG[a]
    if a in ALIAS: return REG[ALIAS[a]]
    m = PR.parse(a)
    if m: return m.cmd
    raise NotFound(f"There's no command called \"{a}\".", "search commands " + a.split()[0] if a else "help")
def _explain(m, a, detail):
    need_arg(a, "which command", "tldr obliterate")
    if a.lower().startswith("in detail "): a, detail = a[10:], True
    m.say(explain_text(_lookup(a), detail))
TLDR = {
    "delete": "Delete moves the selected file to the recycle bin. You can get it back with restore.",
    "erase": "Erase permanently removes the selected file without using the recycle bin.",
    "destroy": "Destroy permanently deletes the selected file and its local links, thumbnails and recent-file entries. It requires administrator privileges.",
    "obliterate": "Obliterate permanently deletes the selected file and searches for associated local copies and references. It requires administrator privileges. Some deleted information may be impossible to recover.",
    "annihilate": "Annihilate searches all accessible local storage volumes and backups for matching information and removes it. It requires administrator privileges.",
    "eviscerate": "Eviscerate searches for all accessible data associated with the target and removes it. It requires Godmode. Important system files are left alone unless you add: include important.",
}
def _tldr(m, a):
    need_arg(a, "which command", "tldr obliterate"); c = _lookup(a)
    m.say(TLDR.get(c.name, c.what)); m.say(""); m.say(explain_text(c))
C("help", "Shows 30 useful commands, or explains one.", _help, group=G, rank=1, example="help copy", aliases=("gelp", "commands", "what can you do", "help me"))
C("more help", "Shows 120 commands.", lambda m, a: _help_list(m, 120), group=G, rank=400)
C("all help", "Shows every registered command.", lambda m, a: _help_list(m, None), group=G, rank=401)
C("tldr", "Explains a command in plain language.", _tldr, group=G, rank=2, example="tldr obliterate")
C("explain", "Explains what a command does, what it changes and its risks.", lambda m, a: _explain(m, a, False), group=G, rank=3, example="explain copy")
C("explain in detail", "Explains a command with technical detail.", lambda m, a: _explain(m, a, True), group=G, rank=402, example="explain in detail kill")
C("what does", "Explains a command: what does kill do.", lambda m, a: _explain(m, re.sub(r"\s+do\??$", "", a, flags=re.I), False), group=G, rank=403, example="what does kill do")
def _search_cmds(m, a):
    need_arg(a, "what to look for", "search commands wifi"); low = a.lower(); hits = [c for c in REG.values() if not c.hidden and (low in c.name or low in c.what.lower() or any(low in x for x in c.aliases))]
    for c in hits: m.say(f"  {c.name:<30} {c.what.split('. ')[0]}")
    if not hits: m.say("No commands match that.")
C("search commands", "Finds commands by word.", _search_cmds, group=G, rank=404, example="search commands wifi")
def _examples(m, a):
    if a: m.say(_lookup(a).example); return
    for c in sorted(REG.values(), key=lambda c: c.rank)[:25]: m.say("  " + c.example)
C("examples", "Shows example commands.", _examples, group=G, rank=405, example="examples copy")
def _aliases(m, a):
    if a:
        c = _lookup(a); m.say(f"{c.name}: " + (", ".join(c.aliases) or "no other names")); return
    for k, v in sorted(ALIAS.items()): m.say(f"  {k:<28} means {v}")
C("command aliases", "Lists other names Mercury understands.", _aliases, group=G, rank=406)
def _history(m, a):
    for i, l in enumerate(m.history[-200:], 1): m.say(f"{i:>4}  {l}")
C("command history", "Shows commands you've typed.", _history, group=G, rank=407, aliases=("history",))
C("clear", "Clears the screen.", lambda m, a: m.say("\033[2J\033[H"), group=G, rank=30, changes="Only what's on screen.", aliases=("cls",))
def _os_release():
    d = {}
    try:
        for l in open("/etc/os-release"):
            if "=" in l: k, v = l.strip().split("=", 1); d[k] = v.strip('"')
    except OSError: pass
    return d
def _version(m, a):
    from . import __version__
    m.say(f"{_os_release().get('PRETTY_NAME', 'Mercury 1 \"Trident\"')}"); m.say(f"Mercury language {__version__} ({m.dialect} dialect)")
    if hermes.available():
        v = hermes.version(); m.say(f"Hermes kernel {v['version']} \"{v['codename']}\", MSI ABI {v['abi']}, boot mode {hermes.boot_mode()}")
    else: m.say(f"Kernel: {platform.release()} (not Hermes; Mercury's tools are running on another kernel)")
C("version", "Shows Mercury, Hermes and language versions.", _version, group=G, rank=31)
def _edition():
    try: return open("/etc/mercury/edition").read().strip()
    except OSError: return "not set"
def _about(m, a):
    m.say("Metalworks Mercury 1 \"Trident\""); m.say("Copyright 2026 Metalworks and The Mercury Project."); m.say(f"Edition: {_edition()}")
    m.say("Built with open-source components under their own licenses. See /usr/share/doc/mercury/LICENSES.md.")
    _version(m, "")
C("about", "Shows what this system is.", _about, group=G, rank=32)
def _sysinfo(m, a):
    from .deviceinfo import summary
    for k, v in summary(): m.say(f"{k + ':':<22} {v}")
C("system information", "Shows real hardware and OS details.", _sysinfo, group=G, rank=33, aliases=("system info", "sysinfo", "about this computer"))
def _status(m, a):
    import psutil
    m.say(f"CPU: {psutil.cpu_percent(interval=0.5):.0f}%   Memory: {psutil.virtual_memory().percent:.0f}%   Swap: {psutil.swap_memory().percent:.0f}%")
    m.say(f"Disk (/): {psutil.disk_usage('/').percent:.0f}% used   Uptime: {datetime.timedelta(seconds=int(time.time()-psutil.boot_time()))}")
    m.sh("systemctl is-system-running 2>/dev/null | sed 's/^/Services: /'; systemctl --failed --no-legend --plain 2>/dev/null | head -5", check=False)
C("system status", "Shows how the system is doing right now.", _status, group=G, rank=34)
def _report(m, a):
    _version(m, ""); _sysinfo(m, ""); _status(m, ""); m.say("\nStorage:"); m.sh("lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,MODEL", check=False); m.say("\nNetwork:"); m.sh("nmcli -t device status 2>/dev/null || ip -br addr", check=False); m.say("\nRecent errors:"); m.sh("journalctl -b -p err -n 15 --no-pager 2>/dev/null || true", check=False)
C("system report", "Prints a full report you can share or save.", _report, group=G, rank=408)
def _diagnose(m, a):
    import psutil
    probs = 0
    def chk(ok, good, bad):
        nonlocal probs
        m.say(("  OK   " + good) if ok else ("  FIX  " + bad)); probs += 0 if ok else 1
    chk(psutil.disk_usage("/").percent < 92, "Enough free space on the system drive.", "The system drive is almost full. Try: clean temporary files")
    chk(psutil.virtual_memory().percent < 92, "Memory use is normal.", "Memory is nearly full. Try: what is using my RAM")
    r = subprocess.run("systemctl --failed --no-legend --plain | wc -l", shell=True, capture_output=True, text=True)
    chk((r.stdout.strip() or "0") == "0", "All services are healthy.", "Some services failed. Try: show services")
    chk(subprocess.run("getent hosts deb.debian.org", shell=True, capture_output=True).returncode == 0, "The internet and DNS are reachable.", "No internet or DNS. Try: network diagnostics")
    chk(hermes.available(), "Hermes is answering system calls.", "This isn't running on Hermes.")
    m.say("Nothing needs attention." if not probs else f"{probs} thing(s) need attention.")
C("diagnose system", "Checks common problems and suggests fixes.", _diagnose, group=G, rank=35, aliases=("whats wrong", "what's wrong", "fix my computer"))
C("show time", "Shows the date and time.", lambda m, a: m.say(datetime.datetime.now().strftime("%A, %B %-d, %Y, %-I:%M %p")), group=G, rank=409, aliases=("time", "date"))
# ---------------------------------------------------------------- privileges (handled by the engine; these give them explanations)
G = "Permissions"
_pdoc = dict(group=G, changes="Your privilege level for this session.", reversible="Yes.", takes_args=True)
C("limitless", "Runs one command as administrator, like sudo. Limitless persistent lasts 15 minutes.", None, risk="Commands can change the whole system.", rank=36, example="limitless show disks", tech="Authenticates through sudo and PAM.", **_pdoc)
C("admin", "Same as limitless.", None, rank=410, example="admin show disks", **_pdoc)
C("limitless persistent", "Stays administrator for 15 minutes, with a countdown in the final minute.", None, rank=411, risk="Everything typed for 15 minutes runs with full rights.", **_pdoc)
C("admin persistent", "Same as limitless persistent.", None, rank=412, **_pdoc)
C("godmode", "Highest authorization. Ordinary commands stop asking, and spelling correction turns off. Extreme commands still stop and ask.", None, rank=37, risk="High: mistakes aren't caught. Spelling correction is off.", tech="sudo authenticates once; Hermes records the grant on this process and its children through HSYS_SEC_GOD_ENTER.", **_pdoc)
C("godlike", "Same as godmode. godlike <command> runs just that command at Godmode level.", None, rank=413, example="godlike eviscerate Notes", risk="High.", **_pdoc)
C("mortal", "Leaves Godmode.", None, rank=38, **_pdoc); C("mortality", "Same as mortal.", None, rank=414, **_pdoc)
# ---------------------------------------------------------------- files and folders
G = "Files and folders"
def _cwd(): return os.getcwd()
def _res(a): return PATHS.resolve(a, _cwd())
def _new(a): return PATHS.resolve_new(a, _cwd())
FILE_DOC = dict(group=G)
def _create_file(m, a):
    p = _new(need_arg(a, "the file's name", "create file Notes.txt in Documents"))
    if os.path.exists(p): raise MercuryError(f"{p} already exists.", f"open {p}")
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "x").close(); m.current_file = p; m.say(f"Created {p}"); m.undo_stack.append(("create", p)); m.redo_stack.clear()
for n, al, r in (("create file", ("touch",), 40), ("make file", (), 415), ("new file", (), 416)):
    C(n, "Creates an empty file.", _create_file, rank=r, aliases=al, changes="Adds one new file.", reversible="Yes: delete or undo.", example=f"{n} Notes.txt in Documents", **FILE_DOC)
def _create_folder(m, a):
    p = _new(need_arg(a, "the folder's name", "create folder Homework in Documents"))
    os.makedirs(p, exist_ok=False); m.say(f"Created {p}"); m.undo_stack.append(("create", p)); m.redo_stack.clear()
for n, r in (("create folder", 41), ("make folder", 417), ("new folder", 418)):
    C(n, "Creates a folder.", _create_folder, rank=r, changes="Adds one new folder.", reversible="Yes: delete or undo.", example=f"{n} Homework in Documents", **FILE_DOC)
APPS = {"settings": "trident-settings", "files": "trident-files", "file manager": "trident-files", "terminal": "trident-terminal", "ccommander": "trident-ccommander", "hcommander": "trident-hcommander", "notepad": "trident-notepad", "browser": "x-www-browser", "web browser": "x-www-browser", "firefox": "firefox-esr", "task manager": "trident-taskmanager", "image viewer": "trident-imageviewer", "video player": "trident-videoplayer", "application store": "trident-store", "app store": "trident-store", "store": "trident-store", "device manager": "trident-devices", "system monitor": "trident-sysmon", "calculator": "trident-calculator", "archive manager": "trident-archive", "screenshot tool": "trident-screenshot", "screenshot": "trident-screenshot", "backup utility": "trident-backup", "backup": "trident-backup", "recovery utility": "trident-recovery", "recovery": "trident-recovery", "bluetooth manager": "trident-bluetooth", "network manager": "trident-network", "disk utility": "trident-disks", "update manager": "trident-updates", "package manager": "trident-packages", "key manager": "trident-keys", "password manager": "trident-keys", "log viewer": "trident-logs", "terminal settings": "trident-terminal-settings", "font manager": "trident-fonts", "accessibility tools": "trident-accessibility", "power manager": "trident-power", "steam": "steam", "sober": "flatpak run org.vinegarhq.Sober", "roblox": "flatpak run org.vinegarhq.Sober"}
KNOWN_FOLDERS = {"downloads", "documents", "pictures", "music", "videos", "desktop", "home", "public", "templates"}
def launch_app(m, name):
    low = re.sub(r"\s+(app|application|program)$", "", name.strip().lower())
    cmd = APPS.get(low)
    if not m.is_gui():
        from . import tui
        if tui.run(low): return True
    if cmd and shutil.which(cmd.split()[0]):
        if not m.is_gui(): raise MercuryError(f"{name} needs the graphical desktop. The text-only apps are: files, task manager, settings, store, calculator, clock, weather.", "apps")
        m.detach(shlex.split(cmd)); m.say(f"Opening {name}."); return True
    for d in ("/usr/share/applications", os.path.expanduser("~/.local/share/applications"), "/var/lib/flatpak/exports/share/applications"):
        for f in glob.glob(d + "/*.desktop"):
            try: txt = open(f, errors="replace").read()
            except OSError: continue
            nm = re.search(r"^Name=(.+)$", txt, re.M); ex = re.search(r"^Exec=(.+)$", txt, re.M)
            if nm and ex and nm.group(1).lower() == low:
                if not m.is_gui(): raise MercuryError(f"{name} needs the graphical desktop.")
                m.detach(["gtk-launch", os.path.basename(f)]); m.say(f"Opening {nm.group(1)}."); return True
    return False
def _open(m, a):
    a = need_arg(a, "what to open", "open Notes.txt in Documents"); low = a.lower().strip()
    if re.match(r"^[a-z]+://", low) or re.match(r"^www\.", low):
        if not m.is_gui(): raise MercuryError("Web pages need the graphical desktop.")
        m.detach(["xdg-open", a if "://" in a else "https://" + a]); m.say(f"Opening {a}."); return
    clean = re.sub(r"^(?:the |my )", "", low); clean = re.sub(r"\s+folder$", "", clean)
    if clean not in KNOWN_FOLDERS and launch_app(m, a): return
    p = _res(a)
    if os.path.isdir(p):
        if m.is_gui(): m.detach(["trident-files", p] if shutil.which("trident-files") else ["xdg-open", p]); m.say(f"Opening {p}.")
        else: _enter(m, p); _ls(m, "")
    else:
        m.current_file = p
        if p.endswith(".mer"): from . import lang; lang.run_file(m, p)
        elif m.is_gui(): m.detach(["xdg-open", p]); m.say(f"Opening {p}.")
        else: m.say(f"Now working in {p}. Type: read, edit or start text."); 
C("open", "Opens a file, folder, website or app.", _open, group=G, rank=4, example="open my Downloads folder", aliases=("launch",), changes="Nothing by itself.")
def _enter(m, a):
    p = _res(need_arg(a, "which folder", "enter Documents"))
    if not os.path.isdir(p): raise MercuryError(f"{p} is a file, not a folder.", f"open {p}")
    m.prev_dirs.append(os.getcwd()); os.chdir(p); m.say(p)
for n, al, r in (("enter", ("cd",), 42), ("navigate to", ("go to",), 419)):
    C(n, "Moves into a folder.", _enter, rank=r, aliases=al, example=f"{n} Documents", changes="Your current folder.", reversible="Yes: go back.", **FILE_DOC)
def _go_home(m, a): m.prev_dirs.append(os.getcwd()); os.chdir(m.home); m.say(m.home)
C("go home", "Moves to your home folder.", _go_home, rank=43, changes="Your current folder.", reversible="Yes: go back.", **FILE_DOC)
def _go_back(m, a):
    if not m.prev_dirs: m.say("There's nowhere to go back to."); return
    os.chdir(m.prev_dirs.pop()); m.say(os.getcwd())
C("go back", "Returns to the previous folder.", _go_back, rank=44, changes="Your current folder.", **FILE_DOC)
def _go_up(m, a): m.prev_dirs.append(os.getcwd()); os.chdir(".."); m.say(os.getcwd())
C("go up", "Moves up one folder.", _go_up, rank=45, changes="Your current folder.", reversible="Yes: go back.", **FILE_DOC)
def _ls(m, a, kind="all", hidden=False):
    d = _res(a) if a else _cwd()
    if not os.path.isdir(d): raise MercuryError(f"{d} is a file.", f"properties {d}")
    es = sorted(os.scandir(d), key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
    for e in es:
        if not hidden and e.name.startswith("."): continue
        isd = e.is_dir(follow_symlinks=False)
        if (kind == "files" and isd) or (kind == "folders" and not isd): continue
        try: sz = "" if isd else human(e.stat(follow_symlinks=False).st_size)
        except OSError: sz = "?"
        m.say(f"  {e.name + ('/' if isd else ''):<44} {sz}")
C("show files", "Lists files and folders here, or in a place you name.", lambda m, a: _ls(m, a), rank=5, aliases=("ls", "list files", "dir", "what's here", "whats here"), example="show files in Documents", **FILE_DOC)
C("show folders", "Lists only folders.", lambda m, a: _ls(m, a, "folders"), rank=420, **FILE_DOC)
C("show all", "Lists everything, including hidden files.", lambda m, a: _ls(m, a, "all", True), rank=421, **FILE_DOC)
C("show hidden", "Lists hidden files.", lambda m, a: _ls(m, a, "all", True), rank=422, **FILE_DOC)
def _find(m, a, kind=None):
    a = re.sub(r"^(?:called|named)\s+", "", need_arg(a, "what to look for", "find file homework"))
    hits = PATHS.search_tree(m.home, a, exact=False)
    if kind == "dir": hits = [h for h in hits if os.path.isdir(h)]
    if kind == "file": hits = [h for h in hits if not os.path.isdir(h)]
    for h in hits[:200]: m.say(h)
    m.say(f"Found {len(hits)}." if hits else f"I didn't find anything called \"{a}\" in your files.")
for n, k, r, al in (("find file", None, 6, ("find",)), ("search files", None, 423, ()), ("find folder", "dir", 424, ())):
    C(n, "Searches your files by name.", lambda m, a, k=k: _find(m, a, k), rank=r, aliases=al, example=f"{n} homework", **FILE_DOC)
def _split_to(a, words=(" to ", " into ", " as ")):
    for w in words:
        i = a.lower().rfind(w)
        if i > 0: return a[:i].strip(), a[i + len(w):].strip()
    parts = PR.split_words(a)
    if len(parts) == 2: return parts[0], parts[1]
    raise MercuryError("Please say what and where.", "copy Notes.txt to Documents")
def _dest(src, dst):
    d = _new(dst)
    return os.path.join(d, os.path.basename(src)) if os.path.isdir(d) else d
def _no_overwrite(m, d):
    if os.path.lexists(d) and not m.confirm(f"{d} already exists. Replace it?"): raise Cancelled()
    if os.path.lexists(d): T.trash(d)
def _copy(m, a):
    s, d = _split_to(need_arg(a, "what to copy and where", "copy Notes.txt to Documents")); s = _res(s); d = _dest(s, d); _no_overwrite(m, d)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    shutil.copytree(s, d, symlinks=True) if os.path.isdir(s) else shutil.copy2(s, d)
    m.say(f"Copied to {d}"); m.undo_stack.append(("create", d)); m.redo_stack.clear()
C("copy", "Copies a file or folder.", _copy, rank=7, aliases=("cp",), changes="Adds a copy at the destination.", reversible="Yes: undo removes the copy.", example="copy Notes.txt to Documents", **FILE_DOC)
def _move(m, a):
    s, d = _split_to(need_arg(a, "what to move and where", "move Notes.txt to Documents")); s = _res(s); d = _dest(s, d); _no_overwrite(m, d)
    os.makedirs(os.path.dirname(d), exist_ok=True); shutil.move(s, d); m.say(f"Moved to {d}"); m.undo_stack.append(("move", s, d)); m.redo_stack.clear()
C("move", "Moves a file or folder.", _move, rank=8, aliases=("mv",), changes="Moves the item.", reversible="Yes: undo moves it back.", example="move Notes.txt to Documents", **FILE_DOC)
def _rename(m, a):
    s, n = _split_to(need_arg(a, "the old and new names", "rename Notes.txt to Ideas.txt")); s = _res(s); d = os.path.join(os.path.dirname(s), n)
    if os.path.lexists(d): raise MercuryError(f"{n} already exists here.")
    os.rename(s, d); m.say(f"Renamed to {d}"); m.undo_stack.append(("move", s, d)); m.redo_stack.clear()
C("rename", "Renames a file or folder.", _rename, rank=9, changes="The item's name.", reversible="Yes: undo.", example="rename Notes.txt to Ideas.txt", **FILE_DOC)
def _dup(m, a):
    s = _res(need_arg(a, "what to duplicate", "duplicate Notes.txt")); stem, ext = os.path.splitext(s); i = 1; d = f"{stem} copy{ext}"
    while os.path.lexists(d): i += 1; d = f"{stem} copy {i}{ext}"
    shutil.copytree(s, d, symlinks=True) if os.path.isdir(s) else shutil.copy2(s, d); m.say(f"Created {d}"); m.undo_stack.append(("create", d)); m.redo_stack.clear()
C("duplicate", "Makes a copy next to the original.", _dup, rank=425, changes="Adds a copy.", reversible="Yes: undo.", **{**FILE_DOC, "example": "duplicate Notes.txt"})
def _props(m, a):
    p = _res(need_arg(a, "which file or folder", "properties Notes.txt")); st = os.lstat(p)
    m.say(f"Name:      {os.path.basename(p)}\nLocation:  {os.path.dirname(p)}\nType:      {'Folder' if stat.S_ISDIR(st.st_mode) else 'Link' if stat.S_ISLNK(st.st_mode) else 'File'}\nSize:      {human(_size(p))}\nModified:  {datetime.datetime.fromtimestamp(st.st_mtime):%c}\nOwner:     {_uname(st.st_uid)}\nAccess:    {stat.filemode(st.st_mode)}")
    if shutil.which("file") and os.path.isfile(p): m.sh(f"file -b {q(p)} | sed 's/^/Contents:  /'", check=False)
def _uname(u):
    try: import pwd; return pwd.getpwuid(u).pw_name
    except KeyError: return str(u)
def _size(p):
    if not os.path.isdir(p) or os.path.islink(p): return os.lstat(p).st_size
    t = 0
    for dp, _, fs in os.walk(p, onerror=lambda e: None):
        for f in fs:
            try: t += os.lstat(os.path.join(dp, f)).st_size
            except OSError: pass
    return t
C("properties", "Shows details of a file or folder.", _props, rank=46, example="properties Notes.txt", **FILE_DOC)
C("size", "Shows how big a file or folder is.", lambda m, a: m.say(human(_size(_res(a or ".")))), rank=426, example="size Documents", **FILE_DOC)
def _sort(m, a):
    how = "name"; mt = re.match(r"(?:by\s+)?(name|size|date|type)\s*(.*)", a, re.I)
    if mt: how, a = mt.group(1).lower(), mt.group(2)
    d = _res(a) if a else _cwd(); es = [e for e in os.scandir(d) if not e.name.startswith(".")]
    key = {"name": lambda e: e.name.lower(), "size": lambda e: -e.stat().st_size, "date": lambda e: -e.stat().st_mtime, "type": lambda e: os.path.splitext(e.name)[1].lower()}[how]
    for e in sorted(es, key=key): m.say(f"  {e.name:<44} {human(e.stat().st_size)}")
C("sort files", "Lists files sorted by name, size, date or type.", _sort, rank=427, example="sort files by size", **FILE_DOC)
def _hide(m, a):
    p = _res(need_arg(a, "what to hide", "hide Notes.txt")); d = os.path.join(os.path.dirname(p), "." + os.path.basename(p)); os.rename(p, d); m.say(f"Hidden as {d}"); m.undo_stack.append(("move", p, d)); m.redo_stack.clear()
C("hide", "Hides a file by renaming it with a leading dot.", _hide, rank=428, changes="The item's name.", reversible="Yes: undo.", example="hide Notes.txt", **FILE_DOC)
def _compress(m, a):
    a = need_arg(a, "what to compress", "compress Documents to backup.zip")
    try: s, d = _split_to(a, (" to ", " into ", " as "))
    except MercuryError: s, d = a, None
    s = _res(s); d = os.path.abspath(d or s.rstrip("/") + ".tar.gz"); base = os.path.dirname(s); nm = os.path.basename(s)
    cmd = f"cd {q(base)} && " + (f"zip -qr {q(d)} {q(nm)}" if d.endswith(".zip") else f"tar -cf {q(d)} --auto-compress {q(nm)}")
    m.sh(cmd); m.say(f"Created {d}"); m.undo_stack.append(("create", d)); m.redo_stack.clear()
C("compress", "Packs files into an archive (.zip or .tar.gz).", _compress, rank=429, changes="Adds an archive file.", reversible="Yes: undo removes the archive.", example="compress Documents to backup.zip", **FILE_DOC)
def _extract(m, a):
    a = need_arg(a, "what to extract", "extract backup.zip to Documents")
    try: s, d = _split_to(a, (" to ", " into "))
    except MercuryError: s, d = a, None
    s = _res(s); d = _new(d) if d else os.path.splitext(s)[0].removesuffix(".tar"); os.makedirs(d, exist_ok=True)
    m.sh(f"unzip -q -o {q(s)} -d {q(d)}" if s.lower().endswith(".zip") else f"bsdtar -xf {q(s)} -C {q(d)}"); m.say(f"Extracted to {d}")
C("extract", "Unpacks an archive.", _extract, rank=430, changes="Adds the extracted files.", reversible="Delete the folder.", example="extract backup.zip to Documents", **FILE_DOC)
def _link(m, a):
    s, d = _split_to(need_arg(a, "what to link and where", "create link Notes.txt to Desktop")); s = _res(s); d = _dest(s, d); os.symlink(s, d); m.say(f"Link created at {d}"); m.undo_stack.append(("create", d)); m.redo_stack.clear()
for n, r in (("create shortcut", 431), ("create link", 432)):
    C(n, "Creates a link to a file or folder.", _link, rank=r, changes="Adds a link.", reversible="Yes: undo.", example=f"{n} Notes.txt to Desktop", **FILE_DOC)
# ---- the file hierarchy, shared with process tiers where the names overlap
def _strip_kind(a):
    m = re.match(r"^(?:the\s+)?(file|folder|process|app|application|program)\s+(.+)$", a, re.I)
    if m: return ("process" if m.group(1).lower() in ("process", "app", "application", "program") else "file"), m.group(2)
    m = re.match(r"^(.+?)\s+(process|app|application|file|folder)$", a, re.I)
    if m: return ("process" if m.group(2).lower() in ("process", "app", "application") else "file"), m.group(1)
    return None, a
def _file_tier(m, verb, a):
    tier = T.FILE_TIERS[verb]; include = False
    mm = re.search(r"\s+include important\s*$", a, re.I)
    if mm:
        if tier != 6: raise MercuryError("include important only works with eviscerate.")
        include = True; a = a[:mm.start()]
    if tier == 6 and (T.EVERYTHING_RE.match(a.strip()) or T.is_everything(a)): return _everything(m, include)
    if T.is_everything(a): raise MercuryError(f"{verb} works on files and folders. For the whole system, my lord, only eviscerate will do, and it asks five times.", "godmode eviscerate everything", "M403")
    p = _res(a); guard = T.PROTECTED + T.NEVER
    if os.path.abspath(p) in ("/", m.home) or (T._under(p, guard) and not include):
        raise MercuryError(f"{p} is protected, so {verb} won't touch it." + (" Eviscerate can, with: include important." if tier == 6 else ""), None, "M403")
    if T._under(p, T.NEVER): raise MercuryError(f"{p} belongs to the running kernel and can't be removed.")
    if tier == 1:
        d = T.trash(p); m.say(f"Moved to the recycle bin: {os.path.basename(p)}. Type: restore {os.path.basename(p)}"); m.undo_stack.append(("trash", p, d)); m.redo_stack.clear(); return
    m.say("Looking for everything associated with it..." if tier >= 3 else "")if tier >= 3 else None
    plan = T.build_plan(p, tier, include)
    if len(plan.items) > 1 or tier >= 3:
        m.say(f"{verb.capitalize()} will permanently remove {len(plan.items)} item(s):")
        for x, why in list(plan.items.items())[:40]: m.say(f"  {x}  ({why})")
        if len(plan.items) > 40: m.say(f"  ...and {len(plan.items) - 40} more")
    if len(plan.items) > T.MAX_WITHOUT_EXTRA_CONFIRM:
        m.extreme_confirm(verb, a, f"\nThis matched {len(plan.items)} items, which is unusually many.")
    elif not m.confirm(f"Permanently remove {'it' if len(plan.items) == 1 else 'these'}? This can't be undone."): raise Cancelled()
    removed, failed = T.execute_plan(plan)
    m.say(f"Removed {len(removed)} item(s)." + (f" {len(failed)} couldn't be removed:" if failed else ""))
    for x, e in failed: m.say(f"  {x}: {e}")
    if tier >= 3: m.say(T.SECURE_NOTE)
def _everything(m, include):
    """Reached only after the engine's five confirmations. Removes user data on every local volume.
    On the Mercury USB it stays inside the live session: one filesystem, never another drive, never the USB itself."""
    excluded = list(T.NEVER) + ([] if include else list(T.PROTECTED)); live = T.is_live()
    if live: excluded += list(T.LIVE_SKIP); roots = [os.environ.get("MERCURY_LIVE_ROOT", "/")]
    else: roots = T.local_volumes() or ["/"]
    if include and os.geteuid() != 0 and not os.environ.get("MERCURY_VOLUMES"):
        # include important means everything, including files only root may remove: the removal runs as root
        m.say("Removing everything as root. Your password is asked by sudo.")
        rc = m.tty(["sudo", sys.executable, "-m", "mercury.tiers", "wipe", json.dumps({"roots": roots, "excluded": excluded})])
        m.say("This was the live session, so it lives in memory: restart and it comes back. Nothing on this computer's drives was touched." if live else T.SECURE_NOTE); return rc
    n, f = T.wipe(roots, excluded)
    m.say(f"Removed {n} items. {f} couldn't be removed.")
    m.say("This was the live session, so it lives in memory: restart and it comes back. Nothing on this computer's drives was touched." if live else T.SECURE_NOTE)
T.EVERYTHING_RE = re.compile(r"^(everything|all|all files|all data|\*|/)$", re.I)
_tdoc = dict(group=G, destructive=True)
def _simple_file(verb):
    def run(m, a):
        a = need_arg(a, "what to " + verb, f"{verb} Notes.txt"); kind, a2 = _strip_kind(a)
        if kind != "process" and T.is_everything(a2): return _file_tier(m, verb, a2)   # "root", "/", "the whole computer": files, never processes named root
        if kind == "process" and verb in T.PROC_TIERS: return _proc_tier(m, verb, a2)
        if verb in T.PROC_TIERS and kind is None:
            hasf = bool(PATHS.candidates(a2, _cwd()))
            if verb in T.PROC_TIERS and T.EVERYTHING_PROCS.match(a2): return _all_processes(m, verb)
            hasp = False
            if not T.EVERYTHING_RE.match(a2):
                try: hasp = bool(T.find_processes(a2))
                except MercuryError: pass
            if hasf and hasp: raise Ambiguous(f"\"{a2}\" could mean a file or a running process. Which one?", [f"{verb} file {a2}", f"{verb} process {a2}"])
            if hasp and not hasf: return _proc_tier(m, verb, a2)
        return _file_tier(m, verb, a2)
    return run
T.EVERYTHING_PROCS = re.compile(r"^(all processes|every process|all apps)$", re.I)
C("delete", "Moves a file to the recycle bin. You can restore it.", _simple_file("delete"), rank=10, aliases=("rm", "trash", "recycle"), changes="Moves the item to the recycle bin.", reversible="Yes: restore or undo.", risk="Low.", example="delete Notes.txt", tech="Follows the freedesktop Trash specification.", **_tdoc)
C("erase", "Permanently removes a file, skipping the recycle bin.", _simple_file("erase"), rank=11, changes="Removes the item.", reversible="No.", risk="The file is gone from the filesystem.", example="erase Notes.txt", **_tdoc)
C("destroy", "Permanently deletes a file plus its links, thumbnails and recent-file entries.", _simple_file("destroy"), priv="limitless", rank=433, changes="Removes the item and local references to it.", reversible="No.", risk="Links to the file stop working.", example="limitless destroy Notes.txt", **_tdoc)
C("obliterate", "Files: removes the file plus local copies, references and backups. Processes: ends the whole process tree.", _simple_file("obliterate"), priv="limitless", rank=434, changes="Removes the file, identical copies, references and matching backups; or ends a process tree.", reversible="No.", risk="Identical copies you wanted to keep are removed too. Mercury lists them first.", example="limitless obliterate Notes.txt", tech="Copies are matched by SHA-256 across your home folder and backups.", **_tdoc)
C("annihilate", "Searches every local storage volume and backup for matching data and removes it.", _simple_file("annihilate"), priv="limitless", rank=435, aliases=("annhilate",), changes="Removes matching data on all local volumes.", reversible="No.", risk="Reaches other drives, including backups. Mercury lists matches first.", example="limitless annihilate Notes.txt", **_tdoc)
C("eviscerate", "Files: removes all accessible data associated with the target, skipping system files unless you add include important. Processes: force-ends everything associated, including groups.", _simple_file("eviscerate"), priv="god", rank=436, aliases=("evicerate",), changes="Removes all associated data, or ends all associated processes.", reversible="No.", risk="Very high. Matches by name as well as content. Include important could stop the computer booting.", example="eviscerate Notes include important", **_tdoc)
ROOT_WARNING = ("Root is the computer's master account. As root, nothing stops a mistake: one wrong command can delete the "
    "operating system, other people's files, or every drive. Mercury's safety checks don't apply inside a root shell. "
    "Type exit to leave it.")
def _root_shell(m, a):
    m.extreme_confirm("root", "the root account", body=ROOT_WARNING, rounds=5)
    m.say("Opening a root shell. Your password is asked by sudo, not by Mercury.")
    return m.tty(["sudo", "-i"])
C("root", "Opens a root shell (the master account) after a clear warning and five confirmations.", _root_shell, rank=437, aliases=("become root", "root shell", "open root", "access root", "sudo -i"), changes="Gives you full control of the computer until you type exit.", reversible="Leave with exit.", risk="Very high: nothing checks what you run as root.", example="root", group="Privilege")
def _empty(m, a):
    n = len(T.trash_items())
    if not n: m.say("The recycle bin is already empty."); return
    if not m.confirm(f"Permanently remove {n} item(s) from the recycle bin?"): raise Cancelled()
    m.say(f"Emptied {T.empty_trash()} item(s).")
C("empty recycle bin", "Permanently removes everything in the recycle bin.", _empty, rank=47, group=G, destructive=True, changes="Removes recycled items.", reversible="No.", risk="Those items can't be restored afterward.")
def _showbin(m, a):
    its = T.trash_items()
    for t in its: m.say(f"  {t['original']}  (deleted {t['when']})")
    m.say(f"{len(its)} item(s)." if its else "The recycle bin is empty.")
C("show recycle bin", "Lists what's in the recycle bin.", _showbin, rank=48, group=G)
def _restore(m, a): m.say(f"Restored to {T.restore(need_arg(a, 'what to restore', 'restore Notes.txt'))}")
C("restore", "Brings a deleted file back from the recycle bin.", _restore, rank=12, group=G, changes="Moves the item back.", reversible="Yes: delete it again.", example="restore Notes.txt")
def _undo(m, a):
    if not m.undo_stack: m.say("There's nothing to undo."); return
    op = m.undo_stack.pop()
    if op[0] == "create": d = T.trash(op[1]); m.redo_stack.append(("trash_redo", op[1], d)); m.say(f"Undone. {op[1]} went to the recycle bin.")
    elif op[0] == "move": shutil.move(op[2], op[1]); m.redo_stack.append(op); m.say(f"Moved back to {op[1]}")
    elif op[0] == "trash":
        info = [t for t in T.trash_items() if t["file"] == op[2]]
        shutil.move(op[2], op[1])
        for t in info: os.unlink(t["info"])
        m.redo_stack.append(op); m.say(f"Restored {op[1]}")
def _redo(m, a):
    if not m.redo_stack: m.say("There's nothing to redo."); return
    op = m.redo_stack.pop()
    if op[0] == "move": shutil.move(op[1], op[2]); m.undo_stack.append(op); m.say(f"Moved to {op[2]}")
    elif op[0] == "trash": d = T.trash(op[1]); m.undo_stack.append(("trash", op[1], d)); m.say(f"Deleted {op[1]} again.")
    elif op[0] == "trash_redo": T.restore(op[1]); m.undo_stack.append(("create", op[1])); m.say(f"Restored {op[1]}")
C("undo", "Reverses your last file change in this session.", _undo, rank=13, group=G, changes="Reverses the last create, move, rename or delete.", reversible="Yes: redo.")
C("redo", "Repeats what you just undid.", _redo, rank=437, group=G, changes="Reapplies the last undone change.", reversible="Yes: undo.")
# ---------------------------------------------------------------- text and editing
G = "Text and editing"
def _target_file(m, a, must=True):
    if a: p = _res(a); m.current_file = p; return p
    if m.current_file: return m.current_file
    if must: raise MercuryError("Open a file first. Writing only works inside a file.", "edit Notes.txt")
def _read_input(m, a=""):
    return m.stdin_text if m.stdin_text is not None else open(_target_file(m, a), encoding="utf8", errors="replace").read()
def _start_text(m, a):
    if a:
        p = PATHS.candidates(a, _cwd()); m.current_file = p[0] if len(p) == 1 else _new(a)
        if len(p) > 1: raise Ambiguous("More than one file matches.", p)
    if not m.current_file: raise MercuryError("Writing mode works only inside a file.", "start text Notes.txt")
    m.say(f"Writing to {m.current_file}. Enter makes a new line. Finish with Ctrl+Enter (in hCommander or cCommander), a line saying end text, or Ctrl+D.")
    lines = []
    while True:
        try: l = m.input_fn("")
        except EOFError: break
        if l.strip().lower() in ("end text", "end typing"): break
        if l.endswith("\x1b[13;5u"): lines.append(l[:-7]); break
        lines.append(l)
    os.makedirs(os.path.dirname(os.path.abspath(m.current_file)), exist_ok=True)
    with open(m.current_file, "a", encoding="utf8") as f: f.write("\n".join(lines) + ("\n" if lines else ""))
    m.say(f"Saved {len(lines)} line(s) to {m.current_file}.")
for n, r in (("start text", 49), ("start typing", 438)):
    C(n, "Starts writing into the open file, line by line.", _start_text, rank=r, group=G, changes="Adds text to the file.", reversible="Edit the file to remove it.", example=f"{n} Notes.txt")
for n in ("end text", "end typing"):
    C(n, "Ends writing mode.", lambda m, a: m.say("You aren't writing right now."), rank=439, group=G)
def _edit(m, a):
    p = PATHS.candidates(a, _cwd()) if a else [m.current_file] if m.current_file else []
    if len(p) > 1: raise Ambiguous("More than one file matches.", p)
    f = p[0] if p else _new(need_arg(a, "which file", "edit Notes.txt")); m.current_file = f
    if m.is_gui() and shutil.which("trident-notepad"): m.detach(["trident-notepad", f]); m.say(f"Opening {f} in Notepad.")
    else: m.tty([os.environ.get("EDITOR", "nano"), f])
C("edit", "Opens a file for editing.", _edit, rank=14, group=G, example="edit Notes.txt", changes="Whatever you save.")
def _read(m, a): m.say(_read_input(m, a).rstrip("\n"))
C("read", "Shows a file's contents.", _read, rank=15, group=G, aliases=("cat", "show file"), example="read Notes.txt")
def _write(m, a, mode="w"):
    mt = re.match(r'^(.*?)\s+to\s+(.+)$', a, re.S)
    if not mt: raise MercuryError("Say what to write, and to which file.", 'write "hello" to Notes.txt')
    txt = mt.group(1).strip().strip("\"'"); p = PATHS.candidates(mt.group(2), _cwd()); f = p[0] if len(p) == 1 else _new(mt.group(2))
    if len(p) > 1: raise Ambiguous("More than one file matches.", p)
    if mode == "w" and os.path.exists(f) and os.path.getsize(f) and not m.confirm(f"Replace what's in {f}?"): raise Cancelled()
    with open(f, mode, encoding="utf8") as h: h.write(txt + "\n")
    m.current_file = f; m.say(f"Saved {f}")
C("write", "Replaces a file's contents with some text.", _write, rank=440, group=G, changes="The file's contents.", reversible="No, unless you have a copy.", risk="Replaces what was there.", example='write "hello" to Notes.txt')
C("append", "Adds text to the end of a file.", lambda m, a: _write(m, a, "a"), rank=441, group=G, changes="Adds to the file.", reversible="Edit the file.", example='append "hello" to Notes.txt')
def _replace(m, a):
    mt = re.match(r'^(.+?)\s+with\s+(.+?)\s+in\s+(.+)$', a, re.S)
    if not mt: raise MercuryError("Say what to replace, with what, and in which file.", "replace cat with dog in Notes.txt")
    x, y, f = mt.group(1).strip("\"'"), mt.group(2).strip("\"'"), _res(mt.group(3)); s = open(f, encoding="utf8").read(); n = s.count(x)
    open(f, "w", encoding="utf8").write(s.replace(x, y)); m.say(f"Replaced {n} place(s).")
C("replace", "Replaces text in a file.", _replace, rank=442, group=G, changes="The file's contents.", reversible="Replace it back, if the text was unique.", example="replace cat with dog in Notes.txt")
def _find_text(m, a):
    mt = re.match(r'^(.+?)\s+in\s+(.+)$', a, re.S)
    if m.stdin_text is not None: pat, src = a.strip("\"'"), m.stdin_text
    elif mt: pat, src = mt.group(1).strip("\"'"), open(_res(mt.group(2)), encoding="utf8", errors="replace").read()
    else: raise MercuryError("Say what to find, and in which file.", "find text cat in Notes.txt")
    n = 0
    for i, l in enumerate(src.splitlines(), 1):
        if pat.lower() in l.lower(): m.say(l if m.stdin_text is not None else f"{i}: {l}"); n += 1
    if not n: m.say("Not found.")
C("find text", "Finds text inside a file or in piped output.", _find_text, rank=50, group=G, example="show processes | find text firefox")
C("count words", "Counts words in a file or piped output.", lambda m, a: m.say(str(len(_read_input(m, a).split()))), rank=443, group=G, example="count words Notes.txt")
C("count lines", "Counts lines in a file or piped output.", lambda m, a: m.say(str(len(_read_input(m, a).splitlines()))), rank=444, group=G, example="show files | count lines")
def _first(m, a): 
    n = int(a or 10); [m.say(l) for l in (m.stdin_text or "").splitlines()[:n]]
def _last(m, a):
    n = int(a or 10); [m.say(l) for l in (m.stdin_text or "").splitlines()[-n:]]
C("first", "Keeps the first lines of piped output.", _first, rank=445, group=G, example="show processes | first 5"); C("last", "Keeps the last lines of piped output.", _last, rank=446, group=G, example="show processes | last 5")
C("sort lines", "Sorts piped output.", lambda m, a: [m.say(l) for l in sorted((m.stdin_text or "").splitlines())], rank=447, group=G, example="show files | sort lines")
def _compare(m, a):
    x, y = re.split(r"\s+(?:and|with|to)\s+", a, maxsplit=1) if re.search(r"\s(?:and|with|to)\s", a) else (PR.split_words(a) + ["", ""])[:2]
    m.sh(f"diff -u {q(_res(x))} {q(_res(y))}", check=False); m.say("They're identical." if m.last_exit == 0 else "They differ.")
C("compare", "Shows the differences between two files.", _compare, rank=448, group=G, example="compare Notes.txt and Ideas.txt")
C("save", "Files written by Mercury are saved right away. This confirms the open file.", lambda m, a: m.say(f"{m.current_file} is saved." if m.current_file else "No file is open."), rank=449, group=G)
def _saveas(m, a):
    if not m.current_file: raise MercuryError("No file is open.", "edit Notes.txt")
    d = _new(need_arg(a, "the new name", "save as Copy.txt")); shutil.copy2(m.current_file, d); m.current_file = d; m.say(f"Saved as {d}")
C("save as", "Saves the open file under another name.", _saveas, rank=450, group=G, changes="Adds a new file.", reversible="Delete it.", example="save as Copy.txt")
def _closef(m, a): m.say(f"Closed {m.current_file}." if m.current_file else "No file is open."); m.current_file = None
C("close file", "Closes the open file.", _closef, rank=451, group=G)
# ---------------------------------------------------------------- storage
G = "Storage"; _s = dict(group=G)
LSBLK = "lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT,MODEL"
R("show drives", "Lists your drives and how they're divided.", LSBLK, rank=16, aliases=("drives", "storage"), **_s); R("show disks", "Same as show drives.", LSBLK, rank=452, aliases=("lsblk",), **_s)
R("disk information", "Shows maker, model, serial and capacity.", "lsblk -d -o NAME,SIZE,MODEL,SERIAL,VENDOR,TRAN,ROTA,RM,WWN {a}", rank=453, **_s)
A("disk health", "Shows SMART health for a drive.", "smartctl -H -A /dev/{A}", "Nothing. It only reads.", "Nothing to undo.", "None.", need="a drive name, like sda", rank=454, example="limitless disk health sda", **_s)
def _disk_usage(m, a):
    seen = set()
    for l in open("/proc/mounts"):
        dev, mnt = l.split()[:2]; mnt = mnt.replace("\\040", " ")
        if not dev.startswith("/dev/") or dev in seen or mnt.startswith("/boot"): continue
        seen.add(dev); u = shutil.disk_usage(mnt)
        m.say(f"{'Main drive' if mnt == '/' else os.path.basename(mnt).capitalize()}: {human(u.free)} free of {human(u.total)} ({u.used * 100 // max(u.used + u.free, 1)}% used)")
    return 0
C("disk usage", "Shows how full each drive is.", _disk_usage, rank=17, aliases=("df",), tech="Reads the mounted drives and their free space.", **_s)
A("create partition", "Creates a partition on a drive.", "parted -s /dev/{A}", "The drive's partition table.", "Sometimes, if nothing has been written yet.", "A wrong value can make data unreachable.", need="a drive and parted arguments", example="limitless create partition sdb mkpart primary ext4 1MiB 10GiB", destructive=True, rank=455, **_s)
def _delpart(m, a):
    mt = re.fullmatch(r"([a-z0-9]+?)(p?)(\d+)", need_arg(a, "which partition", "delete partition sdb2"))
    if not mt: raise MercuryError("Name a partition like sdb2 or nvme0n1p3.")
    dev, num = mt.group(1), mt.group(3)
    _guard_system(f"/dev/{a}", m)
    if not m.confirm(f"Delete partition {a}? Everything on it becomes unreachable.", force=True): raise Cancelled()
    m.sh(f"parted -s /dev/{dev} rm {num}", root=True); m.say(f"Deleted {a}.")
C("delete partition", "Deletes a partition.", _delpart, group=G, priv="limitless", destructive=True, rank=456, changes="Removes the partition.", reversible="Usually no.", risk="All data on that partition.", example="limitless delete partition sdb2")
def _mounted_sources():
    out = {}
    for l in open("/proc/mounts"):
        d, mp = l.split()[:2]
        if d.startswith("/dev/"): out[os.path.realpath(d)] = mp
    return out
def _guard_system(dev, m):
    """Refuses to touch anything the running system is using, even in Godmode."""
    real = os.path.realpath(dev); ms = _mounted_sources(); base = re.sub(r"p?\d+$", "", real) if not re.search(r"nvme|mmcblk", real) else re.sub(r"p\d+$", "", real)
    for d, mp in ms.items():
        if d == real or d.startswith(base):
            if mp in ("/", "/boot", "/boot/efi", "/run/live/medium", "/usr"): raise MercuryError(f"{dev} holds {mp}, which the running system needs. It can't be changed from here.", "boot from the Mercury USB")
def _format(m, a):
    mt = re.match(r"^(\S+)(?:\s+(?:as\s+)?(ext4|xfs|btrfs|vfat|fat32|exfat|ntfs))?$", need_arg(a, "which partition", "format drive sdb1 as ext4"))
    if not mt: raise MercuryError("Say a partition and a type.", "format drive sdb1 as ext4")
    dev = "/dev/" + mt.group(1).removeprefix("/dev/"); fs = (mt.group(2) or "ext4").replace("fat32", "vfat"); _guard_system(dev, m)
    m.sh(f"lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT,MODEL {q(dev)}", check=False)
    tok = m.ask(f"Formatting erases {dev}. Type its name ({os.path.basename(dev)}) to continue: ").strip()
    if tok != os.path.basename(dev): raise Cancelled("That didn't match, so nothing was changed.")
    m.sh(f"mkfs.{fs} {'-F' if fs == 'ext4' else ''} {q(dev)}", root=True); m.say(f"{dev} is now {fs}.")
C("format drive", "Erases a partition and creates a new filesystem.", _format, group=G, priv="limitless", destructive=True, rank=457, changes="Erases the partition.", reversible="No.", risk="All data on it. Asks you to type the name even in Godmode.", example="limitless format drive sdb1 as ext4")
def _mount(m, a):
    a = need_arg(a, "which partition", "mount sdb1"); dev = a if a.startswith("/") else "/dev/" + a
    m.sh(f"udisksctl mount -b {q(dev)}" if shutil.which("udisksctl") else f"mount {q(dev)} /mnt", root=not shutil.which("udisksctl"))
C("mount", "Makes a partition available.", _mount, group=G, rank=458, changes="Attaches the partition.", reversible="Yes: unmount.", example="mount sdb1")
def _umount(m, a):
    a = need_arg(a, "which partition", "unmount sdb1"); dev = a if a.startswith("/") else "/dev/" + a; m.sh(f"udisksctl unmount -b {q(dev)}" if shutil.which("udisksctl") else f"umount {q(dev)}", root=not shutil.which("udisksctl"))
C("unmount", "Detaches a partition safely.", _umount, group=G, rank=459, changes="Detaches the partition.", reversible="Yes: mount.", example="unmount sdb1", aliases=("umount",))
A("check disk", "Checks a filesystem for errors without changing it.", "fsck -n /dev/{A}", "Nothing. It runs read-only.", "Nothing to undo.", "None, but results are unreliable while mounted.", need="a partition", rank=460, example="limitless check disk sdb1", **_s)
def _repair(m, a):
    a = need_arg(a, "which partition", "limitless repair disk sdb1"); dev = "/dev/" + a.removeprefix("/dev/")
    if os.path.realpath(dev) in _mounted_sources(): raise MercuryError(f"{dev} is in use. Unmount it first, or boot into recovery.", f"unmount {a}")
    m.sh(f"fsck -y {q(dev)}", root=True)
for n, r in (("repair disk", 461), ("repair filesystem", 462)):
    C(n, "Repairs filesystem errors.", _repair, group=G, priv="limitless", rank=r, changes="Fixes the filesystem's structure.", reversible="No.", risk="Damaged files may move to lost+found.", example=f"limitless {n} sdb1")
A("scan filesystem", "Scans a partition for errors, read-only.", "fsck -n /dev/{A}", "Nothing.", "Nothing to undo.", "None.", need="a partition", rank=463, example="limitless scan filesystem sdb1", **_s)
R("scan storage", "Rescans for drives and shows them.", "udevadm settle 2>/dev/null; " + LSBLK, rank=464, **_s)
U("eject", "Safely removes a drive.", "udisksctl power-off -b /dev/{A}", "Powers the drive down.", "Plug it in again.", "Close files on it first.", rank=465, example="eject sdc", **_s)
A("disk benchmark", "Measures how fast a drive reads.", "hdparm -t /dev/{A}", "Nothing. It only reads.", "Nothing to undo.", "None.", need="a drive", rank=466, example="limitless disk benchmark sda", **_s)
R("show partitions", "Lists partitions and their types.", "lsblk -o NAME,SIZE,FSTYPE,PARTTYPENAME,PARTLABEL,UUID,MOUNTPOINT", rank=467, **_s)
R("filesystem information", "Shows filesystem type and space by location.", "findmnt -D -t nosquashfs,notmpfs,nodevtmpfs,nooverlay", rank=468, **_s)
# ---------------------------------------------------------------- processes
G = "Processes and applications"
def _ps(m, a):
    import psutil
    rows = []
    for p in psutil.process_iter(["pid", "ppid", "name", "username", "memory_info", "num_threads", "nice", "status"]):
        i = p.info; rows.append((i["pid"], i["ppid"], (i["username"] or "?")[:10], (i["memory_info"].rss if i["memory_info"] else 0), i["num_threads"] or 0, i["nice"], i["status"], i["name"] or "?"))
    m.say(f"{'PID':>7} {'PARENT':>7} {'USER':<10} {'MEMORY':>10} {'THREADS':>7} {'NICE':>4} {'STATE':<9} NAME")
    for r in sorted(rows, key=lambda r: -r[3]): m.say(f"{r[0]:>7} {r[1]:>7} {r[2]:<10} {human(r[3]):>10} {r[4]:>7} {str(r[5]):>4} {r[6]:<9} {r[7]}")
C("show processes", "Lists what's running, with real IDs and memory.", _ps, group=G, rank=18, aliases=("ps", "processes", "what's running", "whats running"))
R("show applications", "Lists installed applications.", "(for f in /usr/share/applications/*.desktop /var/lib/flatpak/exports/share/applications/*.desktop ~/.local/share/applications/*.desktop; do [ -f \"$f\" ] && grep -q '^NoDisplay=true' \"$f\" || { [ -f \"$f\" ] && sed -n 's/^Name=//p' \"$f\" | head -1; }; done) | sort -u", group=G, rank=19, aliases=("show apps", "list apps"))
R("show running applications", "Lists open windows and their programs.", "wmctrl -lp 2>/dev/null | while read id desk pid host title; do printf '%-8s %-22s %s\\n' \"$pid\" \"$(ps -o comm= -p $pid)\" \"$title\"; done", group=G, rank=469)
def _start(m, a):
    a = need_arg(a, "what to start", "start firefox")
    if launch_app(m, a): return
    if shutil.which(a.split()[0]): m.detach(shlex.split(a)); m.say(f"Started {a}."); return
    raise NotFound(f"I can't find an app called {a}.", "show applications")
C("start", "Starts an application.", _start, group=G, rank=51, changes="Starts a program.", reversible="Close it.", example="start firefox")
def _proc_tier(m, verb, a):
    tier = T.PROC_TIERS[verb]; a = need_arg(a, "which process", f"{verb} firefox")
    m.priv.require(T.TIER_PRIV[tier])
    ps = T.find_processes(a)
    if not ps: raise NotFound(f"Nothing called \"{a}\" is running.", "show processes")
    if tier < 6 and len(ps) > 1:
        roots = [p for p in ps if p.ppid() not in {x.pid for x in ps}]
        if len(roots) > 1: raise Ambiguous(f"{len(roots)} processes match \"{a}\". Which one?", [f"{verb} {p.pid}   ({p.name()})" for p in roots])
        ps = roots
    sig = pro = den = 0; how = ""
    for p in ps:
        r = T.terminate_process(p.pid, tier, m.priv); sig += r.get("signalled", 0); pro += r.get("protected", 0); den += r.get("denied", 0); how = r.get("how", "")
    m.say(f"{verb.capitalize()}: {sig} process(es) reached." + (f" {pro} protected." if pro else "") + (f" {den} not yours to end." if den else "") + (f" ({how})" if how and how not in ("Hermes", "signals") else ""))
    if not sig and (pro or den): raise CommandFailed("Nothing was ended.")
def _all_processes(m, verb):
    import psutil
    me = {os.getpid()}; p = psutil.Process()
    me |= {x.pid for x in p.parents()}
    n = 0; tier = T.PROC_TIERS[verb]
    for pr in psutil.process_iter():
        if pr.pid in me or T.is_essential(pr): continue
        try: r = T.terminate_process(pr.pid, min(tier, 3), m.priv); n += r.get("signalled", 0)
        except MercuryError: pass
    m.say(f"Reached {n} process(es). Essential ones and this shell were left alone.")
_p = dict(group=G, destructive=True)
C("end", "Asks an app to close, so it can offer to save.", lambda m, a: _proc_tier(m, "end", a), rank=20, changes="Closes the app.", reversible="Start it again.", risk="Low.", example="end firefox", tech="Closes its windows, then SIGTERM through Hermes tier 1.", **_p)
C("close", "Closes an app, the same way as end.", lambda m, a: _proc_tier(m, "end", a), rank=39, changes="Closes the app.", reversible="Start it again.", risk="Low.", example="close firefox", **_p)
C("terminate", "Asks the operating system to stop a process.", lambda m, a: _proc_tier(m, "terminate", a), rank=52, changes="Stops the process.", reversible="Start it again.", risk="Unsaved work may be lost.", example="terminate firefox", tech="SIGCONT then SIGTERM.", **_p)
C("kill", "Forcefully stops a process immediately.", lambda m, a: _proc_tier(m, "kill", a), priv="limitless", rank=53, changes="Stops the process.", reversible="Start it again.", risk="Unsaved work is lost.", example="limitless kill firefox", tech="SIGKILL through Hermes tier 3.", **_p)
C("purge", "Forcefully stops a process and its child processes.", lambda m, a: _proc_tier(m, "purge", a), priv="limitless", rank=470, changes="Stops the process and its children.", reversible="Start it again.", risk="Unsaved work is lost.", example="limitless purge firefox", tech="Hermes tier 4.", **_p)
def _restart(m, a):
    a = need_arg(a, "what to restart", "restart firefox"); ps = T.find_processes(a)
    if not ps: raise NotFound(f"{a} isn't running.")
    cmd = ps[0].cmdline(); T.terminate_process(ps[0].pid, 2, m.priv); time.sleep(1); m.detach(cmd); m.say(f"Restarted {a}.")
C("restart", "Closes and reopens an app.", _restart, group=G, rank=54, changes="Restarts the app.", reversible="Nothing to undo.", risk="Unsaved work may be lost.", example="restart firefox")
def _sig(m, a, fn, word):
    for p in T.find_processes(need_arg(a, "which process", f"{word} firefox")): getattr(p, fn)(); m.say(f"{word.capitalize()}d {p.pid} ({p.name()}).")
C("pause", "Freezes a process without ending it.", lambda m, a: _sig(m, a, "suspend", "pause"), group=G, rank=471, changes="Freezes the process.", reversible="Yes: resume.", example="pause firefox")
C("resume", "Unfreezes a paused process.", lambda m, a: _sig(m, a, "resume", "resume"), group=G, rank=472, changes="Resumes the process.", reversible="Yes: pause.", example="resume firefox")
def _pinfo(m, a):
    for p in T.find_processes(need_arg(a, "which process", "process information firefox"))[:5]:
        with p.oneshot(): m.say(f"PID {p.pid}: {p.name()}\n  Parent: {p.ppid()}   User: {p.username()}   State: {p.status()}\n  Threads: {p.num_threads()}   Priority (nice): {p.nice()}\n  Memory: {human(p.memory_info().rss)}   Started: {datetime.datetime.fromtimestamp(p.create_time()):%c}\n  Command: {' '.join(p.cmdline())}")
C("process information", "Shows details about a process.", _pinfo, group=G, rank=473, example="process information firefox")
def _prio(m, a):
    mt = re.match(r"^(.+?)\s+(?:to\s+)?(-?\d+)$", a)
    if not mt:
        for p in T.find_processes(need_arg(a, "which process", "process priority firefox 5")): m.say(f"{p.pid} {p.name()}: nice {p.nice()}")
        return
    n = int(mt.group(2))
    for p in T.find_processes(mt.group(1)):
        if n < p.nice(): m.priv.require("limitless"); m.sh(f"renice {n} -p {p.pid}", root=True)
        else: p.nice(n); m.say(f"{p.pid} now has priority {n}.")
C("process priority", "Shows or changes a process's priority. Lower numbers run first.", _prio, group=G, rank=474, changes="How much CPU it gets.", reversible="Yes.", example="process priority firefox 5")
R("process tree", "Shows which process started which.", "pstree -p {a}", group=G, rank=475, aliases=("pstree",))
def _threads(m, a):
    for p in T.find_processes(need_arg(a, "which process", "show threads firefox"))[:3]:
        m.say(f"{p.pid} {p.name()}: {p.num_threads()} threads"); m.sh(f"ps -L -o tid,pcpu,comm -p {p.pid}", check=False)
C("show threads", "Lists a process's threads.", _threads, group=G, rank=476, example="show threads firefox")
# ---------------------------------------------------------------- cpu and memory
G = "CPU and memory"; _c = dict(group=G)
R("cpu information", "Shows your processor's details.", "lscpu", rank=55, **_c)
def _cpuuse(m, a):
    import psutil
    per = psutil.cpu_percent(interval=1, percpu=True); m.say(f"Overall: {sum(per)/len(per):.0f}%")
    for i, v in enumerate(per): m.say(f"  Core {i:<2} {'#' * int(v / 4):<25} {v:.0f}%")
    m.sh("ps -eo pcpu,pid,comm --sort=-pcpu | head -6", check=False)
C("cpu usage", "Shows CPU use for each core and the busiest programs.", _cpuuse, rank=56, **_c)
def _memuse(m, a):
    import psutil
    v = psutil.virtual_memory(); m.say(f"Using {human(v.total - v.available)} of {human(v.total)} ({v.percent:.0f}%).\nBiggest users:")
    rows = sorted(((p.info["memory_info"].rss, p.info["pid"], p.info["name"]) for p in psutil.process_iter(["pid", "name", "memory_info"]) if p.info["memory_info"]), reverse=True)[:10]
    for rss, pid, n in rows: m.say(f"  {human(rss):>10}  {n} (PID {pid})")
C("memory usage", "Shows RAM use and what's using it.", _memuse, rank=21, aliases=("ram usage",), example="what is using my RAM", **_c)
R("show memory", "Shows RAM and swap totals.", "free -h", rank=477, **_c)
def _memmap(m, a):
    if a:
        for p in T.find_processes(a)[:1]: m.sh(f"pmap -x {p.pid} | tail -30", check=False)
    else: m.sh("cat /proc/iomem | head -40; echo; grep -E 'MemTotal|HugePages_Total|Hugepagesize|Mapped|Slab' /proc/meminfo", check=False)
C("memory map", "Shows the memory map of the system or a process.", _memmap, rank=478, example="memory map firefox", **_c)
R("show cache", "Shows CPU and page cache sizes.", "lscpu -C 2>/dev/null; grep -E '^(Cached|Buffers|SwapCached)' /proc/meminfo", rank=479, **_c)
R("system temperature", "Shows hardware temperatures.", "sensors 2>/dev/null || cat /sys/class/thermal/thermal_zone*/temp", rank=480, **_c)
C("system performance", "Shows CPU, memory, disk and network now.", _status, rank=481, **_c); C("resource usage", "Shows overall resource use.", _status, rank=482, **_c)
C("system monitor", "Opens System Monitor.", lambda m, a: (launch_app(m, "system monitor") or m.tty(["htop"])), rank=483, **_c)
R("show uptime", "Shows how long the computer has been on.", "uptime -p", rank=484, **_c)
R("show interrupts", "Shows hardware interrupts per CPU.", "cat /proc/interrupts", rank=485, **_c); R("show loaded modules", "Lists kernel modules in use.", "lsmod", rank=486, **_c)
R("memory information", "Shows detailed kernel memory figures.", "cat /proc/meminfo", rank=487, **_c); R("swap information", "Shows swap space.", "swapon --show; free -h | grep -i swap", rank=488, **_c)
# ---------------------------------------------------------------- hardware and drivers
G = "Hardware and drivers"; _h = dict(group=G)
R("show hardware", "Lists hardware Mercury can see.", "lspci -nn | cut -c9-; lsusb 2>/dev/null", rank=57, **_h); C("hardware information", "Shows a hardware summary.", _sysinfo, rank=489, **_h)
C("device manager", "Opens Device Manager.", lambda m, a: launch_app(m, "device manager") or m.sh("lspci -k"), rank=490, **_h)
R("scan hardware", "Rescans for new hardware and lists it.", "udevadm settle 2>/dev/null; lspci -nn | cut -c9-; lsusb 2>/dev/null", rank=491, **_h); R("scan devices", "Same as scan hardware.", "udevadm settle 2>/dev/null; lspci -nn | cut -c9-; lsusb 2>/dev/null", rank=492, **_h)
R("show drivers", "Lists devices and the driver each one uses.", "lspci -k | grep -E '^[0-9a-f]|Kernel driver in use'", rank=58, **_h)
R("driver information", "Shows a driver's version, firmware and dependencies.", "/sbin/modinfo {a} | grep -E '^(filename|version|description|license|firmware|depends|vermagic)'", rank=493, example="driver information amdgpu", **_h)
A("install driver", "Loads a driver module, or installs a driver package.", "modprobe {a} 2>/dev/null || apt-get install -y {a}", "Loads kernel code or adds a package.", "Yes: remove driver.", "A bad driver can destabilize the system.", need="a driver name", rank=494, example="limitless install driver ath9k", **_h)
A("update driver", "Updates driver firmware and modules from the repositories.", "apt-get install -y --only-upgrade firmware-linux-free firmware-misc-nonfree firmware-amd-graphics firmware-realtek firmware-atheros firmware-iwlwifi; update-initramfs -u", "Updates firmware packages.", "Reinstall an older package.", "Low.", rank=495, **_h)
A("remove driver", "Unloads a driver module.", "modprobe -r {a}", "Unloads the driver until it's next loaded.", "Yes: install driver.", "Its device stops working. Removing a storage or display driver can freeze the system.", need="a driver name", destructive=True, rank=496, example="limitless remove driver ath9k", **_h)
def _devtoggle(m, a, on):
    a = need_arg(a, "a PCI address like 05:00.0, or a USB ID", "limitless disable device 05:00.0"); addr = a if a.count(":") == 2 else "0000:" + a; p = f"/sys/bus/pci/devices/{addr}"
    if not os.path.exists(p): raise NotFound(f"No PCI device at {a}.", "show hardware")
    if on: m.sh(f"echo 1 | tee /sys/bus/pci/rescan >/dev/null", root=True)
    else:
        link = p + "/driver"
        if not os.path.exists(link): m.say("It has no driver bound, so it's already inactive."); return
        drv = os.path.basename(os.readlink(link)); m.sh(f"echo {addr} | tee /sys/bus/pci/drivers/{drv}/unbind >/dev/null", root=True)
    m.say(f"{'Enabled' if on else 'Disabled'} {a}.")
C("enable device", "Turns a device back on.", lambda m, a: _devtoggle(m, a, True), group=G, priv="limitless", rank=497, changes="Rebinds its driver.", reversible="Yes: disable device.", example="limitless enable device 05:00.0")
C("disable device", "Turns a device off by detaching its driver.", lambda m, a: _devtoggle(m, a, False), group=G, priv="limitless", rank=498, changes="Detaches the driver until reboot.", reversible="Yes: enable device, or restart.", risk="Disabling a display or storage controller can freeze the system.", example="limitless disable device 05:00.0")
R("test hardware", "Runs quick checks on CPU, memory and storage.", "lscpu | grep -E 'Model name|^CPU\\(s\\)'; free -h | head -2; dmesg 2>/dev/null | grep -iE 'hardware error|mce:|I/O error' | tail -10 || true; echo Done.", rank=499, **_h)
R("hardware compatibility", "Lists devices with no working driver.", "lspci -k | awk '/^[0-9a-f]/{d=$0;f=0} /Kernel driver in use/{f=1} /^[0-9a-f]/{if(p&&!pf)print p; p=d} {pf=f} END{if(!pf)print p}'; echo; echo 'Missing firmware reported by Hermes:'; dmesg 2>/dev/null | grep -iE 'firmware.*(failed|missing|not found)|Direct firmware load' | tail -20 || true", rank=500, **_h)
R("firmware information", "Shows motherboard firmware and loaded device firmware.", "cat /sys/class/dmi/id/bios_vendor /sys/class/dmi/id/bios_version /sys/class/dmi/id/bios_date 2>/dev/null; [ -d /sys/firmware/efi ] && echo 'Boot mode: UEFI' || echo 'Boot mode: Legacy BIOS'; dmesg 2>/dev/null | grep -i 'loaded firmware' | tail -20 || true", rank=501, **_h)
# ---------------------------------------------------------------- networking
G = "Networking"; _n = dict(group=G)
R("network status", "Shows whether you're online and through what.", "nmcli general status; nmcli -f DEVICE,TYPE,STATE,CONNECTION device", rank=22, aliases=("internet status",), **_n)
R("show networks", "Lists nearby Wi-Fi networks.", "nmcli -f SSID,SIGNAL,SECURITY,IN-USE device wifi list --rescan yes", rank=23, aliases=("show wifi", "wifi list"), **_n)
def _connect(m, a):
    if not a:
        m.sh("nmcli -f SSID,SIGNAL,SECURITY device wifi list --rescan yes", check=False); a = m.ask("Which network? ").strip()
        if not a: raise Cancelled()
    pw = m.secret_fn("Password (leave empty if it has none): ") if m.secret_fn else __import__("getpass").getpass("Password (leave empty if it has none): ")
    m.sh(["nmcli", "device", "wifi", "connect", a] + (["password", pw] if pw else [])); m.say(f"Connected to {a}.")
C("connect to", "Connects to a Wi-Fi network.", _connect, group=G, rank=24, changes="Your network connection, and saves this network.", reversible="Yes: disconnect network, forget network.", example="connect to wifi", tech="NetworkManager: nmcli device wifi connect.")
A("disconnect network", "Disconnects from the current network.", "nmcli device disconnect \"$(nmcli -t -f DEVICE,STATE device | awk -F: '$2==\"connected\"{print $1;exit}')\"", "Your connection.", "Yes: connect again.", "You go offline.", priv="normal", rank=502, **_n)
for n, cmd, r in (("wifi on", "nmcli radio wifi on", 59), ("wifi off", "nmcli radio wifi off", 60)):
    U(n, f"Turns Wi-Fi {n.split()[1]}.", cmd, "The Wi-Fi radio.", "Yes.", "You may go offline." if "off" in n else "None.", rank=r, **_n)
R("wifi status", "Shows Wi-Fi state and current network.", "nmcli radio wifi; nmcli -t -f ACTIVE,SSID,SIGNAL device wifi | grep '^yes' || echo 'Not connected to Wi-Fi.'", rank=503, **_n)
for n, cmd, r in (("bluetooth on", "rfkill unblock bluetooth 2>/dev/null; bluetoothctl power on", 61), ("bluetooth off", "bluetoothctl power off", 62)):
    U(n, f"Turns Bluetooth {n.split()[1]}.", cmd, "The Bluetooth radio.", "Yes.", "Connected devices disconnect." if "off" in n else "None.", rank=r, **_n)
R("show connected devices", "Lists connected Bluetooth and USB devices.", "timeout 5 bluetoothctl devices Connected 2>/dev/null; lsusb 2>/dev/null", rank=504, **_n)
R("network information", "Shows full details for each connection.", "nmcli device show", rank=505, **_n)
def _testconn(m, a):
    ok = 0
    for label, cmd in (("Network link", "ip route | grep -q default"), ("DNS", "getent hosts deb.debian.org >/dev/null"), ("HTTPS and TLS", "curl -fsS -m 10 -o /dev/null https://deb.debian.org/")):
        r = subprocess.run(cmd, shell=True, capture_output=True); m.say(f"  {label}: {'working' if r.returncode == 0 else 'not working'}"); ok += r.returncode == 0
    m.say("You're online." if ok == 3 else "You aren't fully online. Try: network diagnostics")
C("test connection", "Checks your link, DNS and secure websites for real.", _testconn, group=G, rank=25, example="test connection")
R("trace connection", "Shows the route to a website.", "tracepath -m 20 {a}", rank=506, example="trace connection debian.org", **_n)
def _speed(m, a):
    m.say("Downloading a 25 MB test file from a public server..."); r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-m", "30", "-w", "%{speed_download}", "https://speed.cloudflare.com/__down?bytes=25000000"], capture_output=True, text=True)
    if r.returncode not in (0, 28) or not r.stdout: raise CommandFailed("The speed test couldn't reach its server.")
    m.say(f"Download speed: {float(r.stdout) * 8 / 1e6:.1f} Mbit/s")
C("network speed", "Measures download speed with a real download.", _speed, group=G, rank=507, changes="Uses about 25 MB of data.")
def _netdiag(m, a):
    m.sh("nmcli -f DEVICE,TYPE,STATE,CONNECTION device; ip route; resolvectl status 2>/dev/null | head -20 || cat /etc/resolv.conf; ping -c 2 -W 3 1.1.1.1", check=False); _testconn(m, "")
C("network diagnostics", "Checks each layer of your connection.", _netdiag, group=G, rank=508)
U("forget network", "Removes a saved network.", "nmcli connection delete {a}", "Deletes that saved network and password.", "Connect again with the password.", "Low.", rank=509, example="forget network HomeWifi", **_n)
R("show ip address", "Shows your IP addresses.", "ip -br addr", rank=63, aliases=("ip",), **_n)
R("show dns", "Shows your DNS servers.", "nmcli dev show | grep -i dns || cat /etc/resolv.conf", rank=510, **_n)
U("renew network", "Reconnects to refresh your network settings.", "nmcli networking off; sleep 1; nmcli networking on", "Briefly disconnects you.", "It reconnects by itself.", "Downloads may be interrupted.", rank=511, **_n)
C("network settings", "Opens network settings.", lambda m, a: launch_app(m, "network manager") or m.tty(["nmtui"]), rank=512, **_n)
# ---------------------------------------------------------------- users and security
G = "Users and security"; _u = dict(group=G)
R("show users", "Lists user accounts on this computer.", "getent passwd | awk -F: '$3>=1000 && $3<60000{print $1\"  (\"$5\")\"}'", rank=64, **_u)
def _mkuser(m, a):
    from . import accounts
    n = need_arg(a, "a name", "limitless create user sam"); pw = (m.secret_fn or getpass.getpass)(f"Password for {n}: "); accounts.create_local_user(n, pw, admin=False, runner=m.priv); m.say(f"Created {n}.")
C("create user", "Creates a local account.", _mkuser, group=G, priv="limitless", rank=65, changes="Adds an account and home folder.", reversible="Yes: delete user.", example="limitless create user sam")
def _rmuser(m, a):
    n = need_arg(a, "which user", "limitless delete user sam")
    if n == getpass.getuser(): raise MercuryError("You can't delete the account you're using.")
    keep = m.confirm(f"Keep {n}'s files? (No removes their home folder for good.)", force=True)
    m.sh(f"deluser {'--remove-home ' if not keep else ''}{q(n)}", root=True)
C("delete user", "Removes an account.", _rmuser, group=G, priv="limitless", destructive=True, rank=513, changes="Removes the account, and optionally its files.", reversible="No.", risk="Their files, if you choose to remove them.", example="limitless delete user sam")
A("edit user", "Changes an account's full name.", "chfn -f {A}", "The account's details.", "Yes.", "Low.", need="the new name, then the user", rank=514, example='limitless edit user "Sam Lee" sam', **_u)
U("switch user", "Goes to the lock screen, where someone else can sign in.", "dm-tool switch-to-greeter", "Which account is on screen.", "Sign back in.", "None. Your apps keep running.", rank=515, **_u)
A("lock account", "Stops an account from signing in.", "usermod -L {a}", "Locks that account.", "Yes: unlock account.", "They can't sign in.", need="a user", rank=516, example="limitless lock account sam", **_u); A("unlock account", "Lets a locked account sign in again.", "usermod -U {a}", "Unlocks that account.", "Yes.", "None.", need="a user", rank=517, example="limitless unlock account sam", **_u)
def _chpw(m, a):
    m.tty(["passwd"] if not a else ["sudo", "passwd", a])
C("change password", "Changes your password.", _chpw, group=G, rank=66, changes="Your sign-in password.", reversible="Change it again.", tech="Passwords are stored only as salted hashes by PAM and shadow; never in plain text.")
C("reset password", "Resets another account's password.", lambda m, a: m.tty(["sudo", "passwd", need_arg(a, "which user", "limitless reset password sam")]), group=G, priv="limitless", rank=518, changes="That account's password.", reversible="Change it again.", example="limitless reset password sam")
R("account information", "Shows account details and groups.", "id {a}; chage -l \"${USER}\" 2>/dev/null | head -3", rank=67, **_u)
R("user permissions", "Shows what groups give you access to.", "id -nG {a}; groups", rank=519, **_u)
def _perms(m, a):
    if a: m.sh(f"stat -c '%A  owner: %U  group: %G  %n' {q(_res(a))}")
    else: m.say(f"Privilege level: {m.priv.effective()}"); m.sh("id", check=False)
for n, r in (("permissions", 520), ("show permissions", 521)):
    C(n, "Shows your privilege level, or a file's access rights.", _perms, group=G, rank=r, example=f"{n} Notes.txt")
def _chperm(m, a):
    mt = re.match(r"^(\S+)\s+(?:on\s+)?(.+)$", need_arg(a, "new permissions and a file", "change permissions 640 Notes.txt"))
    if not mt: raise MercuryError("Say the permissions and the file.", "change permissions 640 Notes.txt")
    m.sh(["chmod", mt.group(1), _res(mt.group(2))], root=m.priv.effective() != "normal"); m.say("Done.")
C("change permissions", "Changes who can use a file.", _chperm, group=G, rank=522, changes="The file's access rights.", reversible="Yes, if you remember the old value.", example="change permissions 640 Notes.txt")
def _grant(m, a, add):
    mt = re.match(r"^(\S+)\s+(?:to|from)\s+(\S+)$", need_arg(a, "a group and a user", "limitless grant permission audio to sam"))
    if not mt: raise MercuryError("Say which permission and who.", "limitless grant permission audio to sam")
    g, u = mt.groups(); g = "sudo" if g.lower() in ("admin", "administrator", "limitless") else g
    m.sh(["gpasswd", "-a" if add else "-d", u, g], root=True)
C("grant permission", "Gives a user a permission group.", lambda m, a: _grant(m, a, True), group=G, priv="limitless", rank=523, changes="The user's groups.", reversible="Yes: revoke permission.", risk="admin gives full control.", example="limitless grant permission admin to sam")
C("revoke permission", "Removes a user's permission group.", lambda m, a: _grant(m, a, False), group=G, priv="limitless", rank=524, changes="The user's groups.", reversible="Yes: grant permission.", example="limitless revoke permission audio from sam")
def _secstat(m, a):
    m.say(f"Privilege: {m.priv.effective()}")
    if hermes.available(): m.say(f"Hermes privilege: {hermes.privilege()}")
    m.sh("(ufw status 2>/dev/null | head -2) ; [ -d /sys/firmware/efi ] && (mokutil --sb-state 2>/dev/null || echo 'Secure Boot: state unknown'); [ -e /dev/tpm0 ] && echo 'TPM: present' || echo 'TPM: not found'", check=False)
    from . import keys
    m.say(f"Keystore: {'set up' if keys.KeyStore().exists() else 'not set up yet'}")
C("security status", "Shows firewall, Secure Boot, TPM and key status.", _secstat, group=G, rank=68)
A("security scan", "Checks for risky settings and accounts.", "echo 'Accounts with empty passwords:'; awk -F: '$2==\"\"{print $1}' /etc/shadow; echo 'World-writable system files:'; find /etc /usr/bin /usr/sbin -xdev -perm -0002 -not -type l 2>/dev/null | head -20; echo 'Listening services:'; ss -tlnp | tail -n +2", "Nothing. It only reads.", "Nothing to undo.", "None.", rank=525, **_u)
A("audit log", "Shows privileged activity and Hermes events.", "cat /proc/hermes/log 2>/dev/null | tail -40; journalctl -t sudo -n 30 --no-pager", "Nothing. It only reads.", "Nothing to undo.", "None.", rank=526, **_u)
C("lock system", "Locks the screen.", lambda m, a: m.sh("dm-tool lock || loginctl lock-session"), group=G, rank=69, changes="Locks your session.", reversible="Sign in.", aliases=("lock",))
R("unlock system", "Explains how to unlock: sign in on the lock screen.", "echo 'Unlocking happens on the lock screen, with your password.'", rank=527, **_u)
def _k(fn, **kw):
    def run(m, a):
        from . import keys
        return getattr(keys, fn)(m, a)
    return run
_kd = dict(group=G)
C("show keys", "Lists your keys, without ever showing private material.", _k("cmd_show"), rank=70, **_kd)
C("key information", "Shows one key's type, algorithm, dates and state.", _k("cmd_info"), rank=528, example="key information device-1", **_kd)
C("generate key", "Creates a new authentication, encryption, device or application key.", _k("cmd_generate"), rank=71, changes="Adds a key to your encrypted keystore.", reversible="Revoke it.", example="generate key application MyApp", tech="Ed25519 or X25519 from the kernel's CSPRNG, encrypted at rest with AES-256-GCM under a key derived with Argon2id.", **_kd)
C("rotate key", "Replaces a key and marks the old one superseded.", _k("cmd_rotate"), rank=529, changes="Adds a new key version.", reversible="The old key stays readable but retired.", example="rotate key auth-1", **_kd)
C("revoke key", "Marks a key as revoked for good.", _k("cmd_revoke"), rank=530, changes="The key can't be used again.", reversible="No.", risk="Anything that needs it stops working.", destructive=True, example="revoke key app-1", **_kd)
C("backup keys", "Writes an encrypted backup of your keystore.", _k("cmd_backup"), rank=531, changes="Creates an encrypted file.", reversible="Delete the file.", risk="Keep the recovery phrase separate from the backup.", example="backup keys to Keys.mrk", **_kd)
C("restore keys", "Restores keys from an encrypted backup.", _k("cmd_restore"), rank=532, changes="Replaces the local keystore.", reversible="Restore another backup.", example="restore keys from Keys.mrk", **_kd)
# ---------------------------------------------------------------- services and packages
G = "Services and packages"; _v = dict(group=G)
R("show services", "Lists background services and their state.", "systemctl list-units --type=service --no-pager --no-legend", rank=72, **_v)
def _svc(name, verb, what, rev):
    A(name, what, f"systemctl {verb} {{a}}", f"Service state ({verb}).", rev, "Stopping a system service can affect other features.", need="a service", example=f"limitless {name} bluetooth", **_v)
_svc("start service", "start", "Starts a service.", "Yes: stop service."); _svc("stop service", "stop", "Stops a service.", "Yes: start service."); _svc("restart service", "restart", "Restarts a service.", "Nothing to undo."); _svc("enable service", "enable", "Starts a service at every boot.", "Yes: disable service."); _svc("disable service", "disable", "Stops a service starting at boot.", "Yes: enable service.")
R("service status", "Shows one service's state.", "systemctl status --no-pager {a}", rank=533, example="service status bluetooth", **_v)
R("service logs", "Shows a service's log.", "journalctl -u {a} -n 60 --no-pager", rank=534, example="service logs bluetooth", **_v)
R("service dependencies", "Shows what a service depends on.", "systemctl list-dependencies --no-pager {a}", rank=535, example="service dependencies bluetooth", **_v)
R("show background tasks", "Lists timers and background jobs.", "systemctl list-timers --no-pager; systemctl --user list-units --type=service --no-pager --no-legend 2>/dev/null | head -20", rank=536, **_v)
def _mpm(fn):
    def run(m, a):
        from . import mpm
        return getattr(mpm, fn)(m, a)
    return run
_pk = dict(group=G)
C("install application", "Installs an app from a name or a file: .mrc .deb .flatpak .flatpakref .flatpakrepo .AppImage .rpm .exe .msi .tar.gz .zip.", _mpm("install"), rank=26, aliases=("install app", "add app"), changes="Adds the application.", reversible="Yes: uninstall application.", risk="Only install software you trust.", example="install Firefox", **_pk)
C("uninstall application", "Removes an app.", _mpm("uninstall"), rank=73, changes="Removes the application.", reversible="Install it again.", example="uninstall Firefox", destructive=True, **_pk)
C("update application", "Updates one app.", _mpm("update_one"), rank=537, changes="Upgrades it.", reversible="Usually no.", example="update application firefox", **_pk)
C("update all applications", "Updates every app.", _mpm("update_all"), rank=74, changes="Upgrades your apps.", reversible="Usually no.", **_pk)
C("show available updates", "Lists updates waiting to install.", _mpm("list_updates"), rank=75, **_pk)
C("package information", "Shows details about an app or package.", _mpm("info"), rank=538, example="package information firefox-esr", **_pk)
C("verify application", "Checks an installed package's files.", _mpm("verify"), rank=539, example="verify application firefox-esr", **_pk)
C("repair application", "Reinstalls a package to fix damaged files.", _mpm("repair"), priv="limitless", rank=540, changes="Reinstalls package files.", reversible="Nothing to undo.", example="limitless repair application firefox-esr", **_pk)
C("application store", "Opens the Application Store.", lambda m, a: launch_app(m, "application store"), rank=76, **_pk)
C("install package", "Installs a package file or repository package.", _mpm("install"), rank=541, changes="Adds the package.", reversible="Yes: remove package.", example="install package steam_latest.deb", **_pk)
C("remove package", "Removes a package.", _mpm("uninstall"), rank=542, changes="Removes the package.", reversible="Install it again.", destructive=True, example="remove package hello", **_pk)
C("update package", "Upgrades a package.", _mpm("update_one"), rank=543, changes="Upgrades it.", reversible="Usually no.", example="update package hello", **_pk)
A("resolve dependencies", "Fixes broken or missing package dependencies.", "apt-get -y --fix-broken install", "Installs or removes packages to make the set consistent.", "Usually no.", "Could remove conflicting packages. apt lists them.", rank=544, **_v)
R("show repositories", "Lists software sources.", "grep -rhE '^(deb|URIs|Suites)' /etc/apt/sources.list /etc/apt/sources.list.d/ 2>/dev/null; flatpak remotes 2>/dev/null", rank=545, **_v)
C("add repository", "Adds a Flatpak or APT source.", _mpm("add_repo"), priv="limitless", rank=546, changes="Adds a software source.", reversible="Yes: remove repository.", risk="Only add sources you trust.", example="add repository https://dl.flathub.org/repo/flathub.flatpakrepo", **_pk)
C("remove repository", "Removes a software source.", _mpm("remove_repo"), priv="limitless", rank=547, changes="Removes a software source.", reversible="Yes: add repository.", example="remove repository flathub", **_pk)
# ---------------------------------------------------------------- boot and recovery
G = "Boot and recovery"; _b = dict(group=G)
def _rec(fn):
    def run(m, a):
        from . import recovery
        return getattr(recovery, fn)(m, a)
    return run
C("show boot entries", "Lists Merloader's boot options and firmware entries.", _rec("show_entries"), rank=77, **_b); C("boot information", "Shows how this boot was started.", _rec("boot_info"), rank=548, **_b)
C("set default boot", "Chooses which Merloader option boots by default.", _rec("set_default"), priv="limitless", rank=549, changes="Merloader's configuration.", reversible="Yes.", example="limitless set default boot text only", **_b)
C("boot into recovery", "Restarts into Recovery.", _rec("boot_recovery"), priv="limitless", rank=78, changes="Restarts the computer.", reversible="Restart again.", risk="Save your work first.", **_b)
C("boot into safe mode", "Restarts into Safe boot.", _rec("boot_safe"), priv="limitless", rank=550, changes="Restarts the computer.", reversible="Restart again.", risk="Save your work first.", **_b)
C("repair bootloader", "Reinstalls Merloader on this system's own EFI partition.", _rec("repair_boot"), priv="limitless", rank=551, changes="Files in Mercury's EFI folder.", reversible="Reinstall again.", risk="Low. Other systems' EFI files aren't touched.", **_b)
C("repair system", "Checks packages and reinstalls damaged ones.", _rec("repair_system"), priv="limitless", rank=552, changes="Reinstalls damaged packages.", reversible="Nothing to undo.", **_b)
C("create restore point", "Saves system settings and the installed package list.", _rec("create_point"), priv="limitless", rank=79, changes="Adds a restore point.", reversible="Delete it.", example='limitless create restore point before update', **_b)
for n, r in (("system restore", 553), ("restore system", 554)):
    C(n, "Puts system settings and packages back to a restore point.", _rec("restore_point"), priv="limitless", rank=r, changes="System settings and packages. Personal files aren't touched.", reversible="Make a restore point first.", risk="Apps installed since then may be removed.", destructive=True, example=f"limitless {n} latest", **_b)
C("verify boot configuration", "Checks Merloader, Hermes and the boot files are intact.", _rec("verify_boot"), rank=555, **_b)
C("maintenance status", "Shows updates, disk space and failed services.", _rec("maintenance"), rank=556, **_b)
C("clean temporary files", "Removes temporary files and old caches.", _rec("clean"), rank=80, changes="Removes caches and temporary files.", reversible="No, but they're safe to lose.", **_b)
C("check updates", "Checks for system updates.", _mpm("list_updates"), rank=81, **_b)
C("update system", "Installs every update: the signed Mercury update, system packages and apps. Asks for your password.", _mpm("update_system"), rank=82, aliases=("system update", "update mercury system", "update everything", "update my computer", "install updates", "software update"), changes="Upgrades the system. Hermes stays pinned.", reversible="A restore point is made first.", risk="Needs internet. Don't turn off the computer.", **_b)
C("create backup", "Backs up a folder to another location.", _rec("backup"), rank=83, changes="Writes a copy at the destination.", reversible="Delete the backup.", example="create backup Documents to /media/usb/Backups", **_b)
C("restore backup", "Restores files from a backup.", _rec("restore_backup"), rank=557, changes="Copies files back. Newer files are kept in a safety folder.", reversible="Yes, from the safety folder.", example="restore backup /media/usb/Backups/Documents-2026 to Documents", **_b)
C("verify backup", "Checks a backup against its checksums.", _rec("verify_backup"), rank=558, example="verify backup /media/usb/Backups/Documents-2026", **_b)
# ---------------------------------------------------------------- power
G = "Power"; _w = dict(group=G)
def _shutdown(m, a):
    t = a.strip() or "now"
    if not m.confirm(f"Shut down {t}? Unsaved work will be lost."): raise Cancelled()
    m.sh(f"systemctl poweroff" if t == "now" else f"shutdown -h {q(t)}", root=t != "now")
C("shutdown", "Turns the computer off.", _shutdown, rank=27, aliases=("power off", "shut down"), changes="Turns the computer off.", reversible="Press the power button.", risk="Unsaved work.", example="shutdown", **_w)
def _reboot(m, a):
    if not m.confirm("Restart now? Unsaved work will be lost."): raise Cancelled()
    m.sh("systemctl reboot")
C("restart computer", "Restarts the computer.", _reboot, rank=28, aliases=("reboot",), changes="Restarts the computer.", reversible="Nothing to undo.", risk="Unsaved work.", **_w)
U("sleep", "Puts the computer to sleep.", "systemctl suspend", "Suspends to RAM.", "Press a key or the power button.", "Needs power to keep your session.", rank=84, aliases=("suspend",), **_w)
U("hibernate", "Saves your session to disk and powers off.", "systemctl hibernate", "Writes memory to swap and powers off.", "Press the power button.", "Needs swap as large as your RAM.", rank=559, **_w)
A("cancel shutdown", "Cancels a scheduled shutdown.", "shutdown -c", "Removes the schedule.", "Schedule another.", "None.", rank=560, **_w)
R("show power status", "Shows battery and power profile.", "upower -i $(upower -e | grep -m1 BAT) 2>/dev/null || echo 'No battery: running on mains power.'; powerprofilesctl get 2>/dev/null", rank=561, **_w)
R("battery status", "Shows battery charge.", "upower -i $(upower -e | grep -m1 BAT) 2>/dev/null | grep -E 'state|percentage|time to' || echo 'This computer has no battery.'", rank=562, **_w)
C("power settings", "Opens power settings.", lambda m, a: launch_app(m, "power manager"), rank=563, **_w)
# ---------------------------------------------------------------- display and audio
G = "Display and audio"; _d = dict(group=G)
C("display settings", "Opens display settings.", lambda m, a: launch_app(m, "settings"), rank=564, **_d)
R("show monitors", "Lists monitors and resolutions.", "xrandr --query", rank=85, **_d)
U("change resolution", "Changes the screen resolution.", "xrandr --output \"$(xrandr | awk '/ connected primary/{print $1;exit} / connected/{print $1;exit}')\" --mode {a}", "Your screen resolution until next login.", "Run it again with the old value.", "A bad mode may need a restart.", rank=565, example="change resolution 1920x1080", **_d)
U("brightness", "Sets screen brightness.", "brightnessctl set {A}% 2>/dev/null || xrandr --output \"$(xrandr | awk '/ connected/{print $1;exit}')\" --brightness $(python3 -c 'print({A}/100)')", "Screen brightness.", "Yes.", "None.", rank=566, example="brightness 60", **_d)
C("audio settings", "Opens sound settings.", lambda m, a: launch_app(m, "settings"), rank=567, **_d)
U("volume", "Sets the volume from 0 to 100.", "wpctl set-volume @DEFAULT_AUDIO_SINK@ {A}% 2>/dev/null || pactl set-sink-volume @DEFAULT_SINK@ {A}%", "The output volume.", "Yes.", "None.", rank=29, example="volume 40", **_d)
U("mute", "Mutes the sound.", "wpctl set-mute @DEFAULT_AUDIO_SINK@ 1 2>/dev/null || pactl set-sink-mute @DEFAULT_SINK@ 1", "Sound on or off.", "Yes: unmute.", "None.", rank=86, **_d); U("unmute", "Turns the sound back on.", "wpctl set-mute @DEFAULT_AUDIO_SINK@ 0 2>/dev/null || pactl set-sink-mute @DEFAULT_SINK@ 0", "Sound on or off.", "Yes: mute.", "None.", rank=87, **_d)
R("show audio devices", "Lists speakers and microphones.", "wpctl status 2>/dev/null | sed -n '/Audio/,/Video/p' || pactl list short sinks", rank=568, **_d)
R("show input devices", "Lists keyboards, mice and other input devices.", "xinput list 2>/dev/null || grep -E '^N:' /proc/bus/input/devices", rank=569, **_d)
C("keyboard settings", "Opens keyboard settings.", lambda m, a: launch_app(m, "settings"), rank=570, **_d); C("mouse settings", "Opens mouse settings.", lambda m, a: launch_app(m, "settings"), rank=571, **_d)
# ---------------------------------------------------------------- development
G = "Development"; _e = dict(group=G)
def _runf(m, a):
    from . import lang
    p = _res(need_arg(a, "what to run", "run hello.mer"))
    if p.endswith(".mbc"): lang.run_compiled(m, p)
    elif p.endswith(".mer"): lang.run_file(m, p)
    elif p.endswith(".mrc"):
        from . import mpm; mpm.run_mrc(m, p)
    elif os.access(p, os.X_OK): m.sh([p])
    else: raise MercuryError(f"{os.path.basename(p)} isn't something Mercury can run.", "make it a .mer script")
C("run", "Runs a Mercury script or a program.", _runf, rank=88, changes="Whatever the script does.", example="run hello.mer", **_e)
def _compile(m, a):
    from . import lang
    p = _res(need_arg(a, "which script", "compile hello.mer")); m.say(f"Compiled to {lang.compile_file(p)}")
C("compile", "Checks a Mercury script and writes its compiled form.", _compile, rank=89, changes="Adds a .mbc file.", reversible="Delete it.", example="compile hello.mer", **_e)
def _mkproj(m, a):
    d = _new(need_arg(a, "a project name", "create project Hello")); os.makedirs(d); n = os.path.basename(d)
    open(os.path.join(d, "main.mer"), "w").write(f'print "Hello from {n}"\n')
    json.dump(dict(id=f"local.{n.lower()}", name=n, version="1.0.0", entry="main.mer", permissions=[], dependencies=[]), open(os.path.join(d, "manifest.json"), "w"), indent=2)
    m.say(f"Created project at {d}. Type: build project {d}")
C("create project", "Creates a new Mercury app project.", _mkproj, rank=572, changes="Adds a project folder.", reversible="Delete it.", example="create project Hello", **_e)
C("build project", "Builds a project into a signed .mrc app.", _mpm("build_mrc"), rank=573, changes="Adds a .mrc file.", reversible="Delete it.", example="build project Hello", **_e)
def _debug(m, a):
    from . import lang
    p = _res(need_arg(a, "which script", "debug hello.mer")); t = lang.parse_source(open(p).read())
    m.say(f"{len(t)} top-level statements parse correctly.")
    for s in t: m.say(f"  line {s[1]}: {s[0]}")
C("debug", "Checks a script's structure.", _debug, rank=574, example="debug hello.mer", **_e)
def _showvars(m, a):
    for k, v in sorted(m.vars.items()): m.say(f"  {k} = {v}")
    if not m.vars: m.say("No variables are set.")
C("show variables", "Lists Mercury variables.", _showvars, rank=575, **_e)
R("show environment", "Lists environment variables.", "env | sort", rank=576, aliases=("env",), **_e)
C("run diagnostics", "Same as diagnose system.", _diagnose, rank=577, **_e)
C("open developer tools", "Opens cCommander for development.", lambda m, a: launch_app(m, "ccommander"), rank=578, **_e)
R("mercury documentation", "Shows where Mercury's documentation lives.", "ls /usr/share/doc/mercury/ 2>/dev/null; echo 'Mercury guides are in /usr/share/doc/mercury. Commands explain themselves: tldr <command>.'", rank=579, **_e)
# ---------------------------------------------------------------- Hermes (kernel-facing, Herminical)
G = "Hermes kernel"; _k2 = dict(group=G)
R("hermes version", "Shows Hermes's version.", "cat /proc/hermes/version", rank=90, **_k2); R("hermes interface", "Lists the Mercury System Interface with live call counts.", "cat /proc/hermes/interface", rank=91, aliases=("system calls", "show system calls"), **_k2)
R("hermes stats", "Shows Hermes's live task and memory figures.", "cat /proc/hermes/stats", rank=580, **_k2); R("hermes protected", "Lists processes marked essential.", "cat /proc/hermes/protected", rank=581, **_k2)
A("hermes log", "Shows the Hermes event log.", "cat /proc/hermes/log", "Nothing. It only reads.", "Nothing to undo.", "None.", rank=582, **_k2)
A("protect process", "Marks a process essential, so no tier can end it.", f"{sys.executable} -m mercury.priv_helper protect {{A}} on", "Hermes's protected list.", "Yes: unprotect process.", "Low.", need="a process ID", rank=583, example="limitless protect process 1234", **_k2)
A("unprotect process", "Removes the essential mark.", f"{sys.executable} -m mercury.priv_helper protect {{A}} off", "Hermes's protected list.", "Yes: protect process.", "Low.", need="a process ID", rank=584, example="limitless unprotect process 1234", **_k2)
A("kernel logs", "Shows kernel messages.", "dmesg --color=never | tail -80", "Nothing. It only reads.", "Nothing to undo.", "None.", rank=92, aliases=("dmesg",), **_k2)
R("kernel modules", "Lists loaded kernel modules.", "lsmod", rank=585, **_k2)
A("load module", "Loads a kernel module.", "modprobe {a}", "Loads kernel code.", "Yes: unload module.", "A bad module can destabilize the system.", need="a module", rank=586, example="limitless load module ath9k", **_k2)
A("unload module", "Unloads a kernel module.", "modprobe -r {a}", "Unloads kernel code.", "Yes: load module.", "Its device stops working.", need="a module", destructive=True, rank=587, example="limitless unload module ath9k", **_k2)
R("kernel configuration", "Shows the Hermes build configuration.", "cat /boot/config-$(uname -r) | grep -E '^CONFIG_{A}' || cat /boot/config-$(uname -r) | grep -E '^CONFIG_HERMES|^CONFIG_DRM_PANIC'", rank=588, example="kernel configuration DRM", **_k2)
R("show scheduling", "Shows each CPU's scheduler state and a process's policy.", "cat /proc/loadavg; chrt -m | head -8; ps -eo pid,cls,pri,ni,psr,comm --sort=-pri | head -15", rank=589, **_k2)
A("set scheduling", "Changes a process's scheduling policy.", "chrt {A}", "How the process is scheduled.", "Yes.", "Real-time policies can starve other programs.", need="a policy and process", rank=590, example="limitless set scheduling -f -p 10 1234", **_k2)
R("memory allocation", "Shows how the kernel is using memory.", "grep -E 'MemTotal|MemFree|Slab|PageTables|VmallocUsed|Committed_AS|AnonPages' /proc/meminfo; head -6 /proc/buddyinfo", rank=591, **_k2)
R("show ipc", "Lists message queues, shared memory and semaphores.", "ipcs", rank=592, **_k2); R("shared memory", "Lists shared memory.", "ipcs -m; df -h /dev/shm", rank=593, **_k2)
R("device interfaces", "Lists device nodes by class.", "ls /sys/class; echo; ls -l /dev/disk/by-id 2>/dev/null | head -20", rank=594, **_k2)
A("system tracing", "Traces a program's system calls.", "strace -f -c {A}", "Nothing lasting.", "Nothing to undo.", "Slows the traced program.", need="a program", rank=595, example="limitless system tracing ls", **_k2)
A("driver debugging", "Shows kernel messages about a driver.", "dmesg --color=never | grep -i {a} | tail -50", "Nothing. It only reads.", "Nothing to undo.", "None.", need="a driver", rank=596, example="limitless driver debugging amdgpu", **_k2)
R("environment variables", "Lists environment variables.", "env | sort", rank=597, **_k2)
A("filesystem integrity", "Checks installed system files against package checksums.", "dpkg --verify 2>/dev/null | head -60; echo 'Lines above are changed files; config files often change on purpose.'", "Nothing. It only reads.", "Nothing to undo.", "None.", rank=598, **_k2)
# ---------------------------------------------------------------- displays
G = "Displays"
def _set_display(m, a):
    mt = re.match(r"^(\d+)\s+(?:to\s+)?(\d+(?:\.\d+)?)\s*(fps|hz|p|k)?$", a.strip().lower())
    if not mt: raise MercuryError("Say which display and what to set, like: set display 2 to 165 fps, or set display 1 to 1440p.", "set display 1 to 144 fps")
    if not m.is_gui(): raise MercuryError("Display settings need the desktop (there's no graphical session here).")
    from trident import displays as D
    n, val, unit = int(mt.group(1)), float(mt.group(2)), mt.group(3) or "fps"
    mons = D.query()
    if not 1 <= n <= len(mons): raise MercuryError(f"There's no display {n}. This computer has {len(mons)}.", "show displays")
    o = mons[n - 1]
    if unit in ("p", "k"):
        want = {2: 1440, 4: 2160, 8: 4320, 5: 2880}.get(int(val), int(val)) if unit == "k" else int(val)
        cw, ch = map(int, (o["mode"] or o["preferred"] or "16x9").split("x")); shape = max(cw, ch) / min(cw, ch)
        fits = [k for k in o["modes"] if min(map(int, k.split("x"))) == want]   # same shape as now first (1080p means 1920x1080 on a 16:9 screen, not 2560x1080)
        k = min(fits, key=lambda k: abs(max(map(int, k.split("x"))) / want - shape)) if fits else None
        if not k: raise MercuryError(f"Display {n} doesn't offer {mt.group(2)}{unit}. It offers: " + ", ".join(D.friendly(*map(int, k.split('x'))).split('  ')[0] for k in sorted({min(map(int, k.split('x'))): k for k in o['modes']}.values(), key=lambda k: min(map(int, k.split('x'))))))
        o["mode"], o["rate"] = k, None; errs = D.apply(mons)
        if not errs: D.save(mons)
    else:
        top = max(o["modes"].get(o["mode"] or o["preferred"], [60]))
        if val > top and not m.confirm(f"Display {n} reports {top:.0f} Hz at most. Run it at {val:.0f} Hz? If the screen goes black, it changes back when you reboot or unplug it."): raise Cancelled()
        try: errs = D.set_rate(n, val)
        except RuntimeError as e: errs = [str(e)]
    if errs: raise CommandFailed("That didn't work: " + errs[0])
    m.say(f"Display {n} is now at {mt.group(2)}{'p' if unit == 'p' else unit if unit == 'k' else ' Hz'}.")
C("set display", "Sets a display's refresh rate or resolution, even past what Settings offers.", _set_display, rank=520, aliases=("set monitor", "set screen"), example="set display 2 to 165 fps", changes="Changes the display's mode and remembers it.", reversible="Yes: set it back, or use Settings > Display.", risk="Rates beyond what the monitor reports may show a black screen until you change it back.", group=G)
def _show_displays(m, a):
    if not m.is_gui(): raise MercuryError("There's no graphical session here.")
    from trident import displays as D
    for i, o in enumerate(D.query(), 1):
        w, h = map(int, (o["mode"] or o["preferred"] or "0x0").split("x"))
        m.say(f"Display {i}: {o['name']}{'  (main)' if o['primary'] else ''}  {D.friendly(w, h)}  {o['rate'] or '?'} Hz  {D.ROT_NAME[o['rotation']]}  at {o['x']},{o['y']}")
C("show displays", "Lists the monitors with their resolution, refresh rate, orientation and position.", _show_displays, rank=519, aliases=("show monitors", "list displays", "show my displays", "show my screens"), group=G)

def _apps_menu(m, a):
    from . import tui
    if a.strip() and tui.run(a.strip()): return 0
    tui.run(); return 0
C("apps", "Opens the text-only app menu: Files, Text editor, Task Manager, Settings, App Store, Calculator, Clock and Weather.", _apps_menu, rank=12, aliases=("app menu", "menu", "open apps"), example="apps", group="Help and information")
def _force_wsod(m, a):
    if not m.confirm("This crashes the computer on purpose to show the WSOD, then restarts it after the countdown. Anything unsaved is lost. Do it?", force=True): raise Cancelled()
    m.say("Showing the WSOD now.")
    m.sh("sync; echo c > /proc/sysrq-trigger", root=True, check=False)
C("force wsod", "Crashes the computer on purpose to show Hermes's white screen (WSOD), which then restarts it.", _force_wsod, priv="limitless", rank=590, aliases=("wsod", "force a wsod", "show wsod", "trigger wsod"), changes="Restarts the computer through a real kernel crash.", reversible="The computer restarts by itself after the countdown.", risk="Unsaved work is lost.", example="force wsod", group="Hermes kernel")

from . import commands_more  # noqa: E402,F401  (registers the tool, conversion, clock and app commands)
