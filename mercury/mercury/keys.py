"""Mercury's key system. Audited primitives only (pyca/cryptography over OpenSSL, argon2-cffi over libargon2).

   password --Argon2id--> KEK --AES-256-GCM--> 256-bit master secret (from the kernel CSPRNG)
   recovery phrase --Argon2id--> second wrap of the same master secret, so recovery doesn't weaken it
   master --HKDF(key id)--> per-key AES-256-GCM key --> each private key at rest

Every key is generated independently, never derived from another key or from a universal secret. Private
material never leaves this module except inside the encrypted backup, and nothing here makes a network call."""
import base64, getpass, json, os, re, secrets, shutil, subprocess, tempfile, time
from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from .errors import MercuryError, NotFound, Cancelled, CommandFailed
ARGON = dict(time_cost=3, memory_cost=64 * 1024, parallelism=4)
AAD = b"mercury-keystore-v1"
TYPES = {"authentication": ("auth", "ed25519"), "auth": ("auth", "ed25519"), "encryption": ("encryption", "x25519"), "device": ("device", "ed25519"), "application": ("application", "ed25519"), "app": ("application", "ed25519")}
b64 = lambda b: base64.b64encode(b).decode()
ub64 = base64.b64decode
class LockedError(MercuryError):
    def __init__(self): super().__init__("That password or phrase is wrong.", None, "M410")
def _kdf(secret, salt, p=ARGON): return hash_secret_raw(secret.encode(), salt, hash_len=32, type=Type.ID, **p)
def _seal(key, pt, aad=AAD): n = os.urandom(12); return dict(nonce=b64(n), ct=b64(AESGCM(key).encrypt(n, pt, aad)))
def _open(key, box, aad=AAD):
    try: return AESGCM(key).decrypt(ub64(box["nonce"]), ub64(box["ct"]), aad)
    except InvalidTag: raise LockedError()
def _subkey(master, info): return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"mercury-key:" + info.encode()).derive(master)
def recovery_phrase():
    raw = base64.b32encode(secrets.token_bytes(32)).decode().rstrip("=")
    return "-".join(raw[i:i + 5] for i in range(0, len(raw), 5))

class TPM:
    """Seals a device secret to this machine's TPM 2.0 when one is present. Absent TPM means software-only, and it says so."""
    @staticmethod
    def present(): return os.path.exists("/dev/tpmrm0") and shutil.which("tpm2_create") is not None
    @staticmethod
    def seal(secret, d):
        with tempfile.TemporaryDirectory() as t:
            ctx = os.path.join(t, "p.ctx")
            subprocess.run(["tpm2_createprimary", "-Q", "-C", "o", "-c", ctx], check=True, capture_output=True)
            subprocess.run(["tpm2_create", "-Q", "-C", ctx, "-i-", "-u", os.path.join(d, "sealed.pub"), "-r", os.path.join(d, "sealed.priv")], input=secret, check=True, capture_output=True)
    @staticmethod
    def unseal(d):
        with tempfile.TemporaryDirectory() as t:
            ctx, obj = os.path.join(t, "p.ctx"), os.path.join(t, "o.ctx")
            subprocess.run(["tpm2_createprimary", "-Q", "-C", "o", "-c", ctx], check=True, capture_output=True)
            subprocess.run(["tpm2_load", "-Q", "-C", ctx, "-u", os.path.join(d, "sealed.pub"), "-r", os.path.join(d, "sealed.priv"), "-c", obj], check=True, capture_output=True)
            return subprocess.run(["tpm2_unseal", "-c", obj], check=True, capture_output=True).stdout

class KeyStore:
    def __init__(self, root=None):
        self.root = root or os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "mercury/keystore")
        self.master = None
    # ---- files ----
    def exists(self): return os.path.exists(self._m())
    def _m(self): return os.path.join(self.root, "master.json")
    def _kdir(self): return os.path.join(self.root, "keys")
    def _load(self):
        with open(self._m()) as f: return json.load(f)
    def _write(self, path, obj):
        tmp = path + ".tmp"; fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: json.dump(obj, f, indent=1); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    def _write_bytes(self, path, data):
        tmp = path + ".tmp"; fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    def audit(self, what):
        with open(os.path.join(self.root, "audit.log"), "a") as f: f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {what}\n")
    # ---- lifecycle ----
    def create(self, password):
        if self.exists(): raise MercuryError("A keystore already exists here.")
        if len(password) < 8: raise MercuryError("Please use a password of at least 8 characters.")
        os.makedirs(self._kdir(), mode=0o700, exist_ok=True); os.chmod(self.root, 0o700)
        master = secrets.token_bytes(32); salt = os.urandom(16); phrase = recovery_phrase(); rsalt = os.urandom(16)
        self._write(self._m(), dict(version=1, kdf=dict(alg="argon2id", salt=b64(salt), **ARGON), wrapped=_seal(_kdf(password, salt), master),
                                    recovery=dict(salt=b64(rsalt), wrapped=_seal(_kdf(phrase, rsalt), master))))
        self.master = master; self.audit("keystore created"); return phrase
    def unlock(self, password):
        d = self._load(); kdf = d["kdf"]; p = {k: kdf[k] for k in ARGON}
        self.master = _open(_kdf(password, ub64(kdf["salt"]), p), d["wrapped"]); return True
    def unlock_recovery(self, phrase):
        d = self._load(); self.master = _open(_kdf(phrase.strip().upper(), ub64(d["recovery"]["salt"])), d["recovery"]["wrapped"]); self.audit("unlocked with recovery phrase"); return True
    def change_password(self, new):
        self._need(); d = self._load(); salt = os.urandom(16)
        if len(new) < 8: raise MercuryError("Please use a password of at least 8 characters.")
        d["kdf"] = dict(alg="argon2id", salt=b64(salt), **ARGON); d["wrapped"] = _seal(_kdf(new, salt), self.master); self._write(self._m(), d); self.audit("password changed")
    def _need(self):
        if self.master is None: raise MercuryError("The keystore is locked.")
    # ---- keys ----
    def generate(self, kind, label=""):
        self._need()
        if kind not in TYPES: raise MercuryError(f"Key types are: authentication, encryption, device, application.")
        ty, algo = TYPES[kind]; n = 1; ex = {k["id"] for k in self.list()}
        while f"{ty}-{n}" in ex: n += 1
        kid = f"{ty}-{n}"; return self._new_key(kid, ty, algo, label)
    def _new_key(self, kid, ty, algo, label="", supersedes=None):
        priv = (Ed25519PrivateKey if algo == "ed25519" else X25519PrivateKey).generate()  # backed by the OS CSPRNG through OpenSSL
        raw = priv.private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption()); pub = priv.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
        rec = dict(id=kid, type=ty, algo=algo, label=label, created=int(time.time()), state="active", public=b64(pub), supersedes=supersedes, protection="software")
        key = _subkey(self.master, kid)
        if ty == "device" and TPM.present():
            try:
                d = os.path.join(self.root, "tpm-" + kid); os.makedirs(d, mode=0o700); s = secrets.token_bytes(32); TPM.seal(s, d)
                key = _subkey(self.master + s, kid); rec["protection"] = "tpm2"
            except (subprocess.CalledProcessError, OSError): rec["protection"] = "software (TPM refused)"
        rec["private"] = _seal(key, raw, AAD + kid.encode()); self._write(os.path.join(self._kdir(), kid + ".json"), rec); self.audit(f"generated {kid}"); return rec
    def list(self):
        if not os.path.isdir(self._kdir()): return []
        out = []
        for n in sorted(os.listdir(self._kdir())):
            with open(os.path.join(self._kdir(), n)) as f: out.append(json.load(f))
        return out
    def get(self, kid):
        p = os.path.join(self._kdir(), os.path.basename(kid) + ".json")
        if not os.path.exists(p): raise NotFound(f"There's no key called {kid}.", "show keys")
        with open(p) as f: return json.load(f)
    def _private(self, rec):
        self._need()
        key = _subkey(self.master, rec["id"])
        if rec.get("protection") == "tpm2":
            try: key = _subkey(self.master + TPM.unseal(os.path.join(self.root, "tpm-" + rec["id"])), rec["id"])
            except (subprocess.CalledProcessError, OSError): raise MercuryError("This key is sealed to the security chip of the computer it was made on, so it only opens there.")
        return _open(key, rec["private"], AAD + rec["id"].encode())
    def sign(self, kid, data):
        rec = self.get(kid)
        if rec["state"] != "active": raise MercuryError(f"{kid} is {rec['state']}, so it can't sign.")
        if rec["algo"] != "ed25519": raise MercuryError(f"{kid} is for encryption, not signing.")
        return Ed25519PrivateKey.from_private_bytes(self._private(rec)).sign(data)
    def rotate(self, kid):
        old = self.get(kid); self._need()
        base = re.sub(r"-v\d+$", "", kid); v = 2
        while os.path.exists(os.path.join(self._kdir(), f"{base}-v{v}.json")): v += 1
        new = self._new_key(f"{base}-v{v}", old["type"], old["algo"], old.get("label", ""), supersedes=kid)
        old["state"] = "superseded"; old["superseded_by"] = new["id"]; old["rotated"] = int(time.time()); self._write(os.path.join(self._kdir(), kid + ".json"), old); self.audit(f"rotated {kid} to {new['id']}"); return new
    def revoke(self, kid):
        self._need(); r = self.get(kid); r["state"] = "revoked"; r["revoked"] = int(time.time()); self._write(os.path.join(self._kdir(), kid + ".json"), r); self.audit(f"revoked {kid}"); return r
    # ---- backup: everything stays encrypted, wrapped once more under the backup passphrase ----
    def backup(self, path, passphrase):
        if len(passphrase) < 8: raise MercuryError("Please use a backup passphrase of at least 8 characters.")
        tpm = {r["id"]: {f: b64(open(os.path.join(self.root, "tpm-" + r["id"], f), "rb").read()) for f in ("sealed.pub", "sealed.priv")} for r in self.list() if r.get("protection") == "tpm2"}
        blob = dict(master=self._load(), keys=self.list(), tpm=tpm); salt = os.urandom(16)   # sealed parts only open on this computer's TPM
        out = dict(mercury_key_backup=1, kdf=dict(alg="argon2id", salt=b64(salt), **ARGON), box=_seal(_kdf(passphrase, salt), json.dumps(blob).encode(), b"mercury-key-backup-v1"))
        self._write(path, out); self.audit(f"backup written to {path}"); return path
    def restore(self, path, passphrase):
        with open(path) as f: d = json.load(f)
        if d.get("mercury_key_backup") != 1: raise MercuryError("That isn't a Mercury key backup.")
        k = d["kdf"]; blob = json.loads(_open(_kdf(passphrase, ub64(k["salt"]), {x: k[x] for x in ARGON}), d["box"], b"mercury-key-backup-v1"))
        os.makedirs(self._kdir(), mode=0o700, exist_ok=True); self._write(self._m(), blob["master"])
        for r in blob["keys"]: self._write(os.path.join(self._kdir(), r["id"] + ".json"), r)
        for kid, files in blob.get("tpm", {}).items():
            d = os.path.join(self.root, "tpm-" + kid); os.makedirs(d, mode=0o700, exist_ok=True)
            for f, v in files.items(): self._write_bytes(os.path.join(d, f), ub64(v))
        self.master = None; self.audit(f"restored from {path}"); return len(blob["keys"])
_session = {}
def _store(m):
    ks = _session.get("ks") or KeyStore(); _session["ks"] = ks
    return ks
def _secret(m, prompt): return (m.secret_fn or getpass.getpass)(prompt)
def _ready(m):
    ks = _store(m)
    if not ks.exists():
        m.say("You don't have a keystore yet, so Mercury will create one. Choose a password for it.")
        p1 = _secret(m, "New keystore password: ")
        if p1 != _secret(m, "Type it again: "): raise MercuryError("Those didn't match.")
        phrase = ks.create(p1); m.say(f"\nYour recovery phrase. It's shown only this once, so write it down and keep it safe:\n\n  {phrase}\n"); return ks
    if ks.master is None: ks.unlock(_secret(m, "Keystore password: "))
    return ks
def _pretty(r):
    t = time.strftime("%Y-%m-%d", time.localtime(r["created"])); return f"{r['id']:<20} {r['type']:<14} {r['algo']:<9} {r['state']:<11} {t}  {r.get('protection','software')}  {r.get('label','')}"
def cmd_show(m, a):
    ks = _store(m); rs = ks.list()
    if not rs: m.say("You have no keys yet. Type: generate key authentication"); return
    m.say(f"{'ID':<20} {'TYPE':<14} {'ALGORITHM':<9} {'STATE':<11} CREATED"); [m.say(_pretty(r)) for r in rs]
def cmd_info(m, a):
    r = _store(m).get(a.strip()); m.say(_pretty(r)); m.say(f"Public key: {r['public']}\nPrivate key: encrypted at rest; never displayed.")
    if r.get("supersedes"): m.say(f"Replaces: {r['supersedes']}")
    if r.get("superseded_by"): m.say(f"Replaced by: {r['superseded_by']}")
def cmd_generate(m, a):
    parts = a.split(None, 1); kind = (parts[0].lower() if parts else ""); label = parts[1] if len(parts) > 1 else ""
    if kind not in TYPES: raise MercuryError("Which kind? authentication, encryption, device or application.", "generate key application MyApp")
    r = _ready(m).generate(kind, label); m.say(f"Created {r['id']} ({r['algo']}, {r['protection']})."); m.say(f"Public key: {r['public']}")
def cmd_rotate(m, a): r = _ready(m).rotate(a.strip()); m.say(f"Created {r['id']}. {a.strip()} is retired.")
def cmd_revoke(m, a):
    k = a.strip(); ks = _ready(m); ks.get(k)
    if not m.confirm(f"Revoke {k}? It can never be used again.", force=True): raise Cancelled()
    ks.revoke(k); m.say(f"Revoked {k}.")
def cmd_backup(m, a):
    p = re.sub(r"^to\s+", "", a.strip(), flags=re.I) or "mercury-keys.mrk"; ks = _ready(m); pw = _secret(m, "Backup passphrase: ")
    if pw != _secret(m, "Type it again: "): raise MercuryError("Those didn't match.")
    m.say(f"Encrypted backup written to {ks.backup(os.path.abspath(p), pw)}.")
def cmd_restore(m, a):
    p = re.sub(r"^from\s+", "", a.strip(), flags=re.I)
    if not p: raise MercuryError("Say which backup.", "restore keys from Keys.mrk")
    ks = _store(m)
    if ks.exists() and not m.confirm("This replaces your current keystore. Continue?", force=True): raise Cancelled()
    m.say(f"Restored {ks.restore(os.path.abspath(p), _secret(m, 'Backup passphrase: '))} key(s). Unlock with the password from that backup.")
