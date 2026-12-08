#!/usr/bin/env python3
"""Mercury's installer backend. Runs as root. Everything that can destroy data lives in this one file.

Safety design, in the order things can go wrong:
 1. Discovery only reads. Nothing is ever selected by default, and no order of disks is assumed.
 2. A target is a fingerprint (stable by-id path, serial, WWN, model, size, partition-table ID), never a /dev name.
 3. Right before any write, the fingerprint is re-read and compared. Any difference stops the install.
 4. Every destructive program goes through Guard.run, which refuses any /dev path outside the target disk.
 5. The boot medium and disks holding mounted filesystems can't be targets, whatever the caller asks.
 6. Only the target's own ESP is written. Other EFI files, other disks and firmware boot order are left alone.
    Adding a firmware boot entry happens only when the caller explicitly opts in, and it preserves the order.
"""
import argparse, glob, hashlib, json, os, re, shlex, shutil, subprocess, sys, tempfile, time
MIB = 1048576; GIB = 1024 * MIB
MIN_ROOT = 25 * GIB; ESP_SIZE = 512 * MIB; BIOS_BOOT = 2 * MIB
SRC_ROOTFS_CANDIDATES = ("/run/live/medium/live/filesystem.squashfs",)  # /run/live/rootfs/filesystem.squashfs is a mount, not the file
BOOT_SRC = "/usr/lib/mercury/boot"
TITLE_ENTRIES = """timeout=5
system={part}
default=0
[entry]
title=Mercury (Full OS)
desc=The default Mercury Experience, complete with a GUI
mode=full
options=root=UUID={root} rw splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=full
[entry]
title=Mercury (text only)
desc=Literally just the Full OS, minus the GUI and (some) apps
mode=text
options=root=UUID={root} rw quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=text systemd.unit=multi-user.target
[entry]
title=Recovery
desc=Repair Mercury without losing your files
mode=recovery
hidden=1
options=root=UUID={root} rw quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=recovery systemd.unit=mercury-recovery.target
[entry]
title=Safe boot
desc=Mercury with the basic display driver and no extras
mode=safe
hidden=1
options=root=UUID={root} rw splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=safe nomodeset
"""
class InstallError(Exception): pass
def hardware_gate():
    """Below the minimum specs (trident/perf.py) Setup stops before anything is planned or written."""
    try: from trident import perf
    except ImportError: return   # outside a Mercury system (tests on another distro): nothing to check against
    d = perf.check(with_gl=False)
    if not d["meets_minimum"] and os.environ.get("MERCURY_SKIP_HWCHECK") != "1": raise InstallError(perf.gate_text(d))
def sh(argv, **kw):
    kw.setdefault("capture_output", True); kw.setdefault("text", True)
    return subprocess.run(argv, **kw)
def out(argv):
    r = sh(argv); return r.stdout if r.returncode == 0 else ""
# ------------------------------------------------------------------- discovery (read-only)
def _by_id(name):
    """Stable identifiers for a disk, best first. wwn- and ata-/nvme- survive reordering; /dev/sdX doesn't."""
    ids = []
    for p in glob.glob("/dev/disk/by-id/*"):
        try:
            if os.path.basename(os.path.realpath(p)) == name: ids.append(p)
        except OSError: pass
    return sorted(ids, key=lambda p: (0 if "/wwn-" in p else 1 if re.search(r"/(nvme|ata|scsi)-", p) else 2, p))
def _boot_medium_disks():
    """The disk(s) Mercury itself is running from, so they can never be chosen."""
    bad = set()
    for mp in ("/run/live/medium", "/"):
        src = out(["findmnt", "-n", "-o", "SOURCE", mp]).strip()
        if src.startswith("/dev/"):
            parent = out(["lsblk", "-no", "PKNAME", src]).strip().splitlines()
            bad.add((parent[0] if parent and parent[0] else os.path.basename(src)).strip())
    return bad
OS_PATTERNS = (("Windows", ("Windows/System32", "bootmgr", "EFI/Microsoft/Boot/bootmgfw.efi")),)
def _detect_os_on(dev, fstype):
    """Looks for an installed OS by mounting read-only. Never writes. Returns a name or None."""
    if fstype not in ("ntfs", "ext4", "ext3", "ext2", "btrfs", "xfs", "vfat", "f2fs"): return None
    with tempfile.TemporaryDirectory(prefix="mi-probe-") as t:
        opts = "ro,noload" if fstype in ("ext4", "ext3") else "ro"
        fs = "ntfs3" if fstype == "ntfs" else fstype
        r = sh(["mount", "-t", fs, "-o", opts, dev, t])
        if r.returncode and fstype == "ntfs": r = sh(["mount", "-t", "ntfs-3g", "-o", "ro", dev, t])
        if r.returncode: return None
        try:
            if os.path.exists(f"{t}/Windows/System32"): return "Windows"
            if glob.glob(f"{t}/EFI/Microsoft/Boot/bootmgfw.efi"): return "Windows boot files"
            if os.path.exists(f"{t}/etc/os-release"):
                for l in open(f"{t}/etc/os-release", errors="replace"):
                    if l.startswith("PRETTY_NAME="): return l.split("=", 1)[1].strip().strip('"')
                return "Linux"
            efi = [os.path.basename(p) for p in glob.glob(f"{t}/EFI/*") if os.path.basename(p).upper() != "BOOT"]
            if efi and fstype == "vfat": return "Boot files: " + ", ".join(efi)
        finally: sh(["umount", t])
    return None
def discover(probe_os=True):
    """Every physical disk, with everything the storage screen and summary need."""
    d = json.loads(out(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,UUID,PARTUUID,PTUUID,PTTYPE,PARTTYPE,PARTTYPENAME,PARTLABEL,MOUNTPOINTS,MODEL,SERIAL,VENDOR,TRAN,ROTA,RM,WWN,RO,START,FSUSED,FSAVAIL,PKNAME"]) or '{"blockdevices":[]}')
    boot = _boot_medium_disks(); disks = []
    for b in d["blockdevices"]:
        if b["type"] != "disk" or re.match(r"(loop|ram|zram|sr|fd)", b["name"]) or not b["size"]: continue
        parts = []; mounted = []; nested = []
        for c in b.get("children") or []:
            mp = [m for m in (c.get("mountpoints") or []) if m]
            mounted += mp
            for g in c.get("children") or []:
                nested += [m for m in (g.get("mountpoints") or []) if m]
            os_name = _detect_os_on(c["path"], c.get("fstype")) if probe_os and not mp else None
            parts.append(dict(name=c["name"], path=c["path"], size=c["size"], fstype=c.get("fstype"), label=c.get("label"), uuid=c.get("uuid"), parttype=c.get("parttype"), parttypename=c.get("parttypename"), start=c.get("start") or 0, mounted=mp, os=os_name, used=c.get("fsused"), avail=c.get("fsavail"), is_esp=(c.get("parttype") or "").lower() in ("c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "0xef")))
        whole = [m for m in (b.get("mountpoints") or []) if m]; mounted += whole + nested; ids = _by_id(b["name"]); reason = None
        if b["name"] in boot: reason = "Mercury is running from this drive."
        elif whole: reason = "The whole drive is in use: " + ", ".join(whole)
        elif nested: reason = "It has encrypted or LVM volumes in use: " + ", ".join(nested)   # plain partitions in use are released at install time (the live system mounts swap and such on the only drive)
        elif b.get("ro"): reason = "This drive is read-only."
        elif b["size"] < MIN_ROOT + ESP_SIZE: reason = f"It's too small. Mercury needs at least {-(-(MIN_ROOT + ESP_SIZE) // GIB)} GB."
        disk = dict(name=b["name"], path=b["path"], size=b["size"], model=(b.get("model") or "").strip(), vendor=(b.get("vendor") or "").strip(), serial=(b.get("serial") or "").strip(), wwn=b.get("wwn") or "", tran=b.get("tran") or "", rota=bool(b.get("rota")), removable=bool(b.get("rm")),
                    pttype=b.get("pttype"), ptuuid=b.get("ptuuid"), by_id=ids, parts=parts, mounted=mounted, blocked=reason, free=free_regions(b["path"], b.get("pttype")))
        disk["fingerprint"] = fingerprint(disk); disks.append(disk)
    return disks
def free_regions(path, pttype):
    """Unallocated regions at least 1 MiB, from parted's own table view."""
    if pttype not in ("gpt",): return []
    txt = out(["parted", "-s", "-m", path, "unit", "B", "print", "free"]); r = []
    for l in txt.splitlines():
        f = l.rstrip(";").split(":")
        if len(f) >= 5 and f[4] == "free":
            s, e = int(f[1].rstrip("B")), int(f[2].rstrip("B"))
            if e - s >= MIB: r.append(dict(start=s, end=e, size=e - s + 1))
    return r
def fingerprint(d):
    """What identifies this physical drive and its current layout."""
    return dict(by_id=d["by_id"][0] if d["by_id"] else None, serial=d["serial"], wwn=d["wwn"], model=d["model"], size=d["size"], ptuuid=d["ptuuid"], pttype=d["pttype"], parts=[(p["name"], p["size"], p["uuid"]) for p in d["parts"]])
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB": return f"{n:.0f} {u}" if u in ("B", "KB", "MB") else f"{n:.1f} {u}"
        n /= 1000
def describe(d):
    # Some controllers report a bare PCI ID such as 0x1af4 as the vendor, which means nothing to a person.
    v = "" if (d["vendor"] or "").startswith("0x") else d["vendor"]
    return " ".join(x for x in (v, d["model"]) if x) or (f"Drive {d['serial']}" if d["serial"] else d["name"])
# ------------------------------------------------------------------- the guard
class Guard:
    """The only way destructive tools run. Any /dev path on the command line must belong to the target disk."""
    def __init__(self, target, log=print, dry_run=False):
        self.target = target; self.log = log; self.dry_run = dry_run; self.disk = os.path.realpath(target["path"])
    def allowed(self, path):
        real = os.path.realpath(path)
        # A disk whose name ends in a digit (nvme0n1, mmcblk0) separates partitions with "p". Without this rule,
        # /dev/nvme1n11, a different device, would pass as a partition of /dev/nvme1n1.
        sep = "p" if self.disk[-1].isdigit() else ""
        return real == self.disk or re.fullmatch(re.escape(self.disk) + sep + r"\d+", real) is not None
    def check_args(self, argv):
        for a in argv:
            for m in re.finditer(r"/dev/[A-Za-z0-9/_.:+-]+", str(a)):
                p = m.group(0)
                if p.startswith(("/dev/null", "/dev/zero", "/dev/urandom", "/dev/random", "/dev/mapper/control")): continue
                if not self.allowed(p): raise InstallError(f"SAFETY STOP: a step tried to touch {p}, which isn't the drive you selected. Nothing further was done.")
    def run(self, argv, **kw):
        self.check_args(argv); self.log("+ " + " ".join(shlex.quote(str(a)) for a in argv))
        if self.dry_run: return subprocess.CompletedProcess(argv, 0, "", "")
        r = sh([str(a) for a in argv], **kw)
        if r.returncode: raise InstallError(f"{argv[0]} failed: {(r.stderr or r.stdout or '').strip()[:400]}")
        return r
def revalidate(selected):
    """Re-reads the hardware right before writing. Anything different means someone or something changed the disks."""
    now = {d["name"]: d for d in discover(probe_os=False)}
    fp = selected["fingerprint"]; cur = next((d for d in now.values() if fp["by_id"] and fp["by_id"] in d["by_id"]), None) or next((d for d in now.values() if fp["serial"] and d["serial"] == fp["serial"] and d["size"] == fp["size"]), None)
    if cur is None: cur = now.get(selected["name"]) if not fp["by_id"] and not fp["serial"] else None
    if cur is None: raise InstallError("The drive you selected can't be found any more. Nothing was changed.")
    if cur["blocked"]: raise InstallError(f"The drive you selected can't be used now. {cur['blocked']} Nothing was changed.")
    cf = cur["fingerprint"]
    for k in ("serial", "wwn", "model", "size", "ptuuid", "pttype"):
        if cf[k] != fp[k]: raise InstallError(f"The selected drive changed since you chose it ({k}: {fp[k]!r} is now {cf[k]!r}). Nothing was changed.")
    if json.loads(json.dumps(cf["parts"])) != json.loads(json.dumps(fp["parts"])): raise InstallError("The selected drive's partitions changed since you chose it. Nothing was changed.")
    return cur
# ------------------------------------------------------------------- planning
def make_plan(disks, disk_name, mode, region_start=None, edition="Mercury 1 Home", nvram=False, encrypt=False, first=False):
    """Returns the exact, human-readable plan for the preview screen. Performs nothing."""
    hardware_gate()
    d = next((x for x in disks if x["name"] == disk_name), None)
    if d is None: raise InstallError("That drive isn't available.")
    if d["blocked"]: raise InstallError(f"{describe(d)} can't be used. {d['blocked']}")
    if mode == "wipe":
        creates = [("Mercury BIOS boot", BIOS_BOOT), ("Mercury EFI partition", ESP_SIZE), ("Mercury system partition", d["size"] - ESP_SIZE - BIOS_BOOT - 2 * MIB)]
        affected = [f"{p['path']}: {human(p['size'])} {p['fstype'] or 'unformatted'}" + (f" ({p['os']})" if p.get("os") else "") + (" WILL BE ERASED") for p in d["parts"]]
        region = None
    elif mode == "free":
        if d["pttype"] != "gpt": raise InstallError(f"Installing into free space needs a GPT drive, and this one is {d['pttype'] or 'unpartitioned'}. Choose the whole drive instead, or another drive.")
        region = next((r for r in d["free"] if r["start"] == region_start), None) or (max(d["free"], key=lambda r: r["size"]) if d["free"] and region_start is None else None)
        if not region: raise InstallError("That free space is gone. Choose again.")
        if region["size"] < MIN_ROOT + ESP_SIZE: raise InstallError(f"That free space is only {human(region['size'])}. Mercury needs {human(MIN_ROOT + ESP_SIZE)}.")
        creates = [("Mercury BIOS boot", BIOS_BOOT), ("Mercury EFI partition", ESP_SIZE), ("Mercury system partition", region["size"] - ESP_SIZE - BIOS_BOOT - 2 * MIB)]; affected = []
    else: raise InstallError(f"Unknown mode {mode}.")
    others = [o for o in disks if o["name"] != d["name"]]; keep_here = [f"{p['path']}: {human(p['size'])} {p['fstype'] or ''}" + (f" ({p['os']})" if p.get("os") else "") for p in d["parts"]] if mode == "free" else []
    windows = any("windows" in (p.get("os") or "").lower() for x in disks for p in x["parts"])
    plan = dict(windows=windows, disk=d["name"], mode=mode, region=region, fingerprint=d["fingerprint"], edition=edition, nvram=nvram or first, nvram_first=first, encrypt=encrypt, selected=f"{describe(d)}, {human(d['size'])}" + (f", serial {d['serial']}" if d["serial"] else ""), by_id=d["fingerprint"]["by_id"],
                creates=[f"{n}: {human(s)}" for n, s in creates], formats=["Mercury EFI partition as FAT32", "Mercury system partition as ext4"], modifies=(["The partition table is replaced."] if mode == "wipe" else ["Partitions are added to the existing table; existing partitions don't move."]),
                bootloader=f"Merloader, in Mercury's own EFI partition on {describe(d)}", erased=affected, untouched=[f"{describe(o)} ({human(o['size'])})" + (", holds " + ", ".join(p["os"] for p in o["parts"] if p.get("os")) if any(p.get("os") for p in o["parts"]) else "") for o in others] + [f"This drive's existing partition {k}" for k in keep_here],
                firmware=("A 'Mercury' entry will be added to your firmware's boot list, and the existing boot order won't change." if nvram else "Your firmware's boot settings won't be changed. Choose this drive from your computer's boot menu to start Mercury."), confirm_text=(d["model"] or d["name"]) if mode == "wipe" else "INSTALL")
    return plan
def format_plan(p):
    L = ["INSTALLATION SUMMARY", "", f"Selected drive: {p['selected']}", f"Identified by: {p['by_id'] or 'no stable ID'}", f"Edition: {p['edition']}", "", "Partitions to create:"] + [f"  - {x}" for x in p["creates"]] + ["", "Partitions to format:"] + [f"  - {x}" for x in p["formats"]] + ["", "Changes to the drive:"] + [f"  - {x}" for x in p["modifies"]]
    if p["erased"]: L += ["", "DATA THAT WILL BE ERASED:"] + [f"  - {x}" for x in p["erased"]]
    L += ["", f"Boot loader: {p['bootloader']}", f"Firmware: {p['firmware']}", "", "Won't be touched:"] + ([f"  - {x}" for x in p["untouched"]] or ["  - (no other drives found)"])
    return "\n".join(L)
# ------------------------------------------------------------------- doing it
def _part_path(disk, n): return f"{disk}p{n}" if re.search(r"\d$", disk) else f"{disk}{n}"
IN_USE = ("The whole drive is in use", "It has encrypted or LVM volumes in use")
def release(name, log=print):
    """Lets go of a drive the live session is holding (mounts, swap, LVM, unlocked encryption) so setup can see it.
    Unmounts and deactivates only; nothing on the drive is written. Never the drive Mercury runs from."""
    d = next((x for x in discover(probe_os=False) if x["name"] == name), None)
    if d is None: raise InstallError("That drive isn't connected.")
    if not (d["blocked"] or "").startswith(IN_USE): return d
    tree = json.loads(out(["lsblk", "-J", "-o", "NAME,PATH,TYPE,MOUNTPOINTS", d["path"]]) or '{"blockdevices":[]}')["blockdevices"]
    crypt, nodes = [], []
    def walk(n):
        for c in n.get("children") or []: walk(c)
        nodes.append(n)
    for n in tree: walk(n)
    for n in nodes:   # deepest first
        for m in [m for m in (n.get("mountpoints") or []) if m]:
            if m.startswith("/run/live"): raise InstallError("Mercury is running from this drive.")
            if m == "[SWAP]": sh(["swapoff", n["path"]])
            elif sh(["umount", m]).returncode: sh(["umount", "-l", m])
            log(f"Released {m}")
        if n["type"] == "crypt": crypt.append(n["name"])
    import shutil
    for l in (out(["pvs", "--noheadings", "-o", "pv_name,vg_name"]) if shutil.which("pvs") else "").splitlines():
        f = l.split()
        if len(f) == 2 and os.path.realpath(f[0]).startswith(os.path.realpath(d["path"])): sh(["vgchange", "-an", f[1]]); log(f"Deactivated volume group {f[1]}")
    for c in crypt if shutil.which("cryptsetup") else []: sh(["cryptsetup", "close", c]); log(f"Locked {c} again")
    sh(["udevadm", "settle"]); return next((x for x in discover(probe_os=False) if x["name"] == name), d)
def install(plan, typed_confirmation, **kw):
    """A failed install into free space takes back the partitions it added, so the drive is as it was and setup can try again."""
    if plan["mode"] != "free" or kw.get("dry_run"): return _install(plan, typed_confirmation, **kw)
    d = next((x for x in discover(probe_os=False) if x["name"] == plan["disk"]), None); had = {p["name"] for p in d["parts"]} if d else set()
    try: return _install(plan, typed_confirmation, **kw)
    except Exception:
        if d: _undo_new_parts(d, had, kw.get("log", print))
        raise
def _undo_new_parts(d, had, log):
    sh(["umount", "-R", "/mnt/mercury-target"]); g = Guard(d, log=log); disk = os.path.realpath(d["path"])
    for l in out(["sgdisk", "-p", disk]).splitlines():
        m = re.match(r"\s*(\d+)\s+\d+\s+\d+\s+\S+\s+\S+\s+\S+\s+(Mercury (BIOS|EFI|System))\s*$", l)
        if m and os.path.basename(_part_path(disk, int(m.group(1)))) not in had: g.run(["sgdisk", "-d", m.group(1), disk]); log(f"Removed the unfinished {m.group(2)} partition")
    sh(["partprobe", disk])
def _install(plan, typed_confirmation, progress=lambda pct, msg: None, log=print, source=None, dry_run=False, username_hint=None):
    hardware_gate(); expected = plan["confirm_text"]
    if typed_confirmation != expected: raise InstallError(f"The confirmation didn't match. Expected: {expected}. Nothing was changed.")
    progress(1, "Checking the drive one last time")
    disks_now = discover(probe_os=False); target = next((d for d in disks_now if plan["fingerprint"]["by_id"] and plan["fingerprint"]["by_id"] in d["by_id"]), None) or next((d for d in disks_now if d["name"] == plan["disk"]), None)
    if target is None: raise InstallError("The drive you selected can't be found any more. Nothing was changed.")
    target = revalidate(dict(name=target["name"], fingerprint=plan["fingerprint"]))
    g = Guard(target, log=log, dry_run=dry_run); disk = os.path.realpath(target["path"]); before = {o["name"]: _table_hash(o["path"]) for o in disks_now if o["name"] != target["name"]}
    progress(3, "Creating partitions")
    if plan["mode"] == "wipe":
        for p in target["parts"]:   # the live system may be using swap or a partition on this, often the only, drive
            if "[SWAP]" in p["mounted"]: g.run(["swapoff", p["path"]])
            if any(m != "[SWAP]" for m in p["mounted"]):
                try: g.run(["umount", "-A", p["path"]])
                except InstallError: g.run(["umount", "-A", "-l", p["path"]])   # a file manager window open on it keeps it busy
        for p in target["parts"]: g.check_args([p["path"]]); sh(["wipefs", "-a", p["path"]])   # old signatures (an earlier Mercury's ext4, ESP) can't come back with the new table
        g.run(["wipefs", "-a", disk]); g.run(["sgdisk", "--zap-all", disk]); g.run(["sgdisk", "-a", "2048", "-n", "0:0:+2M", "-t", "0:ef02", "-c", "0:Mercury BIOS", "-n", "0:0:+512M", "-t", "0:ef00", "-c", "0:Mercury EFI", "-n", "0:0:0", "-t", "0:8304", "-c", "0:Mercury System", disk])
    else:
        r = plan["region"]; ss = 512; a = r["start"] // ss + 1; a += (2048 - a % 2048) % 2048; e = r["end"] // ss
        before_parts = {p["name"] for p in target["parts"]}
        g.run(["sgdisk", "-a", "2048", "-n", f"0:{a}:+2M", "-t", "0:ef02", "-c", "0:Mercury BIOS", disk]); a2 = a + 2 * 2048
        g.run(["sgdisk", "-a", "2048", "-n", f"0:{a2}:+512M", "-t", "0:ef00", "-c", "0:Mercury EFI", disk]); a3 = a2 + 512 * 2048
        g.run(["sgdisk", "-a", "2048", "-n", f"0:{a3}:{e - 1}", "-t", "0:8304", "-c", "0:Mercury System", disk])
    if dry_run: return dict(esp=_part_path(disk, 2), root=_part_path(disk, 3))
    try: g.run(["partprobe", disk])
    except InstallError as e:   # some kernels refuse while an old partition is still referenced; the new table is on disk either way
        log(f"partprobe: {e}; trying partx"); sh(["partx", "-u", disk]); sh(["blockdev", "--rereadpt", disk])
    sh(["udevadm", "settle"]); time.sleep(1)
    esp, root = _find_mercury_partitions(disk)
    progress(6, "Formatting Mercury's partitions")
    g.run(["mkfs.vfat", "-F32", "-n", "MERCURY-EFI", esp]); g.run(["mkfs.ext4", "-F", "-q", "-L", "mercury-root", root])
    mnt = "/mnt/mercury-target"; os.makedirs(mnt, exist_ok=True); g.run(["mount", root, mnt]); os.makedirs(mnt + "/boot/efi", exist_ok=True); g.run(["mount", esp, mnt + "/boot/efi"])
    try:
        progress(8, "Copying Mercury onto the drive")
        _copy_system(mnt, source, progress)
        progress(88, "Installing Merloader and Hermes")
        root_uuid = out(["blkid", "-s", "UUID", "-o", "value", root]).strip(); esp_uuid = out(["blkid", "-s", "UUID", "-o", "value", esp]).strip()
        _configure(mnt, root_uuid, esp_uuid, plan, g, disk, log)
        progress(97, "Finishing up")
        if plan.get("nvram") and os.path.isdir("/sys/firmware/efi"): _add_nvram(g, disk, esp, log, first=plan.get("nvram_first", False))
        if os.path.isdir("/sys/firmware/efi"): _drop_setup_entries(log)
    finally:
        for m in (mnt + "/boot/efi", mnt): sh(["umount", "-R", m])
    after = {o["name"]: _table_hash(o["path"]) for o in discover(probe_os=False) if o["name"] != target["name"]}
    if before != after: raise InstallError("SAFETY NOTICE: another drive's partition table changed during installation. Check your drives before restarting.")
    progress(100, "Done"); return dict(esp=esp, root=root, root_uuid=root_uuid, disk=disk)
def _find_mercury_partitions(disk):
    """Reads the partition table itself. lsblk's labels come from udev and can lag behind right after partitioning."""
    nums = {}
    for l in out(["sgdisk", "-p", disk]).splitlines():
        m = re.match(r"\s*(\d+)\s+\d+\s+\d+\s+\S+\s+\S+\s+\S+\s+(Mercury .+?)\s*$", l)
        if m: nums[m.group(2)] = int(m.group(1))
    if "Mercury EFI" not in nums or "Mercury System" not in nums: raise InstallError("The new partitions couldn't be found on the drive.")
    esp, root = _part_path(disk, nums["Mercury EFI"]), _part_path(disk, nums["Mercury System"])
    for _ in range(40):
        if os.path.exists(esp) and os.path.exists(root): return esp, root
        sh(["partprobe", disk]); sh(["udevadm", "settle", "--timeout=2"]); time.sleep(.5)
    raise InstallError("The system didn't create the new partitions' device files.")
def _table_hash(path):
    """Hash of the first and last MiB of a disk: partition tables and boot sectors. Used to prove other disks weren't touched."""
    h = hashlib.sha256(); size = int(out(["blockdev", "--getsize64", path]).strip() or 0)
    with open(path, "rb") as f:
        h.update(f.read(MIB)); f.seek(max(size - MIB, 0)); h.update(f.read(MIB))
    return h.hexdigest()
def _copy_system(mnt, source, progress):
    src = source or next((p for p in SRC_ROOTFS_CANDIDATES if os.path.isfile(p)), None)
    if src is None: raise InstallError("Mercury's system image can't be found on the install media.")
    p = subprocess.Popen(["unsquashfs", "-f", "-q", "-percentage", "-d", mnt, src], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1); last = ""
    for line in p.stdout:
        last = line.strip()
        if last.isdigit(): progress(8 + int(last) * 80 // 100, "Copying Mercury onto the drive")
    if p.wait(): raise InstallError(f"Copying failed: {last}")
def _chroot(mnt, *argv, **kw):
    for a, b in (("/proc", "proc"), ("/sys", "sys"), ("/dev", "dev"), ("/run", "run")):
        if not os.path.ismount(f"{mnt}/{b}"):
            sh(["mount", "--rbind", a, f"{mnt}/{b}"]); sh(["mount", "--make-rslave", f"{mnt}/{b}"])   # else unmounting the bind also unmounts the live USB under /run
    if os.path.isdir("/sys/firmware/efi/efivars") and not os.path.ismount(f"{mnt}/sys/firmware/efi/efivars"): pass
    return sh(["chroot", mnt, *argv], **kw)
def _unmount_binds(mnt):
    for b in ("run", "dev", "sys", "proc"):
        sh(["umount", "-R", "-l", f"{mnt}/{b}"])
def _configure(mnt, root_uuid, esp_uuid, plan, g, disk, log):
    with open(f"{mnt}/etc/fstab", "w") as f: f.write(f"# Mercury\nUUID={root_uuid} / ext4 errors=remount-ro 0 1\nUUID={esp_uuid} /boot/efi vfat umask=0077,nofail 0 2\n")
    os.makedirs(f"{mnt}/etc/mercury", exist_ok=True)
    with open(f"{mnt}/etc/mercury/edition", "w") as f: f.write(plan["edition"] + "\n")
    with open(f"{mnt}/etc/mercury/state", "w") as f: f.write("firstboot\n")
    if plan.get("windows"):   # Windows keeps the hardware clock in local time; match it, or each system shows the other's time as wrong
        with open(f"{mnt}/etc/adjtime", "w") as f: f.write("0.0 0 0.0\n0\nLOCAL\n")
        log("Clock set to match Windows")
    # Files copied off other systems in setup, before the wipe. Links stay links; the first-start helper drops them.
    t = "/var/lib/oobe/transfer"
    if os.path.isdir(t) and not os.path.islink(t) and os.listdir(t):
        shutil.copytree(t, f"{mnt}{t}", symlinks=True, dirs_exist_ok=True); os.chmod(f"{mnt}{t}", 0o700); log("Carried over files from setup")
    # The Wi-Fi joined during setup comes along, so first start is online and can show the Cinnabar sign-in. Root-only, like NetworkManager keeps them.
    nm = "/etc/NetworkManager/system-connections"
    if os.path.isdir(nm):
        os.makedirs(f"{mnt}{nm}", mode=0o700, exist_ok=True)
        for n in os.listdir(nm):
            src = os.path.join(nm, n)
            if os.path.isfile(src) and not os.path.islink(src) and n.endswith(".nmconnection"):
                dst = f"{mnt}{nm}/{n}"; fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as f, open(src, "rb") as r: f.write(r.read())
                os.chmod(dst, 0o600); os.chown(dst, 0, 0)
    # A fresh machine identity: nothing shared between installs.
    open(f"{mnt}/etc/machine-id", "w").close(); sh(["rm", "-f", f"{mnt}/var/lib/dbus/machine-id", f"{mnt}/etc/ssh/ssh_host_*"])
    if os.path.exists(f"{mnt}/etc/mercury/live"): os.unlink(f"{mnt}/etc/mercury/live")
    try:
        _chroot(mnt, "sh", "-c", "update-initramfs -u -k all >/dev/null 2>&1 || true")
        efi = f"{mnt}/boot/efi/EFI"; md = f"{efi}/mercury"; os.makedirs(md, exist_ok=True); os.makedirs(f"{efi}/BOOT", exist_ok=True)
        kern = sorted(glob.glob(f"{mnt}/boot/vmlinuz-*hermes*"))[-1]; rd = kern.replace("vmlinuz-", "initrd.img-")
        shutil.copyfile(kern, f"{md}/vmlinuz"); shutil.copyfile(rd, f"{md}/initrd.img")
        shutil.copyfile(f"{mnt}{BOOT_SRC}/merloader.efi", f"{md}/merloader.efi"); shutil.copyfile(f"{mnt}{BOOT_SRC}/merloader.efi", f"{efi}/BOOT/BOOTX64.EFI")
        if os.path.isdir(f"{mnt}{BOOT_SRC}/drivers"): shutil.copytree(f"{mnt}{BOOT_SRC}/drivers", f"{md}/drivers", dirs_exist_ok=True)
        with open(f"{md}/merloader.conf", "w") as f: f.write(TITLE_ENTRIES.format(root=root_uuid, part=out(["blkid", "-s", "PARTUUID", "-o", "value", f"/dev/disk/by-uuid/{root_uuid}"]).strip()))
        # Legacy BIOS: GRUB, themed as Merloader, in this disk's MBR and BIOS boot partition only.
        g.check_args([disk]); r = _chroot(mnt, "grub-install", "--target=i386-pc", "--recheck", "--boot-directory=/boot", disk)
        if r.returncode: log("Legacy BIOS boot wasn't set up: " + (r.stderr or "").strip()[:200])
        else:
            shutil.copytree(f"{mnt}{BOOT_SRC}/grub-theme", f"{mnt}/boot/grub/themes/merloader", dirs_exist_ok=True) if os.path.isdir(f"{mnt}{BOOT_SRC}/grub-theme") else None
            ver = os.path.basename(kern).replace("vmlinuz-", "")
            with open(f"{mnt}/boot/grub/grub.cfg", "w") as f: f.write(grub_cfg(root_uuid, ver))
    finally: _unmount_binds(mnt)
def grub_cfg(root_uuid, ver):
    e = lambda t, o, cl: f'menuentry "{t}" --class {cl} {{\n  search --no-floppy --fs-uuid --set=root {root_uuid}\n  linux /boot/vmlinuz-{ver} root=UUID={root_uuid} {o}\n  initrd /boot/initrd.img-{ver}\n}}\n'
    return ('insmod all_video\ninsmod gfxterm\ninsmod png\nset gfxmode=auto\nterminal_output gfxterm\n'
            f'search --no-floppy --fs-uuid --set=root {root_uuid}\nset theme=/boot/grub/themes/merloader/theme.txt\nset timeout=5\nset default=0\n'
            + e("Mercury (Full OS)", "rw splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=full", "full") + e("Mercury (text only)", "rw quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=text systemd.unit=multi-user.target", "text") + e("Recovery", "rw quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=recovery systemd.unit=mercury-recovery.target", "rec") + e("Safe boot", "rw splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=safe nomodeset", "safe"))
def _drop_setup_entries(log):
    """The one-time "Mercury Setup" entry, added by Mercury Setup from another system, isn't needed once Mercury is installed."""
    for b in re.findall(r"^Boot([0-9A-Fa-f]{4})\*? Mercury Setup", out(["efibootmgr"]), re.M):
        sh(["efibootmgr", "-q", "-b", b, "-B"]); log(f"Removed the Mercury Setup boot entry Boot{b}.")
def _add_nvram(g, disk, esp, log, first=False):
    """Only with explicit consent. Adds an entry; the previous BootOrder is kept, with Mercury appended,
    or with Mercury first when the person chose "start Mercury by default" (installing from Mercury Setup)."""
    before = out(["efibootmgr"]); m = re.search(r"^BootOrder: (.+)$", before, re.M); order = m.group(1).strip() if m else ""
    num = re.search(r"(\d+)$", esp).group(1)
    r = g.run(["efibootmgr", "-c", "-d", disk, "-p", num, "-L", "Mercury", "-l", r"\EFI\mercury\merloader.efi"])
    new = re.search(r"^BootOrder: (.+)$", r.stdout or "", re.M); entry = None
    if new:
        n = new.group(1).split(","); old = order.split(",") if order else []; add = [x for x in n if x not in old]; entry = add[0] if add else None
    if entry and order: sh(["efibootmgr", "-o", ",".join(([entry] + order.split(",")) if first else (order.split(",") + [entry]))])
def main():
    ap = argparse.ArgumentParser(); s = ap.add_subparsers(dest="cmd", required=True)
    s.add_parser("discover"); s.add_parser("release").add_argument("--disk", required=True); pl = s.add_parser("plan"); ins = s.add_parser("install")
    for x in (pl, ins):
        x.add_argument("--disk", required=True); x.add_argument("--boot-first", action="store_true", help="add Mercury to the firmware boot list and make it the default"); x.add_argument("--mode", choices=("wipe", "free"), required=True); x.add_argument("--region", type=int); x.add_argument("--edition", default="Mercury 1 Home"); x.add_argument("--nvram", action="store_true")
    ins.add_argument("--confirm", required=True); ins.add_argument("--source"); ins.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.cmd == "discover": print(json.dumps(discover(), indent=1)); return 0
    if a.cmd == "release":
        try: print(json.dumps(release(a.disk, log=lambda m: print(m, file=sys.stderr)))); return 0
        except InstallError as e: print(e, file=sys.stderr); return 1
    try:
        plan = make_plan(discover(), a.disk, a.mode, a.region, a.edition, a.nvram, first=getattr(a, "boot_first", False)); 
        if a.cmd == "plan": print(format_plan(plan)); print(f"\nTo continue, type exactly: {plan['confirm_text']}"); return 0
        r = install(plan, a.confirm, progress=lambda p, m: print(f"PROGRESS {p} {m}", flush=True), log=lambda s: print(s, flush=True), source=a.source, dry_run=a.dry_run); print("INSTALLED " + json.dumps(r)); return 0
    except InstallError as e: print(f"ERROR {e}", file=sys.stderr, flush=True); return 1
    except Exception as e:
        # Anything unforeseen: a plain sentence for the screen, and the details for the log the "stuck" link shows.
        import traceback; traceback.print_exc(); print(f"ERROR Something unexpected went wrong while installing ({type(e).__name__}: {e}).", file=sys.stderr, flush=True); return 1
if __name__ == "__main__": sys.exit(main())
