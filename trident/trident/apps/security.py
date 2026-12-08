#!/usr/bin/env python3
"""Mercury Defender: the firewall (ufw), virus scanning (ClamAV) and RSA keys, as picture cards and buttons."""
import glob, re, shutil, time
from trident.apps.base import *
QUAR = os.path.expanduser("~/.local/share/mercury/quarantine")
def activity():
    """An output line that only shows once it has something to say."""
    l = cls(Gtk.Label(xalign=0, wrap=True, selectable=True), "st-activity"); l.set_no_show_all(True)
    l.connect("notify::label", lambda w, _p: w.set_visible(bool(w.get_text()))); return l
def fw_on():
    try: return "ENABLED=yes" in open("/etc/ufw/ufw.conf").read()
    except OSError: return False
class App:
    def __init__(self):
        self.w = window("Mercury Defender", 1060, 720, "security-high"); card_css(); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=24); self.w.add(scrolled(v, h=False))
        v.pack_start(cls(Gtk.Label(label="Mercury Defender", xalign=0), "st-title"), False, False, 0)
        v.pack_start(cls(Gtk.Label(label="Everything here runs on this computer. Nothing is sent anywhere.", xalign=0), "st-sub"), False, False, 0)
        self.heroes = Gtk.Box(spacing=14, homogeneous=True); v.pack_start(self.heroes, False, False, 0)
        self.stack = Gtk.Stack(); self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE); self.stack.set_transition_duration(220); v.pack_start(self.stack, True, True, 0)
        for name, fn in (("firewall", self.firewall), ("scan", self.scan_page), ("keys", self.keys)): self.stack.add_named(fn(), name)
        self.top(); self.w.show_all(); self.stack.set_visible_child_name(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("firewall", "scan", "keys") else "firewall")
    def top(self):
        for c in self.heroes.get_children(): self.heroes.remove(c)
        from trident import rsafile as R
        q = len(os.listdir(QUAR)) if os.path.isdir(QUAR) else 0
        for kick, title, sub, icon, col, page in (("Firewall", "On" if fw_on() else "Off", "Blocks connections nobody asked for", "security-high" if fw_on() else "security-low", "#30d158" if fw_on() else "#ff453a", "firewall"),
                                                   ("Virus scan", "ClamAV", f"{q} file(s) in quarantine" if q else "Scan a folder or the whole home", "system-search", "#0a84ff", "scan"),
                                                   ("RSA keys", "Ready" if R.have_key() else "No key yet", "Encrypt files only you can open", "dialog-password", "#bf5af2", "keys")):
            self.heroes.pack_start(hero(kick, title, sub, icon, col, lambda p=page: self.stack.set_visible_child_name(p), 170, w=240), True, True, 0)
        self.heroes.show_all()
    def section(self, title, sub):
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10); b.pack_start(cls(Gtk.Label(label=title, xalign=0), "st-sec"), False, False, 0)
        b.pack_start(cls(Gtk.Label(label=sub, xalign=0, wrap=True), "st-sub"), False, False, 0); return b
    def buttons(self, box, items):
        f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=10, max_children_per_line=4, homogeneous=True); box.pack_start(f, False, False, 0)
        for lbl, fn, *danger in items: b = cls(Gtk.Button(label=lbl), "st-get", *(["danger"] if danger else [])); b.connect("clicked", lambda _b, fn=fn: fn()); f.add(b)
        return f
    # ---- firewall
    def firewall(self):
        b = self.section("Firewall", "Incoming connections are blocked unless you allow them here. Outgoing traffic is allowed."); self.fw_out = activity()
        def done(r): self.top(); r.returncode == 0 and self.fw_out.set_text((r.stdout or "").strip() or "Done.")
        def allow():
            p = ask(self.w, "Allow incoming connections", "Port, or port/protocol (e.g. 22, 8080/tcp, 51820/udp):")
            if p and re.fullmatch(r"\d{1,5}(:\d{1,5})?(/(tcp|udp))?", p.strip()): root(["ufw", "allow", p.strip()], self.w, done)
            elif p: error(self.w, "That isn't a port", "Type a number like 22 or 8080/tcp.")
        def deny():
            p = ask(self.w, "Stop allowing a port", "Port, or port/protocol:")
            if p and re.fullmatch(r"\d{1,5}(:\d{1,5})?(/(tcp|udp))?", p.strip()): root(["ufw", "delete", "allow", p.strip()], self.w, done)
        self.buttons(b, [("Turn on", lambda: root(["ufw", "--force", "enable"], self.w, done)), ("Show rules", lambda: root(["ufw", "status", "verbose"], self.w, done)),
                         ("Allow a port…", allow), ("Remove a port…", deny), ("Allow SSH", lambda: root(["ufw", "allow", "OpenSSH"], self.w, done)),
                         ("Block everything new", lambda: root(["sh", "-c", "ufw default deny incoming && ufw default allow outgoing"], self.w, done)),
                         ("Reset to Mercury's defaults", lambda: confirm(self.w, "Reset the firewall?", "Every rule you added is removed. Incoming is blocked, outgoing allowed.", "Reset") and root(["sh", "-c", "ufw --force reset && ufw default deny incoming && ufw default allow outgoing && ufw --force enable"], self.w, done)),
                         ("Turn off", lambda: confirm(self.w, "Turn the firewall off?", "Anything on your network can then reach the services on this computer.", "Turn off") and root(["ufw", "disable"], self.w, done), True)])
        b.pack_start(self.fw_out, False, False, 0); return b
    # ---- virus scan
    def scan_page(self):
        b = self.section("Virus scan", "ClamAV checks files against its list of known threats. Found files go to quarantine, where they can't run, until you delete or restore them.")
        self.bar = Gtk.ProgressBar(show_text=True); self.bar.set_no_show_all(True); self.scan_out = activity(); self.found = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2, column_spacing=10, row_spacing=10)
        def custom():
            d = Gtk.FileChooserDialog(title="Scan which folder?", parent=self.w, action=Gtk.FileChooserAction.SELECT_FOLDER); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Scan", Gtk.ResponseType.OK)
            if d.run() == Gtk.ResponseType.OK: self.scan([d.get_filename()])
            d.destroy()
        self.buttons(b, [("Quick scan", lambda: self.scan([p for p in (GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD), GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP), "/tmp") if p and os.path.isdir(p)])),
                         ("Scan my files", lambda: self.scan([os.path.expanduser("~")])), ("Scan a folder…", custom),
                         ("Update virus list", lambda: root(["sh", "-c", "systemctl stop clamav-freshclam 2>/dev/null; freshclam --quiet; r=$?; systemctl start clamav-freshclam 2>/dev/null; exit $r"], self.w, lambda r: (self.scan_out.set_text("The virus list is up to date." if r.returncode == 0 else "Couldn't update the virus list. Is this computer online?")))),
                         ("Open quarantine", lambda: (os.makedirs(QUAR, mode=0o700, exist_ok=True), launch(["trident-files", QUAR])))])
        b.pack_start(self.bar, False, False, 0); b.pack_start(self.scan_out, False, False, 0); b.pack_start(self.found, False, False, 0); return b
    def scan(self, paths):
        if not shutil.which("clamscan"): return error(self.w, "ClamAV isn't installed", "Install it from the Store (search for clamav).")
        if not glob.glob("/var/lib/clamav/*.c[lv]d"): return error(self.w, "The virus list hasn't been downloaded yet", "Press “Update virus list” first. It needs the internet once.")
        for c in self.found.get_children(): self.found.remove(c)
        self.bar.show(); self.bar.set_text("Scanning " + ", ".join(os.path.basename(p) or p for p in paths)); self.scan_out.set_text(""); hits = []; t0 = time.time()
        def pulse(): self.bar.pulse(); return getattr(self, "_scanning", False)
        self._scanning = True; GLib.timeout_add(120, pulse)
        def work():
            p = subprocess.Popen(["clamscan", "-r", "-i", "--stdout", "--no-summary", *paths], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for line in p.stdout:
                m = re.match(r"(.+): (.+) FOUND$", line.strip())
                if m: hits.append((m.group(1), m.group(2)))
            p.wait(); GLib.idle_add(fin, p.returncode)
        def fin(rc):
            self._scanning = False; self.bar.hide(); s = f"{int(time.time() - t0)} s"
            self.scan_out.set_text(f"Nothing found ({s})." if rc == 0 else f"Found {len(hits)} threat(s) ({s})." if rc == 1 else "The scan stopped with an error.")
            for f, name in hits: self.found.add(self.threat(f, name))
            self.found.show_all(); self.top(); return False
        threading.Thread(target=work, daemon=True).start()
    def threat(self, f, name):
        c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); cls(c, "st-tile"); c.pack_start(cls(Gtk.Label(label=name, xalign=0), "st-sec"), False, False, 0); c.pack_start(Gtk.Label(label=f, xalign=0, wrap=True, selectable=True), False, False, 0)
        row = Gtk.Box(spacing=8); c.pack_start(row, False, False, 0)
        def quarantine(_b):
            os.makedirs(QUAR, mode=0o700, exist_ok=True); dst = os.path.join(QUAR, f"{os.path.basename(f)}.{int(time.time())}")
            try: shutil.move(f, dst); os.chmod(dst, 0); c.set_sensitive(False); self.top()
            except OSError as e: error(self.w, "Couldn't move it", f"{e.strerror}. It may belong to the system: scan as an administrator or delete it from Files.")
        def delete(_b):
            if confirm(self.w, "Delete this file?", f, "Delete"):
                try: os.unlink(f); c.set_sensitive(False)
                except OSError as e: error(self.w, "Couldn't delete it", e.strerror)
        for lbl, fn, d in (("Quarantine", quarantine, False), ("Delete", delete, True)): bt = cls(Gtk.Button(label=lbl), "st-get", *(["danger"] if d else [])); bt.connect("clicked", fn); row.pack_start(bt, False, False, 0)
        return c
    # ---- RSA keys
    def keys(self):
        from trident import rsafile as R
        b = self.section("RSA keys", "An RSA-4096 key pair. The private key stays on this computer, locked with your passphrase. Share the public key; anyone with it can encrypt files that only you can open.")
        self.key_out = activity()
        def make():
            if R.have_key() and not confirm(self.w, "Replace your key?", "Files encrypted for the old key can't be opened with the new one. Keep a copy of the old key if you need it.", "Replace"): return
            p = ask(self.w, "Create an RSA key", "Passphrase (at least 8 characters):", secret=True)
            if not p: return
            if ask(self.w, "Create an RSA key", "Type the passphrase again:", secret=True) != p: return error(self.w, "The passphrases don't match")
            self.key_out.set_text("Making a 4096-bit key. This takes a few seconds…")
            def work():
                try: R.keygen(p); msg = "Your key is ready. Public key: " + R.PUB
                except R.RSAError as e: msg = str(e)
                GLib.idle_add(lambda: (self.key_out.set_text(msg), self.top(), False)[2])
            threading.Thread(target=work, daemon=True).start()
        def copy():
            if not R.have_key(): return error(self.w, "No key yet", "Create one first.")
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(R.public_openssh(), -1); self.key_out.set_text("Public key copied. Paste it wherever someone needs it.")
        def pick(title, save=False):
            d = Gtk.FileChooserDialog(title=title, parent=self.w, action=Gtk.FileChooserAction.OPEN); d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Choose", Gtk.ResponseType.OK); f = d.get_filename() if d.run() == Gtk.ResponseType.OK else None; d.destroy(); return f
        def enc(other=False):
            f = pick("Encrypt which file?")
            if not f: return
            pub = R.PUB
            if other:
                pub = ask(self.w, "Encrypt for someone else", "Paste their public key (ssh-rsa … or PEM):")
                if not pub: return
            elif not R.have_key(): return error(self.w, "No key yet", "Create one first.")
            try: self.key_out.set_text("Encrypted: " + R.encrypt_file(f, pub=pub) + "\nThe original is unchanged; delete it if you only want the encrypted copy.")
            except (R.RSAError, OSError) as e: error(self.w, "Couldn't encrypt it", str(e))
        def dec():
            f = pick("Decrypt which file?")
            if not f: return
            p = ask(self.w, "Decrypt", "Your key's passphrase:", secret=True)
            if p is None: return
            try: self.key_out.set_text("Decrypted: " + R.decrypt_file(f, p))
            except (R.RSAError, OSError) as e: error(self.w, "Couldn't decrypt it", str(e))
        self.buttons(b, [("Create a key…", make), ("Copy public key", copy), ("Encrypt a file…", enc), ("Encrypt for someone…", lambda: enc(True)), ("Decrypt a file…", dec), ("Open SSH keys", lambda: launch("trident-keys"))])
        b.pack_start(self.key_out, False, False, 0); return b
def main(): App(); Gtk.main()
if __name__ == "__main__": main()
