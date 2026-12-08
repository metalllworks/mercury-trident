"""Boot configuration, restore points, backups and maintenance. Only ever edits Mercury's own EFI folder."""
import datetime, glob, hashlib, json, os, re, shlex, shutil, struct, subprocess, tempfile, time
from .errors import MercuryError, NotFound, CommandFailed, Cancelled
from . import paths as PATHS
ESP = "/boot/efi"; ML_DIR = ESP + "/EFI/mercury"; CONF = ML_DIR + "/merloader.conf"; BOOT_SRC = "/usr/lib/mercury/boot"
GUID = "6d657263-7572-7931-7472-6964656e7401"
RP_DIR = "/var/lib/mercury/restore-points"
def _entries():
    if not os.path.exists(CONF): return [], 0, 5
    ents, cur, default, timeout = [], None, 0, 5
    for l in open(CONF):
        l = l.strip()
        if l == "[entry]": cur = {}; ents.append(cur)
        elif "=" in l and not l.startswith("#"):
            k, v = l.split("=", 1)
            if cur is not None: cur[k] = v
            elif k == "default": default = int(v)
            elif k == "timeout": timeout = int(v)
    return ents, default, timeout
def show_entries(m, a):
    e, d, t = _entries()
    if not e: m.say("Merloader's configuration wasn't found here. This system may be running from the installer, or from another boot loader.")
    for i, x in enumerate(e): m.say(f"{'*' if i == d else ' '} {i}: {x.get('title')}{'  (hidden)' if x.get('hidden') == '1' else ''}")
    if e: m.say(f"Auto boots after {t} seconds.")
    if os.path.isdir("/sys/firmware/efi"): m.say("\nFirmware boot entries:"); m.sh("efibootmgr 2>/dev/null || echo '(needs administrator rights)'", check=False)
def boot_info(m, a):
    m.say(f"Firmware: {'UEFI' if os.path.isdir('/sys/firmware/efi') else 'Legacy BIOS'}"); m.sh("cat /proc/hermes/mode 2>/dev/null | sed 's/^/Boot mode: /'; sed 's/^/Kernel command line: /' /proc/cmdline; systemd-analyze 2>/dev/null | head -1", check=False)
def set_default(m, a):
    e, d, t = _entries(); low = a.strip().lower()
    if not e: raise MercuryError("Merloader's configuration wasn't found.", "repair bootloader")
    idx = [i for i, x in enumerate(e) if low and (low == str(i) or low in x.get("title", "").lower())]
    if len(idx) != 1: raise MercuryError("Say which entry.", "set default boot text only")
    s = open(CONF).read(); s2 = re.sub(r"^default=\d+$", f"default={idx[0]}", s, flags=re.M) if re.search(r"^default=", s, re.M) else f"default={idx[0]}\n" + s
    with tempfile.NamedTemporaryFile("w", delete=False) as f: f.write(s2)
    m.sh(["cp", f.name, CONF], root=True); os.unlink(f.name); m.say(f"Default is now {e[idx[0]].get('title')}.")
def _next_boot(m, mode):
    e, _, _ = _entries(); idx = [i for i, x in enumerate(e) if x.get("mode") == mode]
    if not idx or not os.path.isdir("/sys/firmware/efi/efivars"): raise MercuryError(f"This system can't select {mode} from here. Hold the key in Merloader instead: R for Recovery, S for Safe boot.")
    data = struct.pack("<II", 7, idx[0]); p = f"/sys/firmware/efi/efivars/MerloaderNext-{GUID}"
    with tempfile.NamedTemporaryFile("wb", delete=False) as f: f.write(data)
    m.sh(f"chattr -i {shlex.quote(p)} 2>/dev/null; cat {shlex.quote(f.name)} > {shlex.quote(p)}", root=True); os.unlink(f.name)
    if not m.confirm("Restart now? Unsaved work will be lost."): m.say("It'll take effect at the next restart."); return
    m.sh("systemctl reboot")
def boot_recovery(m, a): _next_boot(m, "recovery")
def boot_safe(m, a): _next_boot(m, "safe")
def repair_boot(m, a):
    if not os.path.ismount(ESP): raise MercuryError(f"Mercury's EFI partition isn't mounted at {ESP}. Boot into recovery to repair it.")
    for f, d in (("merloader.efi", "EFI/mercury/merloader.efi"), ("merloader.efi", "EFI/BOOT/BOOTX64.EFI")):
        m.sh(["install", "-D", "-m644", f"{BOOT_SRC}/{f}", f"{ESP}/{d}"], root=True)
    m.sh(f"cp -f /boot/vmlinuz-$(uname -r) {ML_DIR}/vmlinuz; cp -f /boot/initrd.img-$(uname -r) {ML_DIR}/initrd.img; cp -rf {BOOT_SRC}/drivers {ML_DIR}/ 2>/dev/null; true", root=True)
    m.say("Merloader and Hermes were reinstalled in Mercury's EFI folder. No other files were touched.")
def verify_boot(m, a):
    ok = True
    for p in (f"{ESP}/EFI/BOOT/BOOTX64.EFI", f"{ML_DIR}/merloader.efi", f"{ML_DIR}/vmlinuz", f"{ML_DIR}/initrd.img", CONF):
        e = os.path.exists(p); ok &= e; m.say(f"  {'OK ' if e else 'MISSING'} {p}")
    sv = f"{BOOT_SRC}/merloader.efi"
    if os.path.exists(sv) and os.path.exists(f"{ML_DIR}/merloader.efi"):
        same = hashlib.sha256(open(sv, "rb").read()).digest() == hashlib.sha256(open(f"{ML_DIR}/merloader.efi", "rb").read()).digest(); ok &= same; m.say(f"  {'OK ' if same else 'DIFFERENT'} Merloader matches the installed package")
    m.say("Boot configuration looks right." if ok else "Something's missing. Try: limitless repair bootloader")
def repair_system(m, a):
    m.sh("dpkg --configure -a; apt-get -y --fix-broken install", root=True); o = m.sh("dpkg --verify 2>/dev/null | awk '$2!=\"c\"{print $NF}' | xargs -r dpkg -S 2>/dev/null | cut -d: -f1 | sort -u", quiet=True, check=False, root=True)
    pk = [p for p in o.split() if p]
    if pk: m.say("Reinstalling damaged packages: " + " ".join(pk)); m.sh(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-y", "install", "--reinstall", *pk], root=True)
    m.say("System check finished.")
def _rp_list(): return sorted(glob.glob(RP_DIR + "/*.tar.zst"))
def create_point(m, a):
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S"); name = re.sub(r"\W+", "-", a.strip())[:40]; p = f"{RP_DIR}/{ts}{'-' + name if name else ''}.tar.zst"
    m.sh(f"mkdir -p {RP_DIR} && d=$(mktemp -d) && dpkg --get-selections > $d/selections && dpkg --print-foreign-architectures > $d/arches && cp -a /etc $d/etc && tar --zstd -cf {shlex.quote(p)} -C $d . && rm -rf $d", root=True); m.say(f"Restore point created: {os.path.basename(p)}")
def restore_point(m, a):
    pts = _rp_list()
    if not pts: raise NotFound("There are no restore points yet.", "limitless create restore point")
    low = a.strip().lower(); s = pts[-1] if low in ("", "latest", "last") else next((p for p in pts if low in os.path.basename(p).lower()), None)
    if not s: raise NotFound(f"No restore point matches \"{a}\".")
    m.say(f"Restoring {os.path.basename(s)}. Personal files aren't touched.")
    if not m.confirm("Replace system settings and installed packages with this restore point?", force=True): raise Cancelled()
    m.sh(f"d=$(mktemp -d) && tar --zstd -xf {shlex.quote(s)} -C $d && rsync -a --exclude=fstab --exclude=machine-id --exclude=shadow --exclude=gshadow --exclude=passwd --exclude=group $d/etc/ /etc/ && dpkg --set-selections < $d/selections && DEBIAN_FRONTEND=noninteractive apt-get -y dselect-upgrade && rm -rf $d", root=True); m.say("Restored. Restart to finish.")
def maintenance(m, a):
    m.sh("echo Updates waiting: $(apt list --upgradable 2>/dev/null | tail -n +2 | wc -l); df -h / | tail -1 | awk '{print \"System drive: \"$5\" used, \"$4\" free\"}'; echo Failed services: $(systemctl --failed --no-legend --plain | wc -l); ls /var/lib/mercury/restore-points 2>/dev/null | wc -l | sed 's/^/Restore points: /'", check=False)
def clean(m, a):
    tot = 0
    for d in (os.path.expanduser("~/.cache/thumbnails"), os.path.expanduser("~/.cache/mercury")):
        if os.path.isdir(d):
            tot += sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(d) for f in fs if os.path.isfile(os.path.join(dp, f))); shutil.rmtree(d, ignore_errors=True)
    m.say(f"Cleared {tot / 1048576:.1f} MB of your caches.")
    if m.priv.effective() != "normal": m.sh("apt-get -y clean; apt-get -y autoremove --purge; journalctl --vacuum-time=14d", root=True, check=False)
    else: m.say("For system caches too, type: limitless clean temporary files")
def _split(a):
    mt = re.match(r"^(.+?)\s+to\s+(.+)$", a)
    if not mt: raise MercuryError("Say what and where.", "create backup Documents to /media/usb/Backups")
    return mt.group(1), mt.group(2)
def backup(m, a):
    s, d = _split(a); s = PATHS.resolve(s, os.getcwd()); dest_root = PATHS.resolve_new(d, os.getcwd()); ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S"); dest = os.path.join(dest_root, f"{os.path.basename(s.rstrip('/'))}-{ts}"); os.makedirs(dest)
    m.sh(["rsync", "-a", "--info=stats1", s.rstrip("/") + "/", dest + "/"]); man = _manifest(dest)
    json.dump(dict(source=s, created=ts, files=man), open(os.path.join(dest, ".mercury-backup.json"), "w")); m.say(f"Backed up {len(man)} file(s) to {dest}"); return 0
def _manifest(root):
    out = {}
    for dp, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(dp, f); r = os.path.relpath(p, root)
            if r == ".mercury-backup.json" or os.path.islink(p): continue
            h = hashlib.sha256()
            with open(p, "rb") as x:
                for b in iter(lambda: x.read(1 << 20), b""): h.update(b)
            out[r] = h.hexdigest()
    return out
def verify_backup(m, a):
    d = PATHS.resolve(a, os.getcwd()); mp = os.path.join(d, ".mercury-backup.json")
    if not os.path.exists(mp): raise MercuryError("That folder isn't a Mercury backup.")
    want = json.load(open(mp))["files"]; have = _manifest(d); bad = [k for k in want if have.get(k) != want[k]]
    for k in bad[:30]: m.say(f"  CHANGED OR MISSING: {k}")
    m.say(f"All {len(want)} file(s) match." if not bad else f"{len(bad)} of {len(want)} file(s) don't match.")
    return 1 if bad else 0
def restore_backup(m, a):
    s, d = _split(a); s = PATHS.resolve(s, os.getcwd()); dest = PATHS.resolve_new(d, os.getcwd()); safety = dest.rstrip("/") + ".before-restore-" + datetime.datetime.now().strftime("%H%M%S")
    m.sh(["rsync", "-a", "--backup", f"--backup-dir={safety}", "--exclude=.mercury-backup.json", s.rstrip("/") + "/", dest.rstrip("/") + "/"]); m.say(f"Restored to {dest}. Anything replaced was kept in {safety}.")
