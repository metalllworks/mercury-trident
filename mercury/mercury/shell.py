"""The Mercury prompt, used by hCommander (--herminical), cCommander, Text-Only mode, and on its own."""
import argparse, atexit, os, sys
from .engine import Mercury
from .registry import REG, ALIAS
TIER_BANNER = {"terminal": "Herminical: say what you want in plain English, like: show my storage. Administrator commands open in cCommander, Godmode in hCommander.",
               "ccommander": "cCommander: everyday and administrator commands (limitless). Godmode and Hermes commands open in hCommander.",
               "hcommander": "hCommander: everything, including Godmode and Hermes kernel commands. You're talking directly to Hermes."}
TERMINAL_BANNER = "Mercury Herminical, the language of Hermes. Say what you want in plain English, like: show my storage. Type help for more."
BANNER = {"herminical": "Mercury Herminical: you're talking directly to Hermes. Say what you want in plain English, like: show my storage. Type help for more.", "development": "Mercury. Type help, or just say what you want, like: show my storage"}
def prompt(m):
    lvl = m.priv.effective(); name = {"normal": "mercury", "limitless": "limitless", "god": "godmode"}[lvl]
    cd = m.priv.countdown(); cwd = "Home" + os.getcwd()[len(m.home):] if os.getcwd().startswith(m.home) else os.getcwd()
    return f"{'[' + str(cd) + 's] ' if cd is not None else ''}{name} {cwd}> "
def completer_for(m):
    def complete(text, state):
        import readline
        line = readline.get_line_buffer().lstrip().lower(); begin = readline.get_begidx()
        names = sorted(set(REG) | set(ALIAS)); opts = []
        for n in names:
            if n.startswith(line): opts.append(n[len(line) - len(text):] if begin else n)
        if not opts:
            import glob
            opts = [p + ("/" if os.path.isdir(p) else "") for p in glob.glob(os.path.expanduser(text) + "*")]
        return opts[state] if state < len(opts) else None
    return complete
def repl(m):
    try:
        import readline
        hist = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "mercury/history"); os.makedirs(os.path.dirname(hist), exist_ok=True)
        try: readline.read_history_file(hist)
        except OSError: pass
        atexit.register(lambda: readline.write_history_file(hist)); readline.set_completer(completer_for(m)); readline.set_completer_delims(" \t\n"); readline.parse_and_bind("tab: complete")
    except ImportError: pass
    m.say(TIER_BANNER[m.tier] if getattr(m, "tier", None) else TERMINAL_BANNER if getattr(m, "terminal", False) else BANNER.get(m.dialect, BANNER["development"]))
    buf = []
    while True:
        try: line = input(prompt(m) if not buf else "... ")
        except EOFError: m.say(""); break
        except KeyboardInterrupt: m.say(""); buf = []; continue
        s = line.strip()
        if not buf and s.lower() in ("exit", "quit", "leave"): break
        from . import lang
        if buf or _opens_block(s):
            buf.append(line)
            if _balanced(buf):
                src = "\n".join(buf); buf = []
                try: lang.run_source(m, src)
                except Exception as e: m.say(getattr(e, "render", lambda: str(e))())
            continue
        m.run_line(line)
    m.priv.exit_god()
def _opens_block(s):
    import re
    return bool(re.match(r"^(if\s.+\sthen|while\s.+\sdo|for\s+each\s.+\sdo|repeat\s.+\stimes|function\s+\w+\s*\(.*\))$", s, re.I))
def _balanced(lines):
    d = 0
    for l in lines:
        s = l.strip()
        if _opens_block(s): d += 1
        elif s.lower() == "end": d -= 1
    return d <= 0
def main(argv=None):
    ap = argparse.ArgumentParser(prog="mercury", description="Mercury: the command language of Mercury 1 Trident")
    ap.add_argument("-c", dest="cmd", help="run one line and exit"); ap.add_argument("--herminical", action="store_true", help="the kernel-facing dialect (hCommander)")
    ap.add_argument("--terminal", action="store_true", help="a plain terminal using the Herminical language (Terminal, cCommander): no direct line to Hermes")
    ap.add_argument("--tier", choices=("terminal", "ccommander", "hcommander"), help="which commander this is: each runs more powerful commands")
    ap.add_argument("--run", help="run a script"); ap.add_argument("words", nargs="*", help="a command, or a script file")
    a = ap.parse_args(argv)
    m = Mercury("herminical" if a.herminical else "development"); m.terminal = a.terminal; m.tier = a.tier
    from .engine import DESKTOP, desktop_ask
    if DESKTOP and not sys.stdin.isatty(): m.input_fn = desktop_ask; m.secret_fn = lambda p: desktop_ask(p, True)
    if a.run:
        from . import lang
        try: lang.run_compiled(m, a.run) if a.run.endswith(".mbc") else lang.run_file(m, a.run)
        except Exception as e: print(getattr(e, "render", lambda: str(e))(), file=sys.stderr); return 1
        return 0
    if a.words and a.words[0] == "run-app" and len(a.words) == 2:
        from . import mpm
        return mpm.run_app_id(m, a.words[1])
    line = a.cmd or (" ".join(a.words) if a.words else None)
    if line is not None: return m.run_line(line)
    repl(m); return 0
if __name__ == "__main__": sys.exit(main() or 0)
