"""Normal, Limitless and Godmode. Elevation is real: sudo authenticates the user through PAM, and on Hermes the
kernel itself records Godmode. Limitless persistent lasts 15 minutes, with a countdown in the final minute."""
import os, shutil, subprocess, sys, threading, time
from .errors import NeedsPrivilege, MercuryError
from . import hermes
PERSIST_SECONDS = 15 * 60
HELPER = [sys.executable, "-m", "mercury.priv_helper"]
DESKTOP = bool(os.environ.get("MERCURY_DESKTOP") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")))   # set by the herminical MCP tool: no terminal, a person at the desktop
def elevate(argv, keep_env=False):
    """argv run as root: as is when already root, through polkit's desktop prompt when there's no terminal, else sudo."""
    if os.geteuid() == 0: return list(argv)
    if DESKTOP and not sys.stdin.isatty(): return ["pkexec", "--disable-internal-agent", *argv]
    return ["sudo", "-n", *(["--preserve-env=PYTHONPATH"] if keep_env else []), "--", *argv]
class Privilege:
    def __init__(self, out=print, runner=None):
        self.level = "normal"; self.persist_until = 0.0; self.one_shot = False; self.out = out; self._warned = -1
        self._stop = threading.Event(); self._thread = None; self.is_root = os.geteuid() == 0
    def effective(self):
        if self.level == "god": return "god"
        if self.one_shot or self.is_root or self.persist_until > time.time(): return "limitless"
        return "normal"
    def _authenticate(self):
        if self.is_root or (DESKTOP and not sys.stdin.isatty()): return   # pkexec asks on the desktop for each step
        if not shutil.which("sudo"): raise NeedsPrivilege("This system has no way to elevate privileges.", None)
        if subprocess.run(["sudo", "-n", "-v"], capture_output=True).returncode == 0: return
        if not sys.stdin.isatty():
            raise NeedsPrivilege("Administrator authentication needs a terminal.", "run this in Terminal or hCommander")
        if subprocess.run(["sudo", "-v", "-p", "Password for %p: "]).returncode != 0:
            raise NeedsPrivilege("Authentication failed, or this account isn't an administrator.", "ask an administrator to run: grant permission admin to your account")
    def begin_one_shot(self): self._authenticate(); self.one_shot = True
    def end_one_shot(self): self.one_shot = False
    def start_persistent(self):
        self._authenticate(); self.persist_until = time.time() + PERSIST_SECONDS; self._warned = -1; self._spawn()
    def stop_persistent(self):
        self.persist_until = 0.0
        if not self.is_root and self.level != "god": subprocess.run(["sudo", "-k"], capture_output=True)
    def enter_god(self):
        self._authenticate()
        self.level = "god"
        r = self.root_run([*HELPER, "god-enter", str(os.getpid())])
        self.kernel_god = r.returncode == 0
        self._spawn()
    def exit_god(self):
        if self.level != "god": return
        self.level = "normal"; self.persist_until = 0.0
        subprocess.run(self._sudo([*HELPER, "god-exit", str(os.getpid())]), capture_output=True)
        if not self.is_root: subprocess.run(["sudo", "-k"], capture_output=True)
    def countdown(self):
        """Seconds left in persistent mode when inside the final minute, else None."""
        if self.level == "god" or not self.persist_until: return None
        left = int(self.persist_until - time.time())
        return left if 0 <= left <= 60 else None
    def _spawn(self):
        if self._thread and self._thread.is_alive(): return
        self._thread = threading.Thread(target=self._keepalive, daemon=True); self._thread.start()
    def _keepalive(self):
        last_refresh = 0.0
        while not self._stop.wait(1.0):
            now = time.time()
            if self.level != "god" and self.persist_until:
                left = int(self.persist_until - now)
                if left <= 0:
                    self.stop_persistent(); self.out("\nLimitless has ended. You're back to normal privileges."); continue
                if left <= 60 and (left % 10 == 0 or left <= 5) and left != self._warned:
                    self._warned = left; self.out(f"\nLimitless ends in {left} second{'s' if left != 1 else ''}.")
            elif self.level != "god": return
            if now - last_refresh > 60 and not self.is_root:
                subprocess.run(["sudo", "-n", "-v"], capture_output=True); last_refresh = now
    def _sudo(self, argv):
        return elevate(argv, keep_env=True)
    def root_run(self, argv, **kw):
        kw.setdefault("capture_output", True); kw.setdefault("text", True)
        return subprocess.run(self._sudo(argv), **kw)
    def require(self, needed):
        have = self.effective()
        order = {"normal": 0, "limitless": 1, "god": 2}
        if order[have] >= order[needed]: return
        if needed == "god": raise NeedsPrivilege("Only Godmode can do that.", "godmode")
        raise NeedsPrivilege("That needs administrator privileges.", "limitless <your command>")
