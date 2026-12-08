"""Local accounts and the Cinnabar client.

Local accounts are ordinary system users, with passwords hashed by PAM's own tooling. Mercury never stores one.

Cinnabar has no public backend yet, so no endpoint is hard-coded and none is guessed. Set the URLs in
/etc/mercury/cinnabar.conf once a server exists (contract in docs/CINNABAR.md). Until then, login fails with a
clear message. Success is reported only for an HTTP 2xx that carries a session token, so a fake success is impossible."""
import configparser, json, os, re, shutil, subprocess, urllib.error, urllib.request
from .errors import MercuryError
SIGNUP_URL = "https://cinnabar-mw.github.io/signup"
CONF = "/etc/mercury/cinnabar.conf"
USER_GROUPS = ["audio", "video", "plugdev", "netdev", "bluetooth", "scanner", "lpadmin", "render", "input", "tss"]
NAME_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
def username_from(full):
    u = re.sub(r"[^a-z0-9_-]", "", full.strip().lower().replace(" ", ""))
    if not u or not re.match(r"[a-z_]", u): u = "user" + u
    return u[:32]
def create_local_user(name, password, admin=False, full_name="", runner=None):
    """Creates a real account. Raises with the actual tool error on failure."""
    if not NAME_RE.match(name): raise MercuryError("Usernames use lowercase letters, numbers, - and _, and start with a letter.")
    if not password: raise MercuryError("Please choose a password.")
    if "\n" in password or "\r" in password: raise MercuryError("A password can't contain a line break.")   # chpasswd reads one account per line
    def sudo(argv, **kw):
        from .privilege import elevate; argv = elevate(argv)
        return subprocess.run(argv, capture_output=True, text=True, **kw)
    r = sudo(["useradd", "-m", "-s", "/bin/bash", "-c", full_name or name, name])
    if r.returncode: raise MercuryError(f"The account couldn't be created: {r.stderr.strip()}")
    existing = set(subprocess.run(["getent", "group"], capture_output=True, text=True).stdout.split("\n"))
    names = {l.split(":")[0] for l in existing if l}
    groups = [g for g in USER_GROUPS + (["sudo"] if admin else []) if g in names]
    if groups: sudo(["usermod", "-aG", ",".join(groups), name])
    r = sudo(["chpasswd"], input=f"{name}:{password}\n")
    if r.returncode:
        sudo(["userdel", "-r", name]); raise MercuryError(f"The password couldn't be set: {r.stderr.strip()}")
    return name
class CinnabarUnavailable(MercuryError):
    def __init__(self, why): super().__init__(f"Cinnabar sign-in isn't available: {why} You can still use a local account.", None, "M520")
class Cinnabar:
    def __init__(self, conf=CONF):
        c = configparser.ConfigParser(); c.read(conf)
        s = c["cinnabar"] if "cinnabar" in c else {}
        self.login_url = (s.get("login_url") or "").strip(); self.device_url = (s.get("device_url") or "").strip()
        self.recovery_url = (s.get("recovery_url") or "").strip(); self.logout_url = (s.get("logout_url") or "").strip()
    def configured(self): return bool(self.login_url)
    def _post(self, url, body, token=None):
        req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "Mercury/1 Trident"})
        if token: req.add_header("Authorization", "Bearer " + token)
        if not url.lower().startswith("https://"): raise CinnabarUnavailable("the configured server isn't using HTTPS.")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try: return e.code, json.loads(e.read() or b"{}")
            except ValueError: return e.code, {}
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise CinnabarUnavailable(f"the server couldn't be reached ({getattr(e, 'reason', e)}).")
    def login(self, cinnabar_id, password):
        if not self.configured(): raise CinnabarUnavailable("this copy of Mercury has no Cinnabar server configured yet.")
        code, d = self._post(self.login_url, dict(id=cinnabar_id, password=password))
        if code == 401 or code == 403: raise MercuryError("That Cinnabar ID or password is wrong.", None, "M521")
        if not (200 <= code < 300) or not d.get("token"): raise CinnabarUnavailable(f"the server answered with status {code} and no session.")
        return d
    def register_device(self, token, device_public_key_b64, device_name):
        """Sends only a public key. Private keys are never transmitted."""
        if not self.device_url: return None
        code, d = self._post(self.device_url, dict(device=device_name, public_key=device_public_key_b64), token)
        return d if 200 <= code < 300 else None
    def logout(self, token):
        if self.logout_url: self._post(self.logout_url, {}, token)
def save_session(d, path=None):
    path = path or os.path.expanduser("~/.config/mercury/cinnabar-session.json"); os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: json.dump({k: d[k] for k in d if k in ("token", "id", "name", "expires")}, f)
