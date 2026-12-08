"""Runs commands: chaining, pipes, variables, privilege prefixes, Godmode feedback and the extreme-command stop."""
import glob, os, re, shlex, shutil, subprocess, sys, time
from .errors import MercuryError, Ambiguous, Cancelled, CommandFailed, NeedsPrivilege
from .privilege import Privilege, DESKTOP
from .registry import REG, ALIAS
from . import parser as P
GOD_START = "On it, my lord"; GOD_DONE = "It has been done, my lord"; ALREADY = "You are already without limits, my lord"
CONFIRM_PHRASE = "I am sure, my lord"
ELEVATE = {"limitless", "admin"}; GOD = {"godmode", "godlike"}; MORTAL = {"mortal", "mortality"}
EVERYTHING = re.compile(r"^(everything|all|all files|all folders|all data|all processes|every process|every file|\*|/|the whole (?:system|computer|drive)|whole (?:system|computer|drive)|entire (?:system|computer|drive))(\s+include important)?$", re.I)
EXTREME_VERBS = {"delete", "erase", "destroy", "obliterate", "annihilate", "eviscerate", "kill", "purge", "terminate", "end", "format drive"}

def split_top(line, seps):
    """Splits on separators outside quotes."""
    parts, cur, q, i = [], "", None, 0
    while i < len(line):
        c = line[i]
        if q:
            cur += c
            if c == q: q = None
            i += 1; continue
        if c in "\"'" and (i == 0 or line[i-1].isspace() or line[i-1] in "=(|;"): q = c; cur += c; i += 1; continue
        for s in seps:
            if line[i:i+len(s)].lower() == s:
                parts.append((cur, s)); cur = ""; i += len(s); break
        else:
            cur += c; i += 1
    parts.append((cur, None))
    return parts

def _plain_english(line):
    """A sentence, not a typo'd command: two or more words of letters, or a question."""
    w = re.findall(r"[A-Za-z']+", line)
    return line.rstrip().endswith("?") or (len(w) >= 2 and len(w) >= len(line.split()) - 1)
def desktop_ask(prompt, secret=False):
    """A question for the person at the desktop (trident.ask); closing it counts as no answer."""
    print(f"{prompt.rstrip()} [asked on the desktop]", flush=True)
    r = subprocess.run([sys.executable, "-m", "trident.ask", *(["--password"] if secret else []), prompt.strip()], stdout=subprocess.PIPE, text=True)
    if r.returncode: raise EOFError
    return r.stdout.rstrip("\n")
def desktop_terminal(argv):
    """An interactive program in a Herminical window on the desktop; returns its exit code once the window closes."""
    import tempfile
    fd, f = tempfile.mkstemp(prefix="herminical-"); os.close(fd)
    try:
        subprocess.call([sys.executable, "-m", "trident.apps.terminal", "--exec", "sh", "-c", '"$@"; echo $? > "$0"', f, *argv])
        return int(open(f).read().strip() or 1)
    except ValueError: return 1
    finally: os.unlink(f)
class Mercury:
    def __init__(self, dialect="development", out=None, ask=None, secret=None):
        self.dialect = dialect; self._sink = out or (lambda s: print(s, flush=True))
        self.priv = Privilege(out=self._sink)
        self.input_fn = ask or input; self.secret_fn = secret
        self.vars = {}; self.history = []; self.capture = None; self.stdin_text = None
        self.current_file = None; self.buffer = None; self.undo_stack = []; self.redo_stack = []; self.prev_dirs = []
        self.last_exit = 0; self.last_output = ""; self.pending = None; self.funcs = {}
        self.env = os.environ
        self.tier = None   # None: no limit. "terminal" < "ccommander" < "hcommander": each app can run more powerful commands
        from . import commands  # registers everything
        self.home = os.path.expanduser("~")
    # ---- output ----
    def say(self, text=""):
        text = str(text)
        if self.capture is not None: self.capture.append(text)
        else: self._sink(text)
    @property
    def god(self): return self.priv.level == "god"
    def ask(self, prompt):
        try: return self.input_fn(prompt)
        except EOFError: return ""
    def confirm(self, question, force=False):
        """Yes/no for risky steps. Godmode doesn't ask unless force is set."""
        if self.god and not force and not DESKTOP: return True   # a question the desktop asks is always asked
        a = self.ask(f"{question} (yes/no) ").strip().lower()
        return a in ("y", "yes")
    # ---- running programs ----
    def sh(self, cmd, root=False, check=True, quiet=False, env=None, input_text=None):
        """Runs a real program and streams its output through Mercury, so pipes and capture work."""
        argv = ["bash", "-c", cmd] if isinstance(cmd, str) else list(cmd)
        tool = argv[2].split()[0] if isinstance(cmd, str) and argv[2].split() else argv[0]
        if root: from .privilege import elevate; argv = elevate(argv)
        cwd = os.getcwd() if os.access(os.getcwd(), os.X_OK) else self.home
        try:
            p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL, text=True, errors="replace", cwd=cwd, env=env)
        except FileNotFoundError:
            raise CommandFailed(f"{argv[0]} isn't installed.")
        if input_text is not None:
            p.stdin.write(input_text); p.stdin.close()
        lines = []
        for line in p.stdout:
            line = line.rstrip("\n"); lines.append(line)
            if not quiet: self.say(line)
        rc = p.wait(); self.last_exit = rc
        if rc == 127: raise CommandFailed(f"A tool this command needs isn't installed ({tool}).")
        if check and rc != 0: raise CommandFailed(f"That didn't work (exit code {rc}).", "\n".join(lines[-3:]) if quiet else None)
        return "\n".join(lines)
    def tty(self, argv, root=False):
        """Runs an interactive program on the terminal, for things like editors and apt prompts."""
        argv = list(argv)
        if root and os.geteuid() != 0: argv = ["sudo", *argv]
        if DESKTOP and not sys.stdin.isatty(): return desktop_terminal(argv)
        return subprocess.call(argv)
    def detach(self, argv):
        subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
    def is_gui(self): return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    # ---- line handling ----
    def expand(self, text):
        def rep(m):
            k = m.group(1) or m.group(2)
            if k in self.vars: return str(self.vars[k])
            return os.environ.get(k, m.group(0))
        return re.sub(r"\$\{(\w+)\}|\$(\w+)", rep, text)
    def run_line(self, line, record=True):
        """Runs one line. Returns 0 on success. Errors print in plain language and never raise."""
        line = line.strip()
        if not line or line.startswith("#"): return 0
        if record: self.history.append(line)
        from . import lang
        try:
            if re.match(r"(?i)^(nt|darwin)\s*:", line):
                from . import foreign
                cmd, msg = foreign.translate(line)
                if msg: self.say(msg)
                if not cmd: self.last_exit = 1; return 1
                self.sh(cmd, check=False); return self.last_exit
            if re.match(r"(?i)^linux\s*:", line): return self.run_one(line)   # the whole rest is bash's: its ; && and | are not Mercury's
            if lang.is_statement(line):
                lang.run_source(self, line); return 0
            return self.run_chain(line)
        except MercuryError as e:
            self.say(e.render()); self.last_exit = 1; return 1
        except KeyboardInterrupt:
            self.say("Stopped."); self.last_exit = 130; return 130
        except OSError as e:
            self.say(f"That didn't work: {e.strerror or e}"); self.last_exit = 1; return 1
    def run_chain(self, line):
        rc = 0; parts = split_top(line, ["&&", ";", " then "])
        for cmd, sep in parts:
            if not cmd.strip(): continue
            rc = self.run_pipeline(cmd.strip())
            if sep == "&&" and rc != 0: break
        return rc
    def run_pipeline(self, line):
        stages = [s for s, _ in split_top(line, ["|"]) if s.strip()]
        if len(stages) == 1: return self.run_one(stages[0].strip())
        text = None; rc = 0
        for i, st in enumerate(stages):
            self.stdin_text = text
            if i == len(stages) - 1: rc = self.run_one(st.strip()); break
            text, rc = self.capture_of(st.strip(), input_text=text)
            if rc: break
        self.stdin_text = None
        return rc
    def capture_of(self, line, input_text=None):
        saved = self.capture; self.capture = []; self.stdin_text = input_text
        try:
            try: rc = self.run_one(line)
            except MercuryError as e: self.capture.append(e.render()); rc = 1
            return "\n".join(self.capture), rc
        finally: self.capture = saved
    def run_linux(self, cmd):
        """`linux: <command>` hands one line to bash on the real terminal, so editors, sudo prompts and pipes work.
        `linux` on its own opens a bash session; exit returns to Mercury."""
        cmd = cmd.strip()
        if not cmd:
            self.say("Opening a Linux shell. Type exit to come back to Mercury.")
            return self.tty(["bash", "-i"])
        mcd = re.match(r"^cd(?:\s+(.*))?$", cmd)
        if mcd and not re.search(r"[;&|]", cmd):
            d = os.path.expanduser((mcd.group(1) or "~").strip().strip("'\""))
            try: os.chdir(d); return 0
            except OSError as e: raise CommandFailed(f"Can't go to {d}: {e.strerror}.")
        if self.capture is not None or self.stdin_text is not None or not sys.stdout.isatty():
            out = self.sh(cmd, check=False, input_text=self.stdin_text); return self.last_exit
        argv = ["bash", "-c", cmd]
        if re.match(r"^\s*(sudo|su|pkexec|doas)\b", cmd): self.tier_allows("limitless", "Administrator commands")
        if self.priv.effective() != "normal" and os.geteuid() != 0: argv = ["sudo", "--", *argv]
        rc = subprocess.call(argv); self.last_exit = rc; return rc
    RM = re.compile(r"(^|[;&|(`\s])(sudo\s+(-\S+\s+)*)?(/usr)?(/bin/)?rm(\s|$)")
    RM_ROOT = re.compile(r"(--no-preserve-root|(^|\s)/\*?(\s|$))")
    def rm_allowed(self, line):
        """rm deletes for good, so it only works in cCommander; erasing the whole system (rm -rf /) only in hCommander, after typing ERASE EVERYTHING.
        Everywhere else, 'delete' moves things to the Recycle Bin."""
        if not self.RM.search(line) or self.tier is None: return True   # scripts and the system itself still use rm
        whole = bool(self.RM_ROOT.search(line.split("rm", 1)[1]))
        if whole and self.tier != "hcommander":
            raise MercuryError("Erasing the whole system only works in hCommander.", "open hCommander", "M406")
        if not whole and self.tier == "terminal":
            raise MercuryError("rm deletes for good, so it only works in cCommander. Here, delete moves things to the Recycle Bin instead.", "delete <file>", "M406")
        if whole and self.ask("This erases EVERYTHING on this computer, including Mercury itself. It can't be undone. Type ERASE EVERYTHING to go ahead: ").strip() != "ERASE EVERYTHING":
            raise MercuryError("Cancelled. Nothing was erased.", None, "M406")
        return True
    def run_one(self, line):
        line = self.expand(line); strict = self.god; self.rm_allowed(line)
        ml = re.match(r"^\s*linux\s*:(.*)$", line, re.I | re.S)
        if ml: return self.run_linux(ml.group(1))
        if line.strip().lower() == "linux": return self.run_linux("")
        words = P.split_words(line); first = words[0].lower() if words else ""; nf = P.normal(first) if not strict else first
        rest = line.strip()[len(words[0]):].strip() if words and line.strip().startswith(words[0]) else " ".join(words[1:])
        # privilege words
        if nf in MORTAL and not rest: return self.leave_god()
        if nf in ELEVATE:
            self.tier_allows("limitless", "Administrator commands")
            if self.god: self.say(ALREADY); return 0
            if rest.lower() in ("persistent", ""):
                if not rest:
                    self.say("Limitless elevates one command. Type: limitless <command>, or limitless persistent for 15 minutes."); return 0
                self.priv.start_persistent(); self.say("Limitless is on for 15 minutes. Mercury warns you in the last minute."); return 0
            self.priv.begin_one_shot()
            try: return self.run_one(rest)
            finally: self.priv.end_one_shot()
        if nf in GOD:
            self.tier_allows("god", "Godmode")
            if not rest:
                if self.god: self.say(ALREADY); return 0
                self.priv.enter_god(); self.say("Godmode is on, my lord. Spelling correction is off. Type mortal to leave."); return 0
            return self.god_once(rest)
        return self.dispatch(line)
    TIERS = {"terminal": 0, "ccommander": 1, "hcommander": 2}
    def tier_allows(self, needed, what):
        """Terminal runs everyday commands, cCommander adds administrator commands, hCommander adds Godmode and Hermes."""
        if self.tier is None: return
        need = {"normal": 0, "limitless": 1, "god": 2}[needed]
        if need <= self.TIERS[self.tier]: return
        where = "cCommander" if need == 1 else "hCommander"
        raise MercuryError(f"{what} need{'s' if not what.endswith('commands') else ''} {where}. {'Terminal' if self.tier == 'terminal' else 'cCommander'} runs {'everyday commands only' if self.tier == 'terminal' else 'everyday and administrator commands, not Godmode'}.", f"open {where}", "M405")
    def god_once(self, rest):
        """`godlike <command>`: one command at Godmode level, then straight back."""
        was = self.god
        if not was: self.priv.enter_god()
        try: return self.dispatch(rest)
        finally:
            if not was: self.priv.exit_god()
    def leave_god(self):
        if not self.god: self.say("You're already mortal."); return 0
        self.priv.exit_god(); self.say("You are mortal again."); return 0
    def dispatch(self, line):
        m = P.parse(line, strict=self.god)
        if m is None:
            if self.god:
                raise MercuryError(f"\"{line}\" isn't an exact command, my lord. Godmode doesn't guess.", "all help", "M302")
            w0 = line.split()[0] if line.split() else ""
            if w0 and shutil.which(w0):
                raise MercuryError(f"\"{w0}\" is a Linux command. Mercury runs those when you put linux: in front.", f"linux: {line}", "M202")
            s = P.suggestions(line)
            if _plain_english(line) and glob.glob("/usr/lib/mercury/llama/**/llama-server", recursive=True):   # not a command: Mercury Assistant answers it
                self.say("Asking Mercury Assistant (offline, on this computer)…")
                self.last_exit = subprocess.run([sys.executable, "-m", "trident.apps.assistant", "--ask", line]).returncode; return self.last_exit
            raise MercuryError(f"I don't know how to do \"{line}\" yet.", s[0] if s else "help", "M201")
        if m.note: self.say(m.note)
        c = m.cmd
        self.tier_allows(c.priv, f"\"{c.name}\"")
        if c.group == "Hermes kernel": self.tier_allows("god", "Hermes kernel commands")
        self.check_extreme(c, m.args)
        self.priv.require(c.priv)
        if self.god: self.say(GOD_START)
        try:
            r = c.run(self, m.args) if c.run else self.say(c.what)
        except MercuryError as e:
            if self.god: self.say(f"It could not be done, my lord: {e.message}" + (f" ({e.detail})" if e.detail else "")); self.last_exit = 1; return 1
            raise
        if self.god: self.say(GOD_DONE)
        self.last_exit = r if isinstance(r, int) else 0
        return self.last_exit
    # ---- the extreme stop ----
    def check_extreme(self, c, args):
        from .tiers import is_everything
        if not c.destructive or not (EVERYTHING.match(args.strip()) or is_everything(args)): return
        self.extreme_confirm(c.name, args.strip(), rounds=5)
    def extreme_confirm(self, verb, scope, extra="", rounds=1, body=None):
        """Godmode has no effect here. Only the exact phrase, typed separately each round, proceeds."""
        from .commands import extreme_text
        from .tiers import is_live
        R, B, X = ("\033[1;97;41m", "\033[1;91m", "\033[0m") if sys.stdout.isatty() else ("", "", "")
        bar = "!" * 64
        self.say(f"{R}{bar}{X}"); self.say(f"{R}  WARNING: THIS TARGETS {scope.upper()[:40]:<40}  {X}"); self.say(f"{R}{bar}{X}")
        self.say(B + (body or extreme_text(verb, scope)) + extra + X)
        if is_live() and not body: self.say("You're on the Mercury USB (live session): only the live session in memory can be affected. Drives inside this computer are not touched.")
        self.say(f"Exact target: {scope}. Command: {verb}.")
        if not sys.stdin.isatty() and self.input_fn is input:
            raise Cancelled("This needs a person at the keyboard, so nothing was changed.")
        for i in range(1, rounds + 1):
            self.say(f"Confirmation {i} of {rounds}. Type exactly: {CONFIRM_PHRASE}" if rounds > 1 else f"Type exactly: {CONFIRM_PHRASE}")
            ans = self.ask("Are you sure, my lord? ")
            if ans.strip() != CONFIRM_PHRASE:
                raise Cancelled(f"That wasn't the exact confirmation ({i} of {rounds}), so nothing was changed.")
