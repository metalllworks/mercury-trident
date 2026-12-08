"""Other systems on this PC (Windows and the rest) from the firmware's start-up list, and starting one of them once."""
import json, re, subprocess

VENDORS = {"microsoft": "Windows", "ubuntu": "Ubuntu", "debian": "Debian", "fedora": "Fedora", "cachyos": "CachyOS", "arch": "Arch", "manjaro": "Manjaro", "endeavouros": "EndeavourOS",
           "opensuse": "openSUSE", "pop": "Pop!_OS", "neon": "KDE neon", "mint": "Linux Mint", "refind": "rEFInd", "limine": "Limine", "grub": "GRUB", "systemd": "systemd-boot", "apple": "macOS"}
def _drives():
    """partuuid -> (drive name, partition fs types and labels on that drive, is it the drive Mercury runs from)."""
    try: flat = json.loads(subprocess.run(["lsblk", "-J", "-o", "NAME,PKNAME,TYPE,PARTUUID,MODEL,SIZE,LABEL,PARTLABEL,FSTYPE,MOUNTPOINTS"], capture_output=True, text=True, timeout=5).stdout)["blockdevices"]
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired): return {}
    def walk(ns):
        for n in ns: yield n; yield from walk(n.get("children") or [])
    flat = list(walk(flat)); out = {}
    for d in (x for x in flat if x.get("type") == "disk"):
        parts = [p for p in flat if p.get("pkname") == d.get("name")]
        mine = any("/" in (p.get("mountpoints") or []) for p in parts)
        hints = " ".join(f"{p.get('fstype') or ''} {p.get('label') or ''} {p.get('partlabel') or ''}" for p in parts)
        name = f"{(d.get('model') or 'drive').strip()}, {d.get('size')}"
        for p in parts:
            if p.get("partuuid"): out[p["partuuid"].lower()] = (name, hints, mine)
    return out
def _guess(path, hints):
    v = re.match(r"(?i)\\EFI\\([^\\]+)\\", path)
    if v and v.group(1).lower() != "boot": return next((n for k, n in VENDORS.items() if v.group(1).lower().startswith(k)), v.group(1))
    if re.search(r"(?i)\bntfs\b|microsoft|windows|basic data", hints): return "Windows"
    named = next((n for k, n in VENDORS.items() if k not in ("microsoft", "systemd", "grub", "refind", "limine") and re.search(rf"(?i)\b{k}", hints)), None)
    return named or ("Linux" if re.search(r"(?i)\b(btrfs|ext4|xfs|f2fs)\b", hints) else "Another system")

def others():
    """[(entry number, name)] for systems on a drive other than Mercury."""
    try: out = subprocess.run(["efibootmgr", "-v"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired): return []
    res = []; drives = _drives()
    for ln in out.splitlines():
        m = re.match(r"Boot([0-9A-Fa-f]{4})\*?\s+(.+?)\t(.*)", ln) or re.match(r"Boot([0-9A-Fa-f]{4})\*?\s+(.+?)\s+(HD\(.*)", ln)
        if not m or "HD(" not in m.group(3) or re.search(r"(?i)mercury|merloader", ln): continue
        hd = re.search(r"HD\(\d+,GPT,([0-9a-fA-F-]+)", m.group(3)); drive, hints, mine = drives.get(hd.group(1).lower() if hd else "", ("", "", False))
        if mine: continue   # Mercury's own drive
        name = m.group(2).strip(); path = (re.search(r"/(\\EFI\\[^\s]*?\.EFI)", m.group(3), re.I) or re.search(r"()", "")).group(1)
        if re.search(r"(?i)windows", name) or re.search(r"(?i)\\EFI\\Microsoft\\", m.group(3)): name = "Windows"
        elif re.fullmatch(r"(?i)uefi os|hard drive|uefi|linux boot manager|boot", name): name = _guess(path, hints)   # the firmware's generic names
        res.append((m.group(1).upper(), f"{name} ({drive})" if drive else name))
    return res

def restart_into(num):
    """Sets the one-time start-up entry, then restarts with Mercury's shutdown screen. Returns an error message or None."""
    r = subprocess.run(["sudo", "-n", "/usr/lib/mercury/boot-other", num], capture_output=True, text=True)
    if r.returncode: return (r.stderr or r.stdout).strip() or "The start-up entry couldn't be set."
    subprocess.Popen(["/usr/lib/mercury/power", "reboot"]); return None

if __name__ == "__main__":
    for n, name in others(): print(n, name)
