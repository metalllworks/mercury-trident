"""RSA keys and file encryption for Mercury's Security app.
A key pair is RSA-4096. The private key is always stored encrypted with the owner's passphrase (PKCS#8, best available
encryption), mode 0600, and never leaves this computer. Files are encrypted for a public key: a fresh AES-256-GCM key per
file, wrapped with RSA-OAEP-SHA256. File format: b"MRSA1" | u16 wrapped-key length | wrapped key | 12-byte nonce | ciphertext+tag.
Run `python3 -m trident.rsafile --selftest` to check a round trip."""
import os, struct, sys
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
MAGIC = b"MRSA1"
KEYDIR = os.path.expanduser("~/.local/share/mercury/keys")
PRIV, PUB = os.path.join(KEYDIR, "rsa-private.pem"), os.path.join(KEYDIR, "rsa-public.pem")
OAEP = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
class RSAError(Exception): pass
def _write(path, data, mode):
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as f: f.write(data)
    os.replace(path + ".tmp", path); os.chmod(path, mode)
def have_key(): return os.path.exists(PRIV) and os.path.exists(PUB)
def keygen(passphrase, priv=PRIV, pub=PUB):
    if not passphrase or len(passphrase) < 8: raise RSAError("Use a passphrase of at least 8 characters. It protects the private key on disk.")
    os.makedirs(os.path.dirname(priv), mode=0o700, exist_ok=True)
    k = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    _write(priv, k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(passphrase.encode())), 0o600)
    _write(pub, k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo), 0o644)
    return pub
def public_openssh(pub=PUB):
    """The public key as one line (ssh-rsa ...), for authorized_keys or to send to someone."""
    k = serialization.load_pem_public_key(open(pub, "rb").read())
    return k.public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode() + " mercury"
def load_public(text_or_path):
    raw = open(text_or_path, "rb").read() if os.path.exists(text_or_path) else text_or_path.encode()
    try: k = serialization.load_ssh_public_key(raw.strip()) if raw.lstrip().startswith(b"ssh-") else serialization.load_pem_public_key(raw)
    except ValueError: raise RSAError("That isn't an RSA public key.")
    if not isinstance(k, rsa.RSAPublicKey): raise RSAError("That key isn't RSA.")
    return k
def encrypt_file(src, dst=None, pub=PUB):
    # reads the whole file into memory
    k = load_public(pub); data = open(src, "rb").read(); key = AESGCM.generate_key(256); nonce = os.urandom(12)
    wk = k.encrypt(key, OAEP); dst = dst or src + ".mrsa"
    _write(dst, MAGIC + struct.pack(">H", len(wk)) + wk + nonce + AESGCM(key).encrypt(nonce, data, MAGIC), 0o600); return dst
def decrypt_file(src, passphrase, dst=None, priv=PRIV):
    blob = open(src, "rb").read()
    if not blob.startswith(MAGIC): raise RSAError("This file wasn't encrypted by Mercury.")
    n = struct.unpack(">H", blob[5:7])[0]; wk, nonce, ct = blob[7:7 + n], blob[7 + n:19 + n], blob[19 + n:]
    try: k = serialization.load_pem_private_key(open(priv, "rb").read(), password=passphrase.encode())
    except (ValueError, TypeError): raise RSAError("Wrong passphrase.")
    try: data = AESGCM(k.decrypt(wk, OAEP)).decrypt(nonce, ct, MAGIC)
    except Exception: raise RSAError("This file was encrypted for a different key, or it was changed.")
    dst = dst or (src[:-5] if src.endswith(".mrsa") else src + ".decrypted"); _write(dst, data, 0o600); return dst
def _selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        pv, pb = f"{d}/k.pem", f"{d}/k.pub"; keygen("correct horse", pv, pb)
        assert b"ENCRYPTED" in open(pv, "rb").read(), "private key must be encrypted on disk"
        assert oct(os.stat(pv).st_mode & 0o777) == "0o600"
        open(f"{d}/a.txt", "wb").write(b"hello mercury" * 1000)
        e = encrypt_file(f"{d}/a.txt", pub=pb); assert b"hello" not in open(e, "rb").read()
        assert open(decrypt_file(e, "correct horse", f"{d}/b.txt", pv), "rb").read() == b"hello mercury" * 1000
        try: decrypt_file(e, "wrong one", f"{d}/c.txt", pv); raise AssertionError("wrong passphrase accepted")
        except RSAError: pass
        bad = bytearray(open(e, "rb").read()); bad[-1] ^= 1; open(e, "wb").write(bad)
        try: decrypt_file(e, "correct horse", f"{d}/c.txt", pv); raise AssertionError("tampering not detected")
        except RSAError: pass
        assert public_openssh(pb).startswith("ssh-rsa "); load_public(public_openssh(pb))
    print("selftest ok")
if __name__ == "__main__" and "--selftest" in sys.argv: _selftest()
